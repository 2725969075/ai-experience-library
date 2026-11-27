#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""manage_casebook.py — Phase 1 case lifecycle (v2).

Commands:
  create        新建 C- 案例，默认 provisional，并立即写入索引
  update        只对 v2 C- 追加证据/变体，更新 hit_count/updated_at
  status        对 v2 C- 做状态迁移
  list          列出案例
  rebuild-index 从案例重建索引，可迁移旧历史链
  --selftest    临时库正反向自测

Legacy C-/D- 在 v2.0 只读：update/status 拒绝 legacy 案例，不因 Phase 5 完成自动开放。
所有写命令要求显式 --casebook，不触碰 ~/.ai-casebook，不调用云备份。
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

import casebook_model as model
import privacy_filter as privacy

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK_SCRIPT = os.path.join(HERE, "check_casebook.py")
SYNC_SCRIPT = os.path.join(HERE, "sync_memory.py")
LOCK_DIR = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "locks")
CHECK_TIMEOUT = 60
SYNC_TRIGGER_ENABLED = False


def trigger_sync(base):
    if not SYNC_TRIGGER_ENABLED:
        return
    if os.environ.get("AI_EXP_LIB_SYNC_DISABLE") == "1":
        return
    config = os.environ.get("AI_EXP_LIB_SYNC_CONFIG")
    if not config:
        config = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "cloud.json")
    config = os.path.abspath(os.path.expanduser(config))
    try:
        data = json.loads(Path(config).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not data.get("enabled") or data.get("auto_sync") is False:
        return
    command = [sys.executable, SYNC_SCRIPT, "trigger",
               "--casebook", base, "--config", config, "--format", "json"]
    try:
        subprocess.run(command, cwd=HERE, timeout=2, capture_output=True,
                       creationflags=CREATE_NO_WINDOW)
    except Exception as error:
        print("WARN sync: trigger failed: {}".format(type(error).__name__))


class CasebookError(Exception):
    pass


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


class Transaction:
    def __init__(self):
        self.original = {}
        self.final = {}

    def set_text(self, path, text):
        key = os.path.abspath(path)
        if key not in self.original:
            self.original[key] = Path(key).read_bytes() if os.path.exists(key) else None
        self.final[key] = text.encode("utf-8")

    def delete(self, path):
        key = os.path.abspath(path)
        if key not in self.original:
            self.original[key] = Path(key).read_bytes() if os.path.exists(key) else None
        self.final[key] = None

    def ensure_unchanged(self):
        for key, original in self.original.items():
            path = Path(key)
            current = path.read_bytes() if path.exists() else None
            if current != original:
                raise CasebookError("写入前重读失败：{} 已被其他进程修改".format(key))

    def commit(self):
        temps = []
        try:
            for key, data in self.final.items():
                path = Path(key)
                if data is None:
                    if path.exists():
                        path.unlink()
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_name(path.name + ".tmp")
                temps.append(temp)
                temp.write_bytes(data)
                os.replace(temp, path)
        except Exception:
            for temp in temps:
                if temp.exists():
                    temp.unlink()
            self.rollback()
            raise

    def rollback(self):
        for key, data in self.original.items():
            path = Path(key)
            if data is None:
                if path.exists():
                    path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)


def case_files(base, prefix):
    folder = Path(base, "cases") if prefix == "C" else Path(base, "cases", "_drafts")
    if not folder.is_dir():
        return []
    return sorted(folder.glob("{}-*.md".format(prefix)))


def find_case(base, case_id):
    if not re.fullmatch(r"[CD]-\d{3,}", case_id or ""):
        raise CasebookError("非法案例编号：{}".format(case_id))
    prefix = case_id[0]
    for path in case_files(base, prefix):
        if path.name.startswith(case_id + "_") or path.stem == case_id:
            return path
    raise CasebookError("案例不存在：{}".format(case_id))


def index_path(base):
    return Path(base, "00_index.md")


def read_index(base, required=True):
    path = index_path(base)
    if not path.is_file():
        if required:
            raise CasebookError("索引不存在：{}；先运行 rebuild-index --write".format(path))
        return model.parse_index_text("")
    return model.parse_index_text(read_text(path))


