#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sync_memory.py — Phase 3 one-way casebook sync (push + version detection).

Rules frozen in docs/design/phase3-sync-contract.md:
  - local -> remote only; no pull/merge/rebase/force
  - unknown remote head -> conflict; remote untouched; local conflict copy kept
  - scan every snapshot file with privacy_filter before any push
  - local write success != sync success; sync worker never blocks the local command
  - success is asserted through exit codes, state markers and retry counts only
"""
import argparse
import base64
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cloud_casebook as cloud

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

SCHEMA = "ai-experience-library-sync-v1"
LOCK_NAME = "cloud.lock"
CONFIG_ENV = "AI_EXP_LIB_SYNC_CONFIG"
LOG_ENV = "AI_EXP_LIB_SYNC_LOG"
CONFLICT_ENV = "AI_EXP_LIB_SYNC_CONFLICTS"
CRASH_ENV = "AI_EXP_LIB_SYNC_TEST_CRASH_STATE"
DEFAULT_BACKOFF = 1.0


class SyncError(Exception):
    pass


class SyncConfigError(SyncError):
    pass


class SyncBlocked(SyncError):
    def __init__(self, blocked, warned):
        super().__init__("privacy BLOCK")
        self.blocked = blocked
        self.warned = warned


class SyncConflict(cloud.ConflictError):
    def __init__(self, message, remote_head=None):
        super().__init__(message)
        self.remote_head = remote_head


def resolve_config(value=None):
    if value:
        return os.path.abspath(os.path.expanduser(value))
    env = os.environ.get(CONFIG_ENV)
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return cloud.DEFAULT_CONFIG


def state_path(config_file):
    return cloud.state_path(config_file)


def read_state(config_file):
    try:
        return cloud.load_state(state_path(config_file))
    except cloud.CloudError:
        return {"status": "pending", "pending": True}


def write_state(config_file, state):
    path = Path(state_path(config_file))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("{}.tmp.{}.{}".format(
        path.name, os.getpid(), int(time.time() * 1000) % 1000000))
    try:
        with open(temp, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        crash = os.environ.get(CRASH_ENV, "")
        if crash and crash in ("1", "always", state.get("status")):
            os._exit(17)
        os.replace(str(temp), str(path))
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
    try:
        os.chmod(str(path), 0o600)
    except OSError:
        pass
    return state


def load_config(config_file):
    try:
        return cloud.load_config(config_file)
    except cloud.CloudError as error:
        raise SyncConfigError(str(error))


def conflict_root():
    env = os.environ.get(CONFLICT_ENV)
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "conflicts")


def log_path():
    env = os.environ.get(LOG_ENV)
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "sync.log")


def iter_sync_files(root):
    for path in cloud.walk_files(root):
        rel = path.relative_to(root).as_posix()
        name = path.name.lower()
        if name.endswith((".tmp", ".bak", ".lock")):
            continue
        if rel.startswith("archive/index-backup-"):
            continue
        yield path


def sync_digest(root):
    digest = hashlib.sha256()
    count = 0
    total = 0
    for path in sorted(iter_sync_files(root),
                       key=lambda item: item.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(size).encode("ascii"))
        digest.update(b"\0")
        digest.update(cloud.file_hash(path).encode("ascii"))
        digest.update(b"\n")
        count += 1
        total += size
    return digest.hexdigest(), count, total


def copy_sync_snapshot(source, target):
    source = Path(source)
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    for path in iter_sync_files(source):
        rel = path.relative_to(source)
        destination = target / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)


def pending_now(casebook, state):
    if not casebook or not os.path.isdir(casebook):
        return bool(state.get("pending", True))
    try:
        digest, _, _ = sync_digest(casebook)
    except Exception:
        return True
    if state.get("status") == "synced" and state.get("manifest_hash") == digest:
        return False
    return bool(state.get("pending", True))


def effective_status(casebook, state):
    status = state.get("status", "pending")
    if status in ("disabled", "not_configured"):
        return status, False
    pending = pending_now(casebook, state)
    if status == "synced" and pending:
        status = "pending"
    return status, pending


def mark_syncing(config_file, state, max_attempts):
    updated = dict(state)
    updated.update({
        "status": "syncing",
        "pending": True,
        "retry_count": 0,
        "max_attempts": max_attempts,
        "last_attempt_at": cloud.utc_now(),
    })
    write_state(config_file, updated)
    return updated


def mark_synced(config_file, state, result, casebook):
    digest = result["digest"]
    pending = False
    if os.path.isdir(casebook):
        try:
            current, _, _ = sync_digest(casebook)
            pending = current != digest
        except Exception:
            pending = True
    updated = dict(state)
    updated.update({
        "status": "synced",
        "pending": pending,
        "last_pushed_commit": result["commit"],
        "last_commit": result["commit"],
        "last_remote_head": result["remote_head"],
        "manifest_hash": digest,
        "file_count": result["count"],
        "total_bytes": result["total"],
        "retry_count": 0,
        "last_success_at": cloud.utc_now(),
    })
    for key in ("last_error", "last_error_at", "conflict", "blocked_files", "warned_files"):
        updated.pop(key, None)
    write_state(config_file, updated)
    return updated


def mark_failed(config_file, state, attempts, error):
    updated = dict(state)
    updated.update({
        "status": "failed",
        "pending": True,
        "retry_count": attempts,
        "last_error": cloud.compact_error(str(error)),
        "last_error_at": cloud.utc_now(),
    })
    write_state(config_file, updated)
    return updated


def mark_conflict(config_file, state, attempts, error, snapshot):
    updated = dict(state)
    updated.update({
        "status": "conflict",
        "pending": True,
        "retry_count": attempts,
        "last_error": cloud.compact_error(str(error)),
        "last_error_at": cloud.utc_now(),
        "last_remote_head": getattr(error, "remote_head", None),
        "conflict": {
            "at": cloud.utc_now(),
            "remote_head": getattr(error, "remote_head", None),
            "last_pushed_commit": state.get("last_pushed_commit") or state.get("last_commit"),
            "snapshot": snapshot,
            "reason": cloud.compact_error(str(error)),
        },
    })
    write_state(config_file, updated)
    return updated


def mark_blocked(config_file, state, attempts, blocked, warned):
    updated = dict(state)
    updated.update({
        "status": "blocked",
        "pending": True,
        "retry_count": attempts,
        "blocked_files": blocked,
        "warned_files": warned,
        "last_error": "privacy BLOCK ({} file(s))".format(
            len({item["path"] for item in blocked})),
        "last_error_at": cloud.utc_now(),
    })
    write_state(config_file, updated)
    return updated


def mark_locked(config_file, state):
    updated = dict(state)
    updated["pending"] = True
    updated["last_trigger_at"] = cloud.utc_now()
    write_state(config_file, updated)
    return updated


def make_conflict_copy(casebook, state, error):
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + str(os.getpid())
    target = Path(conflict_root(), stamp)
    try:
        cloud.copy_snapshot(casebook, target / "casebook")
        digest, count, total = sync_digest(casebook)
        cloud.atomic_json(target / "manifest.json", {
            "schema": SCHEMA,
            "at": cloud.utc_now(),
            "local_digest": digest,
            "file_count": count,
            "total_bytes": total,
            "remote_head": getattr(error, "remote_head", None),
            "last_pushed_commit": state.get("last_pushed_commit") or state.get("last_commit"),
            "reason": cloud.compact_error(str(error)),
        })
        return str(target)
    except Exception:
        return None


@contextlib.contextmanager
def git_timeout(seconds):
    old = cloud.GIT_TIMEOUT
    cloud.GIT_TIMEOUT = max(1, int(seconds))
    try:
        yield
    finally:
        cloud.GIT_TIMEOUT = old


def attempt_push(casebook, config, state, timeout, state_dir):
    os.makedirs(state_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sync-", dir=state_dir) as temp:
        snapshot = os.path.join(temp, "snapshot")
        copy_sync_snapshot(casebook, snapshot)
        cloud.check_casebook(snapshot)
        blocked, warned = cloud.scan_sync_snapshot(snapshot)
        if blocked:
            raise SyncBlocked(blocked, warned)
        local_digest, count, total = sync_digest(snapshot)
        repo = config["repo"]
        branch = config["branch"]
        subdir = config.get("subdir", "")
        with git_timeout(timeout):
            head = cloud.remote_head(repo, branch)
            worktree = os.path.join(temp, "worktree")
            cloud.prepare_worktree(worktree, repo, branch, head)
            target = cloud.target_path(worktree, subdir)
            compat = dict(state)
            compat["last_commit"] = state.get("last_pushed_commit") or state.get("last_commit")
            try:
                already = cloud.ensure_remote_compatible(
                    worktree, target, subdir, head, compat, local_digest)
            except cloud.ConflictError as error:
                raise SyncConflict(str(error), head) from error
            if already:
                return {
                    "already": True, "commit": head, "digest": local_digest,
                    "count": count, "total": total, "remote_head": head,
                    "warned": warned,
                }
            cloud.clear_target(worktree, target, subdir)
            cloud.copy_snapshot(snapshot, target)
            cloud.write_marker(target, branch, subdir)
            commit = cloud.commit_snapshot(worktree, branch)
            if commit is None:
                commit = cloud.run_git(["rev-parse", "HEAD"], cwd=worktree).stdout.strip()
            try:
                cloud.run_git(["push", "--set-upstream", "origin", branch], cwd=worktree)
            except cloud.CloudError as error:
                if "non-fast-forward" in str(error) or "fetch first" in str(error):
                    raise SyncConflict("远端在推送前发生变化；已停止，不会强推覆盖", head) from error
                raise
            verified = cloud.remote_head(repo, branch)
            if verified != commit:
                raise SyncError("推送后远端提交核对不一致")
            return {
                "already": False, "commit": commit, "digest": local_digest,
                "count": count, "total": total, "remote_head": verified,
                "warned": warned,
            }


def sync_once(casebook, config_file, timeout=None, max_attempts=None, backoff=None):
    config_file = resolve_config(config_file)
    config = load_config(config_file)
    if config is None:
        return 0, {"schema": SCHEMA, "status": "not_configured", "pending": False, "exit": 0}
    if not config.get("enabled"):
        return 0, {"schema": SCHEMA, "status": "disabled", "pending": False, "exit": 0}
    timeout = int(timeout if timeout is not None else config.get("timeout_seconds", 20))
    max_attempts = int(max_attempts if max_attempts is not None else config.get("max_attempts", 3))
    backoff = DEFAULT_BACKOFF if backoff is None else float(backoff)
    timeout = max(1, timeout)
    max_attempts = max(1, max_attempts)
    state_file = state_path(config_file)
    lock_file = os.path.join(os.path.dirname(state_file), LOCK_NAME)
    os.makedirs(os.path.dirname(state_file), exist_ok=True)
    try:
        with cloud.exclusive_lock(lock_file, timeout=0.2):
            state = read_state(config_file)
            state = mark_syncing(config_file, state, max_attempts)
            attempts = 0
            last_error = None
            while attempts < max_attempts:
                attempts += 1
                try:
                    result = attempt_push(casebook, config, state, timeout,
                                          os.path.dirname(state_file))
                except SyncBlocked as error:
                    state = mark_blocked(config_file, state, attempts, error.blocked, error.warned)
                    return 5, {
                        "schema": SCHEMA, "status": "blocked", "pending": True,
                        "exit": 5, "attempts": attempts,
                        "retry_count": state.get("retry_count", attempts),
                        "max_attempts": max_attempts,
                        "blocked_files": error.blocked, "warned_files": error.warned,
                        "last_error": state.get("last_error"),
                    }
                except SyncConflict as error:
                    snapshot = make_conflict_copy(casebook, state, error)
                    state = mark_conflict(config_file, state, attempts, error, snapshot)
                    return 4, {
                        "schema": SCHEMA, "status": "conflict", "pending": True,
                        "exit": 4, "attempts": attempts,
                        "retry_count": state.get("retry_count", attempts),
                        "max_attempts": max_attempts,
                        "remote_head": state.get("last_remote_head"),
                        "conflict": state.get("conflict"),
                        "last_error": state.get("last_error"),
                    }
                except (cloud.CloudError, SyncError, OSError) as error:
                    last_error = error
                    state = mark_failed(config_file, state, attempts, error)
                    if attempts < max_attempts:
                        time.sleep(max(0.0, backoff))
                        continue
                    return 3, {
                        "schema": SCHEMA, "status": "failed", "pending": True,
                        "exit": 3, "attempts": attempts,
                        "retry_count": state.get("retry_count", attempts),
                        "max_attempts": max_attempts,
                        "last_error": state.get("last_error"),
                    }
                else:
                    state = mark_synced(config_file, state, result, casebook)
                    return 0, {
                        "schema": SCHEMA, "status": state.get("status"), "pending": state.get("pending", False),
                        "exit": 0, "attempts": attempts,
                        "retry_count": 0, "max_attempts": max_attempts,
                        "last_pushed_commit": state.get("last_pushed_commit"),
                        "remote_head": state.get("last_remote_head"),
                        "warned_files": result.get("warned", []),
                    }
    except cloud.CloudError as error:
        if "另一个" in str(error) or "正在运行" in str(error):
            state = read_state(config_file)
            try:
                state = mark_locked(config_file, state)
            except OSError:
                pass
            return 0, {
                "schema": SCHEMA, "status": "pending", "pending": True,
                "exit": 0, "reason": "locked", "attempts": 0,
                "last_error": state.get("last_error"),
            }
        raise


def trigger(casebook, config_file, wait=False, timeout=None, max_attempts=None, backoff=None):
    config_file = resolve_config(config_file)
    try:
        config = load_config(config_file)
    except SyncConfigError as error:
        if wait:
            return 2, {"schema": SCHEMA, "status": "config_error", "pending": False,
                       "exit": 2, "last_error": cloud.compact_error(str(error))}
        print("WARN sync: " + cloud.compact_error(str(error)))
        return 0, {"schema": SCHEMA, "status": "pending", "pending": True,
                   "reason": "config_error", "exit": 0}
    if config is None:
        return 0, {"schema": SCHEMA, "status": "not_configured", "pending": False, "exit": 0}
    if not config.get("enabled"):
        return 0, {"schema": SCHEMA, "status": "disabled", "pending": False, "exit": 0}
    if config.get("auto_sync") is False and not wait:
        return 0, {"schema": SCHEMA, "status": "disabled", "pending": False,
                   "reason": "auto_sync_disabled", "exit": 0}
    if wait:
        return sync_once(casebook, config_file, timeout, max_attempts, backoff)
    timeout = timeout if timeout is not None else config.get("timeout_seconds", 20)
    max_attempts = max_attempts if max_attempts is not None else config.get("max_attempts", 3)
    cmd = [sys.executable, os.path.abspath(__file__), "sync",
           "--casebook", casebook, "--config", config_file,
           "--timeout", str(int(timeout)), "--max-attempts", str(int(max_attempts)),
           "--backoff", str(DEFAULT_BACKOFF if backoff is None else backoff),
           "--format", "json"]
    log = None
    try:
        Path(log_path()).parent.mkdir(parents=True, exist_ok=True)
        log = open(log_path(), "a", encoding="utf-8", errors="replace")
        kwargs = {
            "stdin": subprocess.DEVNULL, "stdout": log, "stderr": subprocess.STDOUT,
            "close_fds": True, "cwd": HERE,
        }
        if os.name == "nt":
            kwargs["creationflags"] = 0x00000008 | 0x00000200 | CREATE_NO_WINDOW
        else:
            kwargs["start_new_session"] = True
        process = subprocess.Popen(cmd, **kwargs)
        log.close()
        return 0, {"schema": SCHEMA, "status": "queued", "pending": True,
                   "reason": "queued", "pid": process.pid, "exit": 0}
    except Exception as error:
        if log is not None:
            log.close()
        print("WARN sync: trigger failed: " + cloud.compact_error(str(error)))
        try:
            state = read_state(config_file)
            state = mark_locked(config_file, state)
        except OSError:
            pass
        return 0, {"schema": SCHEMA, "status": "pending", "pending": True,
                   "reason": "spawn_failed", "exit": 0,
                   "last_error": cloud.compact_error(str(error))}


def status_payload(casebook, config_file):
    config_file = resolve_config(config_file)
    try:
        config = load_config(config_file)
    except SyncConfigError as error:
        return 2, {"schema": SCHEMA, "status": "config_error", "pending": False,
                   "exit": 2, "last_error": cloud.compact_error(str(error))}
    if config is None:
        return 0, {"schema": SCHEMA, "status": "not_configured", "pending": False, "exit": 0}
    state = read_state(config_file)
    if not config.get("enabled"):
        return 0, {
            "schema": SCHEMA, "status": "disabled", "pending": False, "exit": 0,
            "last_error": state.get("last_error"),
        }
    status, pending = effective_status(casebook, state)
    digest = None
    if casebook and os.path.isdir(casebook):
        try:
            digest, _, _ = sync_digest(casebook)
        except Exception:
            digest = None
    return 0, {
        "schema": SCHEMA, "status": status, "pending": pending, "exit": 0,
        "retry_count": state.get("retry_count", 0),
        "max_attempts": state.get("max_attempts", config.get("max_attempts", 3)),
        "last_pushed_commit": state.get("last_pushed_commit") or state.get("last_commit"),
        "last_remote_head": state.get("last_remote_head"),
        "manifest_hash": state.get("manifest_hash"),
        "local_digest": digest,
        "last_attempt_at": state.get("last_attempt_at"),
        "last_success_at": state.get("last_success_at"),
        "last_error": state.get("last_error"),
        "conflict": state.get("conflict"),
        "blocked_files": state.get("blocked_files", []),
        "warned_files": state.get("warned_files", []),
    }


def render_text(result):
    lines = ["SYNC status={} pending={} exit={}".format(
        result.get("status"), str(result.get("pending")).lower(), result.get("exit"))]
    for key in ("reason", "attempts", "retry_count", "max_attempts",
                "last_pushed_commit", "remote_head", "last_error"):
        if result.get(key) is not None:
            lines.append("{}={}".format(key, result[key]))
    if result.get("blocked_files"):
        lines.append("blocked_files=" + json.dumps(result["blocked_files"], ensure_ascii=False))
    if result.get("conflict"):
        lines.append("conflict=" + json.dumps(result["conflict"], ensure_ascii=False))
    return "\n".join(lines)


def write_draft(path, shape):
    body = """# {shape}