def chain_text(index):
    match = re.match(r"^\*\*转正链\*\*[：:]\s*(.*)$", index.get("chain", ""))
    value = match.group(1).strip() if match else ""
    return value or "无"


def next_c_id(base, index):
    numbers = []
    for path in case_files(base, "C"):
        match = re.match(r"C-(\d+)", path.name)
        if match:
            numbers.append(int(match.group(1)))
    # 只扫描已分配编号的来源：C 文件名、索引、归档、转正链。
    # 不扫描正文里的任意 C- 引用：related/参见 可能指向不存在的高号，扫正文会把编号推高。
    texts = [index.get("text", "")]
    archive = Path(base, "archive", "ledger-history.md")
    if archive.is_file():
        texts.append(read_text(archive))
    for text in texts:
        numbers.extend(int(value) for value in re.findall(r"C-(\d+)", text))
    return "C-{:03d}".format(max(numbers, default=0) + 1)


def ensure_no_duplicate_shape(base, case, exclude=None):
    shape = model.normalize_shape(case.get("name"))
    if not shape:
        raise CasebookError("形状名为空")
    for path in case_files(base, "C") + case_files(base, "D"):
        if exclude and os.path.abspath(path) == os.path.abspath(exclude):
            continue
        other = model.parse_case_file(str(path))
        if model.normalize_shape(other.get("name")) == shape:
            raise CasebookError("发现同形状条目：{}；请用 update 追加变体，不要建双编号".format(path.name))


def build_index_text(base, cases, note):
    rows = [model.index_row_from_case(case) for case in cases]
    existing = read_index(base, required=False)
    return model.render_index(rows, note, chain_text(existing))


def collect_cases(base):
    cases = []
    for path in case_files(base, "C"):
        case = model.parse_case_file(str(path))
        case["file"] = path.name
        cases.append(case)
    return cases


def validate_library_cases(cases, base, quiet=False):
    errors = []
    warnings = []
    for case in cases:
        mode = "strict" if case.get("v2") else "legacy"
        case_errors, case_warnings = model.validate_case(case, mode=mode, casebook=base)
        errors.extend("{}: {}".format(case.get("id"), item) for item in case_errors)
        warnings.extend(case_warnings)
    for warning in warnings:
        print(warning)
    if errors:
        raise CasebookError("案例校验失败：\n  - " + "\n  - ".join(errors[:20]))