**信号**：Phase 3 离线同步测试草稿。

**事故**：2026-11-25 在临时案例库中构造，用于验证本地写入与同步状态的独立性。

**根因**：本地事务与远端同步是两件事，不能互相冒充。

**红线**：本地成功不等于同步成功，状态分开看。

**检查**：本地写入退出 0 后，同步状态允许失败。

---

*变体*：
- 2026-11-25：首次证据（Phase 3 测试）
""".format(shape=shape)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(body)


def selftest():
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="sync-selftest-") as temp:
        root = Path(temp)
        os.environ[LOG_ENV] = str(root / "sync.log")
        os.environ[CONFLICT_ENV] = str(root / "conflicts")

        def make_config(name, repo, **extra):
            path = root / name / "cloud.json"
            values = cloud.make_test_config(repo, "main")
            values.update(extra)
            cloud.save_config(str(path), values)
            return str(path)

        def new_book(name):
            book = root / name
            cloud.init_temp_casebook(str(book))
            return book

        def run_sync(book, config, **kwargs):
            return sync_once(str(book), config,
                             timeout=kwargs.get("timeout", 5),
                             max_attempts=kwargs.get("max_attempts", 1),
                             backoff=kwargs.get("backoff", 0))

        # T1 first push
        book1 = new_book("book1")
        (book1 / "archive").mkdir(exist_ok=True)
        (book1 / "archive" / "index-backup-test.md").write_text("backup", encoding="utf-8")
        remote1 = root / "remote1.git"
        cloud.init_bare(str(remote1))
        cfg1 = make_config("cfg1", str(remote1))
        code, result = run_sync(book1, cfg1)
        check(code == 0 and result["status"] == "synced", "T1 首次同步成功")
        state1 = read_state(cfg1)
        check(state1.get("pending") is False and state1.get("retry_count") == 0,
              "T1 pending=false / retry=0")
        verify1 = root / "verify1"
        cloud.clone_repo(str(remote1), str(verify1), "main")
        check(not (verify1 / "archive" / "index-backup-test.md").exists(),
              "T1 归档备份不进入同步")

        # T2 unreachable local path
        book2 = new_book("book2")
        cfg2 = make_config("cfg2", str(root / "missing.git"))
        before2 = cloud.snapshot_digest(str(book2))[0]
        code, result = run_sync(book2, cfg2, timeout=1, max_attempts=2)
        after2 = cloud.snapshot_digest(str(book2))[0]
        state2 = read_state(cfg2)
        check(code == 3 and result["status"] == "failed" and result["attempts"] == 2,
              "T2 不可达：退出3/attempts=2")
        check(state2.get("retry_count") == 2 and state2.get("pending") is True
              and before2 == after2, "T2 retry=2 / pending / 本地不变")

        # T3 timeout injection via slow upload-pack
        book3 = new_book("book3")
        remote3 = root / "remote3.git"
        cloud.init_bare(str(remote3))
        slow3 = "--upload-pack=sleep 20; " + remote3.as_posix()
        cfg3 = make_config("cfg3", slow3)
        started = time.monotonic()
        code, result = run_sync(book3, cfg3, timeout=1, max_attempts=1)
        elapsed3 = time.monotonic() - started
        check(code == 3 and elapsed3 < 5, "T3 超时在有限时间内返回")
        check(result["status"] in ("failed", "pending"), "T3 状态 failed/pending")

        # T4 remote unknown change
        book4 = new_book("book4")
        remote4 = root / "remote4.git"
        cloud.init_bare(str(remote4))
        cfg4 = make_config("cfg4", str(remote4))
        check(run_sync(book4, cfg4)[0] == 0, "T4 首次同步")
        other4 = root / "other4"
        cloud.clone_repo(str(remote4), str(other4), "main")
        (other4 / "remote-only-4.txt").write_text("remote change\n", encoding="utf-8")
        remote_change = cloud.commit_all(str(other4), "remote change")
        cloud.run_git(["push", "origin", "main"], cwd=str(other4))
        with open(book4 / "Rules_Structure.md", "a", encoding="utf-8") as handle:
            handle.write("\nlocal change T4\n")
        code, result = run_sync(book4, cfg4)
        check(code == 4 and result["status"] == "conflict", "T4 远端变化 -> conflict")
        check(cloud.remote_head(str(remote4), "main") == remote_change, "T4 远端头不变")
        conflict4 = result.get("conflict") or {}
        snapshot4 = conflict4.get("snapshot")
        check(bool(snapshot4) and (Path(snapshot4) / "casebook" / "Rules_Structure.md").is_file(),
              "T4 冲突副本存在")
        check(not (book4 / "remote-only-4.txt").exists(), "T4 本地未拉入远端内容")

        # T5 foreign remote content
        remote5 = root / "remote5.git"
        cloud.seed_remote(remote5, "main", {"README.md": "foreign content"})
        book5 = new_book("book5")
        cfg5 = make_config("cfg5", str(remote5))
        code, result = run_sync(book5, cfg5)
        check(code == 4 and result["status"] == "conflict", "T5 外部仓库 -> conflict")
        check(not (book5 / "README.md").exists(), "T5 外部内容未进本地")

        # T6 privacy BLOCK incl. index encoded re-scan
        book6 = new_book("book6")
        remote6 = root / "remote6.git"
        cloud.init_bare(str(remote6))
        cfg6 = make_config("cfg6", str(remote6))
        plain6 = "ghp_" + "S" * 30
        decoded6 = "password" + "=" + "T" * 16
        encoded6 = base64.b64encode(decoded6.encode("utf-8")).decode("ascii")
        with open(book6 / "Rules_Structure.md", "a", encoding="utf-8") as handle:
            handle.write("\n" + plain6 + "\n")
        index6 = book6 / "00_index.md"
        index6.write_text(index6.read_text(encoding="utf-8").rstrip()
                          + "\n\n<!-- note: " + encoded6 + " -->\n", encoding="utf-8")
        cloud.check_casebook(str(book6))
        snapshot6 = root / "snap6"
        cloud.copy_snapshot(str(book6), str(snapshot6))
        blocked6, _ = cloud.scan_sync_snapshot(str(snapshot6))
        index_hit = [item for item in blocked6
                     if item["path"] == "00_index.md" and item.get("encoded") == "base64"]
        check(bool(index_hit), "T6 索引文件编码复扫命中（encoded=base64）")
        print("T6_INDEX_HIT " + json.dumps(index_hit[0], ensure_ascii=False))
        code, result = run_sync(book6, cfg6)
        check(code == 5 and result["status"] == "blocked", "T6 隐私 BLOCK：退出5/blocked")
        check(cloud.remote_head(str(remote6), "main") is None, "T6 远端未创建")
        check(any(item["path"] == "00_index.md" for item in result["blocked_files"]),
              "T6 blocked_files 含索引")
        state_text = json.dumps(read_state(cfg6), ensure_ascii=False)
        result_text = json.dumps(result, ensure_ascii=False)
        check(plain6 not in state_text and encoded6 not in state_text
              and decoded6 not in state_text and plain6 not in result_text
              and encoded6 not in result_text, "T6 状态/结果不含完整值")

        # T7 credential URL rejection
        token7 = "ghp_" + "U" * 30
        try:
            cloud.validate_repo_url("https://" + "user" + ":" + token7
                                    + "@github.com/owner/repo")
            check(False, "T7 内嵌凭据 URL 被拒绝")
        except cloud.CloudError as error:
            check(token7 not in str(error), "T7 内嵌凭据 URL 被拒绝且不回显")
        book7 = new_book("book7")
        token_cfg = root / "cfg7" / "cloud.json"
        token_url = "https://" + "user" + ":" + token7 + "@github.com/owner/repo"
        values7 = cloud.make_test_config(token_url, "main")
        values7["provider"] = "github"
        values7.pop("test_local", None)
        cloud.save_config(str(token_cfg), values7)
        env7 = os.environ.copy()
        env7[LOG_ENV] = str(root / "sync.log")
        env7[CONFLICT_ENV] = str(root / "conflicts")
        run7 = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "sync",
             "--casebook", str(book7), "--config", str(token_cfg), "--format", "json"],
            cwd=HERE, env=env7, capture_output=True, text=True, encoding="utf-8",
            timeout=10, creationflags=CREATE_NO_WINDOW)
        check(run7.returncode == 2 and token7 not in (run7.stdout + run7.stderr),
              "T7 同步配置含凭据 -> 退出2/不回显")
        state7_path = Path(state_path(str(token_cfg)))
        check(not state7_path.exists()
              or token7 not in state7_path.read_text(encoding="utf-8"),
              "T7 状态不含凭据")

        # T8 retry cap
        book8 = new_book("book8")
        cfg8 = make_config("cfg8", str(root / "missing8.git"))
        code, result = run_sync(book8, cfg8, timeout=1, max_attempts=3)
        check(code == 3 and result["attempts"] == 3, "T8 重试上限 attempts=3")
        check(read_state(cfg8).get("retry_count") == 3, "T8 状态 retry_count=3")

        # T9/T10 non-blocking local write and local != sync
        book9 = new_book("book9")
        remote9 = root / "remote9.git"
        cloud.init_bare(str(remote9))
        slow9 = "--upload-pack=sleep 20; " + remote9.as_posix()
        cfg9 = make_config("cfg9", slow9, timeout_seconds=1, max_attempts=1)
        draft9 = root / "draft9.md"
        write_draft(str(draft9), "同步非阻塞测试形状")
        env9 = os.environ.copy()
        env9[CONFIG_ENV] = cfg9
        env9[LOG_ENV] = str(root / "sync.log")
        env9[CONFLICT_ENV] = str(root / "conflicts")
        started = time.perf_counter()
        manage = subprocess.run(
            [sys.executable, os.path.join(HERE, "manage_casebook.py"), "create",
             "--casebook", str(book9), "--source", str(draft9),
             "--origin", "execution_failure", "--scope", "global",
             "--confidence", "low", "--dedup-checked"],
            cwd=os.path.dirname(HERE), env=env9, capture_output=True,
            text=True, encoding="utf-8", timeout=30, creationflags=CREATE_NO_WINDOW)
        elapsed9 = time.perf_counter() - started
        print("T9_LOCAL_CREATE_SECONDS {:.3f}".format(elapsed9))
        check(manage.returncode == 0 and elapsed9 < 3.0,
              "T9 本地 create < 3s（真实计时 {:.3f}s）".format(elapsed9))
        check("CREATED" in manage.stdout and "dedup-checked=yes" in manage.stdout,
              "T9 本地写入成功且有 dedup 行")
        check("synced" not in manage.stdout.lower()
              and "backed up" not in manage.stdout.lower(),
              "T10 本地输出不宣称同步成功")
        deadline = time.monotonic() + 15
        sync_state9 = {}
        while time.monotonic() < deadline:
            sync_state9 = read_state(cfg9)
            if sync_state9.get("status") == "failed":
                break
            time.sleep(0.1)
        check(sync_state9.get("status") == "failed" and sync_state9.get("pending") is True,
              "T9 稍后状态 failed/pending，非 synced")
        status9 = status_payload(str(book9), cfg9)[1]
        check(status9.get("status") == "failed" and status9.get("pending") is True,
              "T9 status JSON failed/pending")

        # T11 no pull
        other11 = root / "other11"
        cloud.clone_repo(str(remote1), str(other11), "main")
        (other11 / "remote-only-11.txt").write_text("remote only\n", encoding="utf-8")
        cloud.commit_all(str(other11), "remote only")
        cloud.run_git(["push", "origin", "main"], cwd=str(other11))
        code, result = run_sync(book1, cfg1, timeout=5, max_attempts=1)
        check(code == 4 and result["status"] == "conflict", "T11 远端新增 -> conflict")
        check(not (book1 / "remote-only-11.txt").exists(), "T11 本地不拉取远端文件")

        # T12 disabled
        cfg12 = root / "cfg12" / "cloud.json"
        cloud.save_config(str(cfg12), {"version": 1, "enabled": False, "choice": "local"})
        code, result = run_sync(book1, str(cfg12))
        check(code == 0 and result["status"] == "disabled", "T12 禁用：退出0/disabled")

        # T13 concurrent trigger
        book13 = new_book("book13")
        remote13 = root / "remote13.git"
        cloud.init_bare(str(remote13))
        slow13 = "--upload-pack=sleep 20; " + remote13.as_posix()
        cfg13 = make_config("cfg13", slow13, timeout_seconds=2, max_attempts=1)
        env13 = os.environ.copy()
        env13[LOG_ENV] = str(root / "sync.log")
        env13[CONFLICT_ENV] = str(root / "conflicts")
        worker_a = subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "sync",
             "--casebook", str(book13), "--config", cfg13,
             "--timeout", "2", "--max-attempts", "1", "--backoff", "0",
             "--format", "json"],
            cwd=HERE, env=env13, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", creationflags=CREATE_NO_WINDOW)
        deadline = time.monotonic() + 5
        locked_state = {}
        while time.monotonic() < deadline:
            locked_state = read_state(cfg13)
            if locked_state.get("status") == "syncing":
                break
            time.sleep(0.05)
        check(locked_state.get("status") == "syncing", "T13 worker A 持锁中")
        started = time.monotonic()
        second = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "trigger", "--wait",
             "--casebook", str(book13), "--config", cfg13,
             "--timeout", "1", "--max-attempts", "1", "--backoff", "0",
             "--format", "json"],
            cwd=HERE, env=env13, capture_output=True, text=True, encoding="utf-8",
            timeout=5, creationflags=CREATE_NO_WINDOW)
        elapsed13 = time.monotonic() - started
        print("T13_SECOND_TRIGGER_SECONDS {:.3f}".format(elapsed13))
        second_result = json.loads(second.stdout) if second.stdout.strip() else {}
        check(second.returncode == 0 and elapsed13 < 2
              and second_result.get("reason") == "locked"
              and second_result.get("pending") is True,
              "T13 二次 trigger 立即返回 locked/pending")
        worker_a.wait(timeout=10)
        check(worker_a.returncode == 3, "T13 worker A 超时结束")
        remote13b = root / "remote13b.git"
        cloud.init_bare(str(remote13b))
        cfg13_data = cloud.load_config(cfg13)
        cfg13_data["repo"] = str(remote13b)
        cloud.save_config(cfg13, cfg13_data)
        code, result = run_sync(book13, cfg13, timeout=5, max_attempts=1)
        check(code == 0 and result["status"] == "synced", "T13 锁释放后正常同步")

        # T14 state atomic write interruption
        book14 = new_book("book14")
        cfg14 = make_config("cfg14", str(root / "missing14.git"))
        write_state(cfg14, {"status": "pending", "pending": True, "marker": "old"})
        env14 = os.environ.copy()
        env14[CRASH_ENV] = "syncing"
        env14[LOG_ENV] = str(root / "sync.log")
        env14[CONFLICT_ENV] = str(root / "conflicts")
        crashed = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "sync",
             "--casebook", str(book14), "--config", cfg14,
             "--timeout", "1", "--max-attempts", "1", "--backoff", "0",
             "--format", "json"],
            cwd=HERE, env=env14, capture_output=True, text=True, encoding="utf-8",
            timeout=10, creationflags=CREATE_NO_WINDOW)
        check(crashed.returncode == 17, "T14 状态写入中断退出 17")
        intact = json.loads(Path(state_path(cfg14)).read_text(encoding="utf-8"))
        print("T14_STATE_AFTER " + json.dumps(intact, ensure_ascii=False))
        check(intact.get("status") == "pending" and intact.get("marker") == "old",
              "T14 主状态文件仍是旧的有效 JSON")

        # T15 mirror deletion
        book15 = new_book("book15")
        remote15 = root / "remote15.git"
        cloud.init_bare(str(remote15))
        cfg15 = make_config("cfg15", str(remote15))
        check(run_sync(book15, cfg15)[0] == 0, "T15 首次镜像同步")
        extra15 = book15 / "extra15.txt"
        extra15.write_text("extra", encoding="utf-8")
        check(run_sync(book15, cfg15)[0] == 0, "T15 新增文件同步")
        extra15.unlink()
        check(run_sync(book15, cfg15)[0] == 0, "T15 删除后同步")
        verify15 = root / "verify15"
        cloud.clone_repo(str(remote15), str(verify15), "main")
        check(not (verify15 / "extra15.txt").exists(), "T15 远端不再包含已删除文件")

        # T16 cross-stage E2E: new process create -> auto sync -> new process recall
        book16 = new_book("book16")
        remote16 = root / "remote16.git"
        cloud.init_bare(str(remote16))
        cfg16 = make_config("cfg16", str(remote16))
        draft16 = root / "draft16.md"
        write_draft(str(draft16), "跨阶段端到端形状")
        env16 = os.environ.copy()
        env16[CONFIG_ENV] = cfg16
        env16[LOG_ENV] = str(root / "sync.log")
        env16[CONFLICT_ENV] = str(root / "conflicts")
        created16 = subprocess.run(
            [sys.executable, os.path.join(HERE, "manage_casebook.py"), "create",
             "--casebook", str(book16), "--source", str(draft16),
             "--origin", "execution_failure", "--scope", "global",
             "--confidence", "low", "--dedup-checked"],
            cwd=os.path.dirname(HERE), env=env16, capture_output=True,
            text=True, encoding="utf-8", timeout=30, creationflags=CREATE_NO_WINDOW)
        check(created16.returncode == 0 and "CREATED" in created16.stdout
              and "dedup-checked=yes" in created16.stdout,
              "T16 新进程 create 成功")
        deadline = time.monotonic() + 15
        state16 = {}
        while time.monotonic() < deadline:
            state16 = read_state(cfg16)
            if state16.get("status") == "synced":
                break
            time.sleep(0.1)
        check(state16.get("status") == "synced" and state16.get("pending") is False,
              "T16 自动同步达到 synced")
        recalled = subprocess.run(
            [sys.executable, os.path.join(HERE, "search_memory.py"),
             "--casebook", str(book16), "--query", "跨阶段端到端形状",
             "--limit", "5", "--format", "json"],
            cwd=os.path.dirname(HERE), capture_output=True, text=True,
            encoding="utf-8", timeout=30, creationflags=CREATE_NO_WINDOW)
        recalled_data = json.loads(recalled.stdout) if recalled.stdout.strip() else {}
        check(any(item.get("name") == "跨阶段端到端形状"
                  for item in recalled_data.get("candidates", [])),
              "T16 新进程能召回新案例")
        cases16 = [name for name in os.listdir(book16 / "cases")
                   if name.startswith("C-") and name.endswith(".md")]
        check(len(cases16) == 1, "T16 无重复案例")

        # T17 session ends / worker killed
        book17 = new_book("book17")
        draft17 = root / "draft17.md"
        write_draft(str(draft17), "会话中断同步形状")
        env17local = os.environ.copy()
        env17local["AI_EXP_LIB_SYNC_DISABLE"] = "1"
        created17 = subprocess.run(
            [sys.executable, os.path.join(HERE, "manage_casebook.py"), "create",
             "--casebook", str(book17), "--source", str(draft17),
             "--origin", "execution_failure", "--scope", "global",
             "--confidence", "low", "--dedup-checked"],
            cwd=os.path.dirname(HERE), env=env17local, capture_output=True,
            text=True, encoding="utf-8", timeout=30, creationflags=CREATE_NO_WINDOW)
        check(created17.returncode == 0, "T17 本地写入成功")
        before17 = sync_digest(book17)[0]
        slow17 = root / "remote17.git"
        cloud.init_bare(str(slow17))
        cfg17 = make_config("cfg17", "--upload-pack=sleep 5; " + slow17.as_posix(),
                            timeout_seconds=10, max_attempts=1)
        env17 = os.environ.copy()
        env17[LOG_ENV] = str(root / "sync.log")
        env17[CONFLICT_ENV] = str(root / "conflicts")
        worker17 = subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "sync",
             "--casebook", str(book17), "--config", cfg17,
             "--timeout", "10", "--max-attempts", "1", "--backoff", "0",
             "--format", "json"],
            cwd=HERE, env=env17, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW)
        deadline = time.monotonic() + 5
        state17 = {}
        while time.monotonic() < deadline:
            state17 = read_state(cfg17)
            if state17.get("status") == "syncing":
                break
            time.sleep(0.05)
        check(state17.get("status") == "syncing", "T17 worker 已持锁运行")
        worker17.kill()
        try:
            worker17.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        check(Path(state_path(cfg17)).is_file(), "T17 状态文件存在")
        killed_state = json.loads(Path(state_path(cfg17)).read_text(encoding="utf-8"))
        check(killed_state.get("status") in ("syncing", "pending", "failed"),
              "T17 杀死后状态有效")
        check(sync_digest(book17)[0] == before17, "T17 本地案例/索引不变")
        cases17 = [name for name in os.listdir(book17 / "cases")
                   if name.startswith("C-") and name.endswith(".md")]
        check(len(cases17) == 1, "T17 无重复案例")
        good17 = root / "remote17b.git"
        cloud.init_bare(str(good17))
        cfg17_data = cloud.load_config(cfg17)
        cfg17_data["repo"] = str(good17)
        cloud.save_config(cfg17, cfg17_data)
        code, result = run_sync(book17, cfg17, timeout=5, max_attempts=1)
        check(code == 0 and result["status"] == "synced", "T17 下一次同步成功（锁已释放）")

        print("RESULT: {} PASS".format(passed))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="ai-experience-library Phase 3 one-way sync")
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="command")
    for name, required in (("trigger", True), ("sync", True), ("retry", True), ("status", False)):
        child = sub.add_parser(name)
        child.add_argument("--casebook", required=required, default=None)
        child.add_argument("--config")
        child.add_argument("--format", choices=("json", "text"), default="json")
        if name in ("trigger", "sync", "retry"):
            child.add_argument("--timeout", type=int)
            child.add_argument("--max-attempts", type=int)
            child.add_argument("--backoff", type=float, default=DEFAULT_BACKOFF)
        if name == "trigger":
            child.add_argument("--wait", action="store_true")
    return parser


def main():
    args = build_parser().parse_args()
    if args.selftest:
        return selftest()
    if not args.command:
        build_parser().print_help()
        return 2
    try:
        if args.command in ("sync", "retry"):
            code, result = sync_once(args.casebook, args.config,
                                     args.timeout, args.max_attempts, args.backoff)
        elif args.command == "trigger":
            code, result = trigger(args.casebook, args.config, args.wait,
                                   args.timeout, args.max_attempts, args.backoff)
        else:
            code, result = status_payload(args.casebook, args.config)
    except SyncConfigError as error:
        print("FAIL SYNC " + cloud.compact_error(str(error)))
        return 2
    except (SyncError, cloud.CloudError) as error:
        print("FAIL SYNC " + cloud.compact_error(str(error)))
        return 1
    if args.format == "text":
        print(render_text(result))
    else:
        print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