def run_checker(base):
    try:
        result = subprocess.run(
            [sys.executable, CHECK_SCRIPT, "--casebook", base, "--mode", "auto"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=CHECK_TIMEOUT,
            creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise CasebookError("账目校验超时（{} 秒）".format(CHECK_TIMEOUT))
    return result


def commit_and_check(transaction, base, quiet=False):
    transaction.ensure_unchanged()
    transaction.commit()
    result = run_checker(base)
    if result.returncode != 0:
        transaction.rollback()
        print(result.stdout, end="")
        raise CasebookError("账目校验失败，所有写操作已回滚")
    if quiet:
        for line in result.stdout.splitlines():
            if line.startswith("WARN:"):
                print(line)
        print("PASS 账目校验")
    else:
        print(result.stdout, end="")


def lock_path(base):
    digest = hashlib.sha256(os.path.abspath(base).encode("utf-8")).hexdigest()[:16]
    return os.path.join(LOCK_DIR, digest + ".lock")


@contextlib.contextmanager
def casebook_lock(base, timeout=10):
    os.makedirs(LOCK_DIR, exist_ok=True)
    handle = open(lock_path(base), "a+b")
    acquired = False
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            deadline = time.monotonic() + timeout
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise CasebookError("另一个案例库写操作正在运行")
                    time.sleep(0.1)
        else:
            import fcntl
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise CasebookError("另一个案例库写操作正在运行")
                    time.sleep(0.1)
        yield
    finally:
        try:
            if acquired:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def require_v2_index(base):
    index = read_index(base, required=True)
    if not index["is_v2"]:
        raise CasebookError("索引不是 v2；先运行 rebuild-index --write --migrate-history")
    return index


def create_case(base, source, origin, scope, project, confidence, family,
                short_name, tags, related, playbook, dedup_checked, quiet=False):
    if not dedup_checked:
        raise CasebookError("create 必须带 --dedup-checked，先查索引和草稿区")
    index = require_v2_index(base)
    source_path = Path(source)
    if not source_path.is_file():
        raise CasebookError("草稿正文不存在：{}".format(source))
    findings = privacy.scan_bytes(source_path.read_bytes())
    for field_name, field_value in (("--tags", tags), ("--family", family),
                                    ("--short-name", short_name),
                                    ("--related", related),
                                    ("--playbook", playbook)):
        if field_value:
            findings.extend(privacy.scan_field(field_value, field_name))
    blocked, warned = privacy.split_findings(findings)
    for item in warned:
        print(privacy.format_finding(item))
    if blocked:
        for item in blocked:
            print(privacy.format_finding(item))
        raise CasebookError("敏感信息命中，写入已取消（共 {} 处）".format(len(blocked)))
    raw = read_text(source_path)
    parsed = model.parse_case_text(raw)
    if parsed.get("meta"):
        raise CasebookError("源正文已含元数据；不要重复 create")
    if parsed.get("id"):
        raise CasebookError("源正文标题已含编号；create 会分配新编号")
    if not parsed.get("name"):
        raise CasebookError("源正文缺少形状名")
    if len((parsed.get("redline") or "").strip()) > 30:
        raise CasebookError("新建案例红线必须≤30，实际 {} 字".format(
            len((parsed.get("redline") or "").strip())))
    if str(parsed.get("legacy_redline") or "").lower() == "true":
        raise CasebookError("新建案例禁止设置 legacy_redline")
    ensure_no_duplicate_shape(base, parsed)
    if scope == "project" and not project:
        raise CasebookError("scope=project 时必须提供 --project")
    if scope == "global" and project:
        raise CasebookError("scope=global 时不能提供 --project")
    if project and not model.PROJECT_RE.match(project):
        raise CasebookError("project 名称非法：{}".format(project))
    if origin not in model.SOURCES:
        raise CasebookError("source 非法：{}".format(origin))
    if confidence not in model.CONFIDENCES:
        raise CasebookError("confidence 非法：{}".format(confidence))
    tag_list = [item.strip() for item in (tags or "").split(",") if item.strip()]
    related_list = [item.strip() for item in (related or "").split(",") if item.strip()]
    if playbook and (os.path.isabs(playbook)
                     or re.match(r"^[A-Za-z]:", playbook)
                     or playbook.startswith("\\\\")):
        raise CasebookError("--playbook 必须是相对案例库的路径：{}".format(playbook))
    if playbook and not os.path.exists(os.path.join(base, playbook)):
        raise CasebookError("playbook 指针不存在：{}".format(playbook))

    case_id = next_c_id(base, index)
    now = model.now_iso_us()
    values = {
        "schema": "2", "id": case_id, "name": parsed["name"],
        "scope": scope,
        "project": "null" if not project else project,
        "status": "provisional", "confidence": confidence,
        "source": origin, "created_at": now, "updated_at": now,
        "hit_count": "0",
        "tags": ", ".join(tag_list) or "null",
        "related": ", ".join(related_list) or "null",
        "playbook": playbook or "null",
    }
    if family:
        values["family"] = family
    lines = raw.splitlines()
    title_index = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    lines[title_index] = "# {} {}".format(case_id, parsed["name"])
    source_with_title = "\n".join(lines).rstrip() + "\n"
    new_text = model.insert_metadata(source_with_title, values)
    new_case = model.parse_case_text(new_text)
    errors, warnings = model.validate_case(
        new_case, mode="strict", casebook=base, exceptions={},
        enforce_exceptions=True, ledger_error="新建案例禁止 legacy_redline")
    for warning in warnings:
        print(warning)
    if errors:
        raise CasebookError("新案例校验失败：" + "；".join(errors))
    name = model.safe_name(short_name or parsed["name"])
    case_path = Path(base, "cases", "{}_{}.md".format(case_id, name))
    if case_path.exists():
        raise CasebookError("目标案例已存在：{}".format(case_path.name))
    new_case["file"] = case_path.name
    cases = collect_cases(base) + [new_case]
    new_index = build_index_text(base, cases, "创建 {}，provisional".format(case_id))
    transaction = Transaction()
    transaction.set_text(case_path, new_text)
    transaction.set_text(index_path(base), new_index)
    commit_and_check(transaction, base, quiet)
    print("CREATED {} status=provisional hit_count=0 index=updated path=cases/{}".format(
        case_id, case_path.name))
    print("dedup-checked=yes")
    trigger_sync(base)
    return case_id


def update_case(base, case_id, note, quiet=False):
    require_v2_index(base)
    path = find_case(base, case_id)
    case = model.parse_case_file(str(path))
    if not case.get("v2"):
        raise CasebookError("legacy C-/D- 在 v2.0 拒绝 update；真实库保持只读")
    note = model.collapse(note)
    # 变体行本身会写入日期；note 里的前置日期去掉，避免出现双日期。
    note = re.sub(r"^\d{4}-\d{2}-\d{2}\s*[：:]\s*", "", note).strip()
    if not note:
        raise CasebookError("update 必须带非空 --note")
    findings = privacy.scan_text(note)
    blocked, warned = privacy.split_findings(findings)
    for item in warned:
        print(privacy.format_finding(item))
    if blocked:
        for item in blocked:
            print(privacy.format_finding(item))
        raise CasebookError("敏感信息命中，更新已取消（共 {} 处）".format(len(blocked)))
    existing_notes = []
    for item in case.get("variants", []):
        parts = re.split(r"[：:]", item, 1)
        existing_notes.append(model.collapse(parts[1] if len(parts) == 2 else parts[0]))
    if note in existing_notes:
        raise CasebookError("相同变体说明已存在，拒绝重复计数")
    new_hit = (case.get("hit_count") or 0) + 1
    new_updated = model.next_updated(case.get("updated_at"))
    values = model.meta_values(case, hit_count=str(new_hit), updated_at=new_updated)
    new_text = model.rewrite_metadata(case["text"], values)
    new_text = model.append_variant(new_text, note)
    new_case = model.parse_case_text(new_text)
    errors, warnings = model.validate_case(new_case, mode="strict",
                                           expected_id=case["id"], casebook=base)
    for warning in warnings:
        print(warning)
    if errors:
        raise CasebookError("更新校验失败：" + "；".join(errors))
    if model.protected_hash(case) != model.protected_hash(new_case):
        raise CasebookError("update 改变了受保护正文/元数据，已拒绝")
    transaction = Transaction()
    transaction.set_text(path, new_text)
    commit_and_check(transaction, base, quiet)
    print("UPDATED {} hit_count={} updated_at={} variant=appended".format(
        case["id"], new_hit, new_updated))
    trigger_sync(base)


TRANSITIONS = {
    "provisional": ("verified", "superseded", "archived"),
    "verified": ("superseded", "archived"),
    "superseded": ("archived",),
    "archived": (),
}


def status_case(base, case_id, target, reason, confidence=None, quiet=False):
    require_v2_index(base)
    path = find_case(base, case_id)
    case = model.parse_case_file(str(path))
    if not case.get("v2"):
        raise CasebookError("legacy C-/D- 在 v2.0 拒绝 status；真实库保持只读")
    if target not in model.STATUSES:
        raise CasebookError("目标状态非法：{}".format(target))
    if not reason.strip():
        raise CasebookError("status 必须带非空 --reason")
    current = case.get("status")
    if target == current:
        raise CasebookError("目标状态与当前状态相同：{}".format(target))
    if target not in TRANSITIONS.get(current, ()):
        raise CasebookError("不允许状态迁移：{} -> {}".format(current, target))
    new_confidence = confidence or case.get("confidence")
    if target == "verified":
        if new_confidence not in ("medium", "high"):
            raise CasebookError("verified 要求 confidence 为 medium/high；请显式传 --confidence")
    if new_confidence not in model.CONFIDENCES:
        raise CasebookError("confidence 非法：{}".format(new_confidence))
    new_updated = model.next_updated(case.get("updated_at"))
    values = model.meta_values(case, status=target, confidence=new_confidence,
                               updated_at=new_updated)
    new_text = model.rewrite_metadata(case["text"], values)
    new_case = model.parse_case_text(new_text)
    errors, warnings = model.validate_case(new_case, mode="strict",
                                           expected_id=case["id"], casebook=base)
    for warning in warnings:
        print(warning)
    if errors:
        raise CasebookError("状态迁移校验失败：" + "；".join(errors))
    if model.protected_hash(case) != model.protected_hash(new_case):
        raise CasebookError("status 改变了受保护正文/元数据，已拒绝")
    new_case["file"] = path.name
    cases = []
    for item in collect_cases(base):
        cases.append(new_case if item["id"] == new_case["id"] else item)
    new_index = build_index_text(base, cases, "{} -> {}：{}".format(
        case["id"], target, model.collapse(reason)))
    transaction = Transaction()
    transaction.set_text(path, new_text)
    transaction.set_text(index_path(base), new_index)
    commit_and_check(transaction, base, quiet)
    print("STATUS {} {} -> {} confidence={} updated_at={}".format(
        case["id"], current, target, new_confidence, new_updated))
    trigger_sync(base)


def list_cases(base, status=None, scope=None):
    for path in case_files(base, "C"):
        case = model.parse_case_file(str(path))
        if status and case.get("status") != status:
            continue
        if scope and case.get("scope") != scope:
            continue
        print("{}\t{}\t{}\t{}\thits={}\tupdated={}".format(
            case.get("id"), case.get("name"), case.get("scope"),
            case.get("status"), case.get("hit_count"),
            case.get("updated_at") or "unknown"))


def rebuild_index(base, check=False, write=False, migrate_history=False,
                  dry_run=False, quiet=False):
    if check and write:
        raise CasebookError("--check 与 --write 不能同时使用")
    if migrate_history and not write:
        raise CasebookError("--migrate-history 必须与 --write 一起使用")
    existing = read_index(base, required=False)
    cases = collect_cases(base)
    validate_library_cases(cases, base, quiet)
    rows = [model.index_row_from_case(case) for case in cases]
    chain = chain_text(existing)
    new_index = model.render_index(rows, "rebuild-index", chain)
    if check:
        if not existing.get("is_v2"):
            print("FAIL 现有索引不是 v2；需 rebuild-index --write")
            return 1
        diffs = model.compare_rows(existing["rows"], rows)
        if "此前" in existing.get("ledger", ""):
            diffs.append("对账行仍含历史链；需 --migrate-history")
        if existing.get("health"):
            diffs.append("索引仍含健康行")
        existing_chain = re.sub(r"^\*\*转正链\*\*[：:]\s*", "", existing.get("chain", "")).strip()
        if existing_chain != chain and chain != "无":
            diffs.append("转正链不一致")
        if diffs:
            print("FAIL 索引与案例不一致：")
            for diff in diffs:
                print("  - " + diff)
            return 1
        print("PASS 索引可重建且与现有行一致")
        return 0
    if dry_run:
        print("DRY-RUN 将生成 {} 行；索引={}；链={}".format(len(rows), index_path(base), chain))
        return 0
    if not write:
        raise CasebookError("请指定 --check、--write 或 --dry-run")
    history = model.ledger_history_text(existing.get("text", "")) if migrate_history else ""
    archive_path = Path(base, "archive", "ledger-history.md")
    backup_path = None
    transaction = Transaction()
    if index_path(base).is_file():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup_path = Path(base, "archive", "index-backup-{}.md".format(stamp))
        transaction.set_text(backup_path, read_text(index_path(base)))
    transaction.set_text(index_path(base), new_index)
    if history:
        existing_history = read_text(archive_path) if archive_path.is_file() else ""
        transaction.set_text(archive_path, (existing_history.rstrip() + "\n\n" if existing_history else "") + history)
    commit_and_check(transaction, base, quiet)
    print("REBUILT index rows={} backup={} history={}".format(
        len(rows), backup_path.name if backup_path else "none",
        "archive/ledger-history.md" if history else "none"))
    return 0


def source_text(shape, redline="先验证再宣称"):
    return """# {shape}

**信号**：出现可复现的测试信号。

**事故**：临时自测构造的真实路径与关键证据。

**根因**：把未验证状态误当成已验证。

**红线**：{redline}

**检查**：运行独立断言并核对退出码与输出。

*变体*：无
""".format(shape=shape, redline=redline)


def selftest():
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="manage-v2-selftest-") as temp:
        base = os.path.join(temp, "book")
        os.makedirs(os.path.join(base, "cases", "_drafts"))
        os.makedirs(os.path.join(base, "archive"))
        write_text(os.path.join(base, "00_index.md"),
                   model.render_index([], "seed", "无"))
        write_text(os.path.join(base, "cases", "_drafts", "README.md"),
                   "# _drafts/\n\n当前草稿数：0\n")
        source = os.path.join(temp, "source.md")
        write_text(source, source_text("自测形状"))
        cid = create_case(base, source, "execution_failure", "global", None,
                          "low", "§T 自测", None, None, None, None, True, True)
        check(cid == "C-001", "create 分配 C-001")
        case = model.parse_case_file(str(find_case(base, cid)))
        check(case["status"] == "provisional" and case["hit_count"] == 0,
              "create 后 provisional / hit_count=0")
        index = read_index(base)
        check(index["is_v2"] and len(index["rows"]) == 1,
              "create 后索引立即可见")
        before_cases = len(case_files(base, "C"))
        before_index = hashlib.sha256(Path(index_path(base)).read_bytes()).hexdigest()
        secret_value = "ghp_" + "Z" * 30
        secret_draft = os.path.join(temp, "secret_draft.md")
        write_text(secret_draft, source_text("敏感拦截形状").replace(
            "**根因**：把未验证状态误当成已验证。",
            "**根因**：把未验证状态误当成已验证。凭据 " + secret_value))
        try:
            create_case(base, secret_draft, "execution_failure", "global", None,
                        "low", None, None, None, None, None, True, True)
            raise AssertionError("敏感草稿未被拒绝")
        except CasebookError:
            pass
        check(len(case_files(base, "C")) == before_cases,
              "敏感草稿拒绝后案例数不变")
        check(hashlib.sha256(Path(index_path(base)).read_bytes()).hexdigest() == before_index,
              "敏感草稿拒绝后索引哈希不变")
        before_case_bytes = find_case(base, cid).read_bytes()
        try:
            update_case(base, cid, "追加 " + secret_value, True)
            raise AssertionError("敏感 note 未被拒绝")
        except CasebookError:
            pass
        after_case_bytes = find_case(base, cid).read_bytes()
        check(after_case_bytes == before_case_bytes,
              "敏感 note 拒绝后案例正文不变")
        before_hash = model.protected_hash(case)
        before_updated = case["updated_at"]
        update_case(base, cid, "第二次同类证据", True)
        case2 = model.parse_case_file(str(find_case(base, cid)))
        check(case2["hit_count"] == 1 and case2["updated_at"] != before_updated,
              "update 更新 hit_count/updated_at")
        check(model.protected_hash(case2) == before_hash,
              "update 不改事故/根因/红线等受保护正文")
        check(any("第二次同类证据" in item for item in case2["variants"]),
              "update 追加变体")
        try:
            status_case(base, cid, "verified", "证据不足", None, True)
            raise AssertionError("verified 低 confidence 未被拒绝")
        except CasebookError:
            pass
        status_case(base, cid, "verified", "复现两次", "medium", True)
        case3 = model.parse_case_file(str(find_case(base, cid)))
        check(case3["status"] == "verified" and case3["confidence"] == "medium",
              "status 迁移为 verified/medium")
        check(any(row["id"] == cid and row["status"] == "verified"
                  for row in read_index(base)["rows"]), "status 更新索引")
        old_hash = model.protected_hash(case3)
        try:
            status_case(base, cid, "provisional", "非法回退", None, True)
            raise AssertionError("verified -> provisional 未被拒绝")
        except CasebookError:
            pass
        status_case(base, cid, "superseded", "被更好经验替代", None, True)
        case4 = model.parse_case_file(str(find_case(base, cid)))
        check(case4["status"] == "superseded" and model.protected_hash(case4) == old_hash,
              "superseded 迁移保留正文")
        check(rebuild_index(base, check=True) == 0, "rebuild-index --check 通过")
        legacy_path = os.path.join(base, "cases", "C-002_旧式案例.md")
        write_text(legacy_path, source_text("旧式案例").replace("# 旧式案例", "# C-002 旧式案例")
                   .replace("**事故**：", "**事故**（2026-01-01）："))
        check(rebuild_index(base, write=True) == 0, "索引可纳入 legacy 案例")
        try:
            update_case(base, "C-002", "不允许", True)
            raise AssertionError("legacy update 未被拒绝")
        except CasebookError:
            pass
        bad = os.path.join(temp, "bad_check.py")
        write_text(bad, "import sys\nsys.exit(1)\n")
        saved = globals()["CHECK_SCRIPT"]
        try:
            globals()["CHECK_SCRIPT"] = bad
            source2 = os.path.join(temp, "source2.md")
            write_text(source2, source_text("回滚形状"))
            try:
                create_case(base, source2, "execution_failure", "global", None,
                            "low", "§T 自测", None, None, None, None, True, True)
                raise AssertionError("校验失败未阻止 create")
            except CasebookError:
                pass
        finally:
            globals()["CHECK_SCRIPT"] = saved
        check(not any("回滚形状" in p.name for p in case_files(base, "C")),
              "校验失败后无残留新案例")
        print("RESULT: {} PASS".format(passed))
    return 0


def add_base(parser):
    parser.add_argument("--casebook", required=True)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--no-cloud", action="store_true", help=argparse.SUPPRESS)


def build_parser():
    parser = argparse.ArgumentParser(description="ai-experience-library Phase 1 案例管理")
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="command")

    create = sub.add_parser("create", help="新建 provisional 案例并写入索引")
    add_base(create)
    create.add_argument("--source", required=True)
    create.add_argument("--origin", required=True, choices=model.SOURCES)
    create.add_argument("--scope", choices=model.SCOPES, default="global")
    create.add_argument("--project")
    create.add_argument("--confidence", choices=model.CONFIDENCES, default="low")
    create.add_argument("--family")
    create.add_argument("--short-name")
    create.add_argument("--tags")
    create.add_argument("--related")
    create.add_argument("--playbook")
    create.add_argument("--dedup-checked", action="store_true")

    update = sub.add_parser("update", help="v2 C- 追加证据/变体")
    add_base(update)
    update.add_argument("case_id")
    update.add_argument("--note", required=True)

    status = sub.add_parser("status", help="v2 C- 状态迁移")
    add_base(status)
    status.add_argument("case_id")
    status.add_argument("--to", required=True, choices=model.STATUSES)
    status.add_argument("--reason", required=True)
    status.add_argument("--confidence", choices=model.CONFIDENCES)

    list_parser = sub.add_parser("list", help="列出案例")
    add_base(list_parser)
    list_parser.add_argument("--status", choices=model.STATUSES)
    list_parser.add_argument("--scope", choices=model.SCOPES)

    rebuild = sub.add_parser("rebuild-index", help="从案例重建索引")
    add_base(rebuild)
    rebuild.add_argument("--check", action="store_true")
    rebuild.add_argument("--write", action="store_true")
    rebuild.add_argument("--migrate-history", action="store_true")
    rebuild.add_argument("--dry-run", action="store_true")
    return parser


def main():
    global SYNC_TRIGGER_ENABLED
    args = build_parser().parse_args()
    if args.selftest:
        return selftest()
    SYNC_TRIGGER_ENABLED = True
    if not args.command:
        build_parser().print_help()
        return 2
    base = os.path.abspath(os.path.expanduser(args.casebook))
    if not os.path.isdir(base):
        print("FAIL CASEBOOK 目录不存在：{}".format(base))
        return 1
    try:
        with casebook_lock(base):
            if args.command == "create":
                create_case(base, args.source, args.origin, args.scope, args.project,
                            args.confidence, args.family, args.short_name,
                            args.tags, args.related, args.playbook,
                            args.dedup_checked, args.quiet)
            elif args.command == "update":
                update_case(base, args.case_id, args.note, args.quiet)
            elif args.command == "status":
                status_case(base, args.case_id, args.to, args.reason,
                            args.confidence, args.quiet)
            elif args.command == "list":
                list_cases(base, args.status, args.scope)
            elif args.command == "rebuild-index":
                return rebuild_index(base, args.check, args.write,
                                     args.migrate_history, args.dry_run, args.quiet)
        return 0
    except (CasebookError, model.ModelError) as error:
        print("FAIL " + str(error))
        return 1
    except Exception as error:
        print("FAIL 未预期错误：{}: {}".format(type(error).__name__, error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
