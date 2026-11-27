#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cloud_casebook.py — 案例库 Git 快照备份与显式恢复。

安装后必须询问使用者是否启用：choose local 记录纯本地选择，setup 配置
GitHub/Gitee 专用仓库。status 三态：无选择记录退出 3 / 已选纯本地退出 0 /
已配置按同步状态输出。未记录选择时 stop_gate 会拦截完成宣称。
"""
import argparse
import base64
import contextlib
import ctypes
import datetime
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
from check_skill import scan_text_leaks, text_views

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHECK_SCRIPT = os.path.join(HERE, "check_casebook.py")
MANAGE_SCRIPT = os.path.join(HERE, "manage_casebook.py")
DEFAULT_CASEBOOK = str(Path.home() / ".ai-casebook")
DEFAULT_CONFIG = str(Path.home() / "​.ai-exp-lib" / "cloud.json")
MARKER_NAME = ".ai-experience-library-backup.json"
MARKER_FORMAT = "ai-experience-library-casebook-v1"
DEFAULT_BRANCH = "ai-experience-library-casebook"
_timeout_raw = os.environ.get("AI_EXP_LIB_GIT_TIMEOUT", "20")
if not _timeout_raw.isdigit() or int(_timeout_raw) < 1:
    raise SystemExit("AI_EXP_LIB_GIT_TIMEOUT 必须是正整数秒数")
GIT_TIMEOUT = int(_timeout_raw)
EXCLUDED_DIRS = {".git", "__pycache__"}
EXCLUDED_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
SENSITIVE_NAMES = {"id_rsa", "id_ed25519", "credentials.json"}
EXTRA_PRIVACY_PATTERNS = [
    ("mobile-phone", re.compile(r"(?<!\d)(?:\+86[- ]?)?1[3-9]\d{9}(?!\d)")),
    ("id-card", re.compile(
        r"(?<!\d)\d{6}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    # 前置排除类字符 + 限长本地段：没有 @ 的大段文本不能触发灾难性回溯。
    # 第三项是预过滤必含字符，scan_text_leaks 会先做子串判断再跑正则。
    ("email", re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"), "@"),
    ("private-ip", re.compile(r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")),
]


class CloudError(Exception):
    pass


class ConflictError(CloudError):
    pass


class ConfirmationError(CloudError):
    pass


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def compact_error(text):
    text = re.sub(r"https?://[^\s/@]+:[^\s/@]+@", "https://<redacted>@", text)
    text = re.sub(r"https?://[^\s/@]+@", "https://<redacted>@", text)
    text = re.sub(r"\b(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]+\b", "<redacted-token>", text)
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{16,}\b", "<redacted-key>", text)
    text = re.sub(r"(?i)\b(token|password|passwd|pwd|secret|api[_-]?key)([=:]\s*)[^\s&\"']+",
                  r"\1\2<redacted>", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1200]


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def git_executable():
    executable = shutil.which("git")
    if not executable:
        raise CloudError("未找到 git；请先安装 Git 再启用云端备份")
    return executable


def terminate_process_tree(process, job=None):
    """超时后杀整棵进程树：只杀 git.exe 会留下孙进程（如 upload-pack 里的 sleep）
    持有输出管道，communicate 会一直等到孙进程自然结束，实际返回时刻远超设定超时。"""
    if job:
        try:
            _kernel32().TerminateJobObject(job, 1)
        except (OSError, AttributeError):
            pass
    if process.poll() is not None:
        return
    if os.name == "nt":
        if not job:
            # 用环境变量拼系统目录，避免包内出现盘符路径字面量（绝对路径扫描自匹配）。
            system_root = os.environ.get("SystemRoot") or (
                os.environ.get("SystemDrive", "C:") + os.sep + "Windows")
            taskkill = os.path.join(system_root, "System32", "taskkill.exe")
            try:
                subprocess.run([taskkill, "/F", "/T", "/PID", str(process.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                               creationflags=CREATE_NO_WINDOW)
            except (OSError, subprocess.SubprocessError):
                pass
    else:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except OSError:
            pass
    try:
        process.kill()
    except OSError:
        pass


# Windows 没有进程组语义，taskkill /T 在 shim 链上会漏掉孙进程；
# 用 Job Object 的 kill-on-close 把 git 及其全部后代放进同一作业，超时一次终止。
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_KERNEL32 = None


class _JobBasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _JobIoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _JobExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JobBasicLimit),
        ("IoInfo", _JobIoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kernel32():
    global _KERNEL32
    if _KERNEL32 is None:
        from ctypes import wintypes
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.CreateJobObjectW.restype = wintypes.HANDLE
        api.CreateJobObjectW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
        api.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int,
                                                ctypes.c_void_p, wintypes.DWORD)
        api.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        api.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        api.CloseHandle.argtypes = (wintypes.HANDLE,)
        _KERNEL32 = api
    return _KERNEL32


def create_kill_job(process):
    if os.name != "nt":
        return None
    try:
        from ctypes import wintypes
        api = _kernel32()
        job = api.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _JobExtendedLimit()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not api.SetInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                           ctypes.byref(info), ctypes.sizeof(info)):
            api.CloseHandle(job)
            return None
        if not api.AssignProcessToJobObject(job, wintypes.HANDLE(int(process._handle))):
            api.CloseHandle(job)
            return None
        return job
    except (OSError, AttributeError, ValueError):
        return None


def close_kill_job(job):
    if job:
        try:
            _kernel32().CloseHandle(job)
        except (OSError, AttributeError):
            pass


def run_git(arguments, cwd=None, timeout=None, allowed=(0,)):
    if timeout is None:
        timeout = GIT_TIMEOUT
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "Never"
    env["LC_ALL"] = "C"
    popen_kwargs = ({"creationflags": CREATE_NO_WINDOW} if os.name == "nt"
                    else {"start_new_session": True})
    # 输出写临时文件而不是管道：孙进程即使短暂存活也只能占文件句柄，
    # 不会让读取方等到它退出（管道 EOF 取决于最后一个写端关闭）。
    with tempfile.TemporaryFile(prefix="ai-experience-library-git-") as sink:
        try:
            process = subprocess.Popen(
                [git_executable()] + list(arguments), cwd=cwd,
                stdout=sink, stderr=subprocess.STDOUT, env=env, **popen_kwargs)
        except OSError as error:
            raise CloudError(f"git {arguments[0]} 无法启动：{error}")
        job = create_kill_job(process)
        try:
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                terminate_process_tree(process, job)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
                raise CloudError(f"git {arguments[0]} 超时（{timeout} 秒）")
        finally:
            close_kill_job(job)
        sink.seek(0)
        output = sink.read().decode("utf-8", errors="replace")
    if process.returncode not in allowed:
        output = compact_error(output or f"exit {process.returncode}")
        raise CloudError(f"git {arguments[0]} 失败：{output}")
    return subprocess.CompletedProcess(arguments, process.returncode, output)


def validate_repo_url(repo, provider="auto"):
    if not isinstance(repo, str) or not repo.strip():
        raise CloudError("仓库链接不能为空")
    repo = repo.strip()
    if re.search(r"\s", repo) or "@" in repo.split("://", 1)[-1].split("/", 1)[0]:
        if not re.match(r"^(?:git@|ssh://git@)", repo):
            raise CloudError("仓库链接不能内嵌账号或凭据")
    host = None
    path = None
    if repo.startswith("https://"):
        from urllib.parse import urlsplit
        parsed = urlsplit(repo)
        host = parsed.hostname
        path = parsed.path
        if parsed.username or parsed.password or parsed.port or parsed.query or parsed.fragment:
            raise CloudError("仓库链接不能内嵌凭据、端口、查询参数或片段")
    elif repo.startswith("git@"):
        match = re.fullmatch(r"git@([^:]+):(.+)", repo)
        if not match:
            raise CloudError("SSH 仓库链接格式不正确")
        host, path = match.groups()
    elif repo.startswith("ssh://git@"):
        from urllib.parse import urlsplit
        parsed = urlsplit(repo)
        host = parsed.hostname
        path = parsed.path
        if parsed.username != "git" or parsed.password or parsed.port or parsed.query or parsed.fragment:
            raise CloudError("SSH 仓库链接格式不正确")
    else:
        raise CloudError("只接受 github.com 或 gitee.com 的 HTTPS/SSH 仓库链接")
    path = "/" + (path or "").lstrip("/")
    host = (host or "").lower()
    expected = {"github.com": "github", "gitee.com": "gitee"}.get(host)
    if not expected:
        raise CloudError("只接受 github.com 或 gitee.com 仓库")
    if provider not in ("auto", expected):
        raise CloudError(f"仓库平台与 --provider 不一致：链接属于 {expected}")
    match = re.fullmatch(r"/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?", path or "")
    if not match:
        raise CloudError("仓库链接应形如 https://github.com/所有者/仓库名")
    owner, name = match.groups()
    if owner in (".", "..") or name in (".", ".."):
        raise CloudError("仓库所有者和名称不合法")
    return {"provider": expected, "host": host, "owner": owner, "name": name, "repo": repo}


def validate_branch(branch):
    if not isinstance(branch, str) or not branch or branch.startswith("-"):
        raise CloudError("分支名不能为空或以 '-' 开头")
    if any(part in ("", ".", "..") for part in branch.split("/")):
        raise CloudError("分支名包含空段、'.' 或 '..'")
    if branch.endswith((".", "/", ".lock")) or "@{" in branch or any(ord(ch) < 32 for ch in branch):
        raise CloudError("分支名不合法")
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", branch):
        raise CloudError("分支名包含不合法字符")
    return branch


def validate_subdir(subdir):
    if subdir in (None, ""):
        return ""
    if not isinstance(subdir, str) or "\\" in subdir or re.search(r"[\x00-\x1f]", subdir):
        raise CloudError("备份子目录必须使用 POSIX 路径")
    path = PurePosixPath(subdir)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise CloudError("备份子目录不能是绝对路径或包含 '..'")
    return path.as_posix()


def validate_config(config):
    if not isinstance(config, dict) or config.get("version") != 1:
        raise CloudError("云端配置版本不受支持")
    if not isinstance(config.get("enabled"), bool):
        raise CloudError("云端配置缺少 enabled 布尔值")
    if config.get("choice") == "local" and not config.get("repo"):
        if config["enabled"] is not False:
            raise CloudError("纯本地选择配置不得启用备份")
        return config
    provider = config.get("provider")
    repo = config.get("repo")
    if provider == "local":
        if config.get("test_local") is not True or not isinstance(repo, str) or not repo:
            raise CloudError("本地测试仓库配置无效")
    else:
        parsed = validate_repo_url(repo, provider)
        provider = parsed["provider"]
    validate_branch(config.get("branch"))
    validate_subdir(config.get("subdir", ""))
    if config.get("visibility") not in ("private", "public"):
        raise CloudError("云端配置缺少可见性确认")
    if config["visibility"] == "public" and config.get("public_confirmed") is not True:
        raise CloudError("公开仓库缺少明确确认")
    return config


def config_path(args):
    return os.path.abspath(os.path.expanduser(args.config))


def state_path(config_file):
    # 状态文件随配置文件名派生，避免同目录多配置共享 state 导致冲突检查被跳过；
    # 默认配置 cloud.json 保留旧名 state.json，兼容既有安装。
    path = Path(config_file)
    if path.name == "cloud.json":
        return str(path.with_name("state.json"))
    return str(path.with_name(path.name + ".state.json"))


def load_config(path):
    path = Path(path)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CloudError(f"无法读取云端配置：{error}")
    return validate_config(data)


def save_config(path, config):
    atomic_json(path, config)


def load_state(path):
    path = Path(path)
    if not path.is_file():
        return {"status": "pending", "pending": True}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CloudError(f"无法读取同步状态：{error}")
    if not isinstance(data, dict):
        raise CloudError("同步状态格式不正确")
    return data


def save_state(path, state):
    atomic_json(path, state)


def mark_failure(path, state, error):
    failed = dict(state)
    failed["status"] = "conflict" if isinstance(error, ConflictError) else "error"
    failed["pending"] = True
    failed["last_error"] = compact_error(str(error))
    failed["last_error_at"] = utc_now()
    try:
        save_state(path, failed)
    except OSError:
        pass
    return failed


@contextlib.contextmanager
def exclusive_lock(path, timeout=10):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")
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
                        raise CloudError("另一个云端备份或恢复操作正在运行")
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
                        raise CloudError("另一个云端备份或恢复操作正在运行")
                    time.sleep(0.1)
        yield
    finally:
        try:
            # 未持锁时不得解锁：对未锁区域解锁会抛 PermissionError，掩盖真实的锁竞争错误。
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


def check_casebook(path):
    try:
        result = subprocess.run(
            [sys.executable, CHECK_SCRIPT, "--casebook", str(path)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=30,
            creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise CloudError("案例库账目校验超时")
    if result.returncode != 0:
        raise CloudError("案例库账目校验失败：" + compact_error(result.stdout))
    return result.stdout


def walk_files(root):
    root = Path(root)
    if not root.is_dir():
        raise CloudError(f"案例库目录不存在：{root}")
    for dirpath, dirnames, filenames in os.walk(str(root), followlinks=False):
        for name in list(dirnames):
            path = Path(dirpath, name)
            if name in EXCLUDED_DIRS:
                dirnames.remove(name)
            elif path.is_symlink():
                raise CloudError(f"拒绝备份符号链接：{path.relative_to(root)}")
        for name in filenames:
            if name in EXCLUDED_FILES or name == MARKER_NAME:
                continue
            path = Path(dirpath, name)
            if path.is_symlink():
                raise CloudError(f"拒绝备份符号链接：{path.relative_to(root)}")
            if path.is_file():
                yield path


def scan_privacy(root):
    issues = []
    root = Path(root)
    for path in walk_files(root):
        rel = path.relative_to(root).as_posix()
        lower = path.name.lower()
        if lower.startswith(".env") or path.suffix.lower() in SENSITIVE_SUFFIXES or lower in SENSITIVE_NAMES:
            issues.append(f"{rel}: 敏感文件名")
            continue
        try:
            raw = path.read_bytes()
        except OSError as error:
            issues.append(f"{rel}: 无法读取（{error}）")
            continue
        labels = set()
        paths = set()
        # 编码不是脱敏：UTF-16 原文转文本视图，Base64 解出明文后回扫（F-12-04/F-71）。
        for view in text_views(raw):
            view_labels, view_paths = scan_text_leaks(view, EXTRA_PRIVACY_PATTERNS)
            labels |= view_labels
            paths |= view_paths
        for label in sorted(labels):
            issues.append(f"{rel}: 疑似{label}")
        # 机器路径扫描不限扩展名：白名单外的沉默不是干净（.log/.vue/无扩展名都查）。
        for label in sorted(paths):
            issues.append(f"{rel}: 机器绝对路径（{label}）")
    return issues


def scan_sync_snapshot(root):
    """Phase 3 sync scan: privacy_filter BLOCK/WARN over every snapshot file."""
    import privacy_filter
    blocked = []
    warned = []
    seen = set()
    root = Path(root)
    for path in walk_files(root):
        rel = path.relative_to(root).as_posix()
        lower = path.name.lower()
        if lower.startswith(".env") or path.suffix.lower() in SENSITIVE_SUFFIXES or lower in SENSITIVE_NAMES:
            record = {"path": rel, "rule": "sensitive-file-name"}
            key = (rel, record["rule"])
            if key not in seen:
                seen.add(key)
                blocked.append(record)
            continue
        try:
            findings = privacy_filter.scan_file(path)
        except OSError:
            record = {"path": rel, "rule": "unreadable"}
            key = (rel, record["rule"])
            if key not in seen:
                seen.add(key)
                blocked.append(record)
            continue
        for item in findings:
            record = {"path": rel, "rule": item["rule"]}
            if item.get("encoded"):
                record["encoded"] = item["encoded"]
            key = (record["path"], record["rule"], record.get("encoded"))
            if key in seen:
                continue
            seen.add(key)
            if item["severity"] == "BLOCK":
                blocked.append(record)
            else:
                warned.append(record)
    return blocked, warned


def require_private(root):
    issues = scan_privacy(root)
    if issues:
        detail = "；".join(issues[:20])
        if len(issues) > 20:
            detail += f"；另有 {len(issues) - 20} 项"
        raise CloudError("隐私检查阻止上传：" + detail)
    return len(list(walk_files(root)))


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def snapshot_digest(root):
    digest = hashlib.sha256()
    count = 0
    total = 0
    for path in sorted(walk_files(root), key=lambda item: item.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(size).encode("ascii"))
        digest.update(b"\0")
        digest.update(file_hash(path).encode("ascii"))
        digest.update(b"\n")
        count += 1
        total += size
    return digest.hexdigest(), count, total


def copy_snapshot(source, target):
    source = Path(source)
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    for path in walk_files(source):
        rel = path.relative_to(source)
        destination = target / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)


def read_marker(target):
    path = Path(target, MARKER_NAME)
    if not path.is_file():
        return None
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ConflictError("远端备份标记损坏，拒绝覆盖")
    if marker.get("format") != MARKER_FORMAT:
        raise ConflictError("远端目录属于其他备份格式，拒绝覆盖")
    return marker


def write_marker(target, branch, subdir):
    atomic_json(Path(target, MARKER_NAME), {
        "format": MARKER_FORMAT,
        "branch": branch,
        "subdir": subdir,
    })


def remote_head(repo, branch):
    ref = f"refs/heads/{branch}"
    result = run_git(["ls-remote", "--heads", repo, ref])
    heads = [line.split("\t", 1)[0] for line in result.stdout.splitlines() if "\t" in line]
    if len(heads) > 1:
        raise ConflictError("远端分支不唯一，拒绝覆盖")
    return heads[0] if heads else None


def prepare_worktree(worktree, repo, branch, head):
    worktree = Path(worktree)
    if head:
        run_git(["clone", "--depth", "1", "--single-branch", "--branch", branch, repo, str(worktree)])
    else:
        run_git(["init", str(worktree)])
        run_git(["checkout", "-b", branch], cwd=str(worktree))
        run_git(["remote", "add", "origin", repo], cwd=str(worktree))
    run_git(["config", "core.autocrlf", "false"], cwd=str(worktree))
    run_git(["config", "core.safecrlf", "false"], cwd=str(worktree))
    return run_git(["rev-parse", "HEAD"], cwd=str(worktree)).stdout.strip() if head else None


def target_path(worktree, subdir):
    return Path(worktree) if not subdir else Path(worktree, *PurePosixPath(subdir).parts)


def ensure_remote_compatible(worktree, target, subdir, head, state, local_digest):
    if not head:
        return False
    marker = read_marker(target)
    target_exists = Path(target).is_dir()
    target_files = list(walk_files(target)) if target_exists else []
    if marker is None:
        if target_files or not subdir:
            raise ConflictError("远端分支已有内容但缺少本 Skill 的备份标记；拒绝覆盖，请使用专用分支或子目录")
        return False
    previous = state.get("last_commit")
    if previous == head:
        # 远端是本机上次快照，将被本地已验证快照整体替换；
        # 旧布局备份（如 ASCII 迁移前的中文文件名）不参与新版账目判定。
        remote_digest, _, _ = snapshot_digest(target)
        return remote_digest == local_digest
    check_casebook(target)
    remote_digest, _, _ = snapshot_digest(target)
    if previous and head != previous:
        if remote_digest == local_digest:
            return True
        raise ConflictError("远端已被其他设备更新且本地也有未备份变更；已停止，不会强推覆盖")
    if not previous and remote_digest != local_digest:
        raise ConflictError("远端已有不同的案例库；如需恢复请运行 restore，而非直接覆盖")
    return remote_digest == local_digest


def clear_target(worktree, target, subdir):
    target = Path(target)
    if subdir:
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
        return
    for child in Path(worktree).iterdir():
        if child.name == ".git":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def commit_snapshot(worktree, branch):
    run_git(["add", "-A"], cwd=str(worktree))
    diff = run_git(["diff", "--cached", "--quiet"], cwd=str(worktree), allowed=(0, 1))
    if diff.returncode == 0:
        return None
    message = "ai-experience-library: backup " + utc_now()
    run_git([
        "-c", "user.name=ai-experience-library", "-c", "user.email=ai-experience-library@localhost",
        "-c", "commit.gpgsign=false", "commit", "-m", message,
    ], cwd=str(worktree))
    return run_git(["rev-parse", "HEAD"], cwd=str(worktree)).stdout.strip()


def synced_state(state, commit, digest, count, total, restored=False):
    updated = dict(state)
    updated.update({
        "status": "synced",
        "pending": False,
        "last_commit": commit,
        "manifest_hash": digest,
        "file_count": count,
        "total_bytes": total,
    })
    updated.pop("last_error", None)
    updated.pop("last_error_at", None)
    updated["last_restore_at" if restored else "last_success_at"] = utc_now()
    return updated


def backup_casebook(casebook, config_file):
    config = load_config(config_file)
    if config is None:
        print("CLOUD NO CHOICE RECORDED (local only; 安装后须询问使用者：choose local 或 setup)")
        return {"status": "not_configured", "pending": False}
    if not config["enabled"]:
        if config.get("choice") == "local" and not config.get("repo"):
            print("CLOUD LOCAL BY CHOICE (local only)")
            return {"status": "local_choice", "pending": False}
        print("CLOUD DISABLED (local only)")
        return {"status": "disabled", "pending": False}
    casebook = os.path.abspath(os.path.expanduser(casebook))
    state_file = state_path(config_file)
    state_dir = os.path.dirname(state_file)
    with exclusive_lock(os.path.join(state_dir, "cloud.lock")):
        state = load_state(state_file)
        try:
            with tempfile.TemporaryDirectory(prefix="backup-", dir=state_dir) as temp:
                # 先冻结快照：账目、隐私扫描、digest 与上传全部针对同一份字节，
                # 扫描之后的并发写入不会绕过隐私闸门进入远端。
                snapshot = os.path.join(temp, "snapshot")
                copy_snapshot(casebook, snapshot)
                check_casebook(snapshot)
                count = require_private(snapshot)
                local_digest, count, total = snapshot_digest(snapshot)
                head = remote_head(config["repo"], config["branch"])
                worktree = os.path.join(temp, "worktree")
                prepare_worktree(worktree, config["repo"], config["branch"], head)
                target = target_path(worktree, config["subdir"])
                if ensure_remote_compatible(worktree, target, config["subdir"], head, state, local_digest):
                    updated = synced_state(state, head, local_digest, count, total)
                    save_state(state_file, updated)
                    print(f"CLOUD ALREADY MATCHED commit={head} files={count}")
                    return updated
                clear_target(worktree, target, config["subdir"])
                copy_snapshot(snapshot, target)
                write_marker(target, config["branch"], config["subdir"])
                commit = commit_snapshot(worktree, config["branch"])
                if commit is None:
                    commit = run_git(["rev-parse", "HEAD"], cwd=worktree).stdout.strip()
                try:
                    run_git(["push", "--set-upstream", "origin", config["branch"]], cwd=worktree)
                except CloudError as error:
                    if "non-fast-forward" in str(error) or "fetch first" in str(error):
                        raise ConflictError("远端在推送前发生变化；已停止，不会强推覆盖") from error
                    raise
                verified = remote_head(config["repo"], config["branch"])
                if verified != commit:
                    raise CloudError("推送后远端提交核对不一致")
            updated = synced_state(state, commit, local_digest, count, total)
            save_state(state_file, updated)
            print(f"CLOUD BACKED UP commit={commit} files={count} bytes={total}")
            return updated
        except Exception as error:
            mark_failure(state_file, state, error)
            raise


def restore_casebook(casebook, config_file, yes=False, dry_run=False):
    config = load_config(config_file)
    if config is None or not config["enabled"]:
        raise CloudError("云端备份未配置或已停用，无法恢复")
    casebook = Path(os.path.abspath(os.path.expanduser(casebook)))
    state_file = state_path(config_file)
    state_dir = os.path.dirname(state_file)
    with exclusive_lock(os.path.join(state_dir, "cloud.lock")):
        state = load_state(state_file)
        try:
            head = remote_head(config["repo"], config["branch"])
            if not head:
                raise CloudError("远端备份分支不存在")
            with tempfile.TemporaryDirectory(prefix="restore-", dir=state_dir) as temp:
                worktree = os.path.join(temp, "worktree")
                snapshot = os.path.join(temp, "snapshot")
                prepare_worktree(worktree, config["repo"], config["branch"], head)
                target = target_path(worktree, config["subdir"])
                if read_marker(target) is None:
                    raise ConflictError("远端目录缺少本 Skill 的备份标记，拒绝恢复")
                check_casebook(target)
                copy_snapshot(target, snapshot)
                check_casebook(snapshot)
                digest, count, total = snapshot_digest(snapshot)
                if casebook.is_dir():
                    try:
                        local_digest, _, _ = snapshot_digest(casebook)
                        check_casebook(casebook)
                    except CloudError:
                        local_digest = None
                    if local_digest == digest:
                        updated = synced_state(state, head, digest, count, total, restored=True)
                        save_state(state_file, updated)
                        print(f"RESTORE NOT NEEDED commit={head} files={count}")
                        return updated
                if dry_run:
                    print(f"RESTORE PLAN commit={head} files={count} target={casebook} replace={casebook.exists()}")
                    return {"status": "dry-run", "pending": False, "commit": head}
                if casebook.exists() and not yes:
                    raise ConfirmationError("目标已有案例库；恢复会先把原目录整体移走，需明确加 --yes")
                previous = None
                if casebook.exists():
                    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                    previous = casebook.with_name(casebook.name + ".backup-" + stamp)
                    shutil.move(str(casebook), str(previous))
                casebook.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.move(snapshot, str(casebook))
                    check_casebook(casebook)
                except Exception:
                    if casebook.exists():
                        if casebook.is_dir():
                            shutil.rmtree(casebook)
                        else:
                            casebook.unlink()
                    if previous is not None and previous.exists():
                        shutil.move(str(previous), str(casebook))
                    raise
                updated = synced_state(state, head, digest, count, total, restored=True)
                save_state(state_file, updated)
                print(f"RESTORED commit={head} files={count} target={casebook}")
                if previous is not None:
                    print(f"PREVIOUS CASEBOOK {previous}")
                return updated
        except Exception as error:
            if not dry_run and not isinstance(error, ConfirmationError):
                mark_failure(state_file, state, error)
            raise


def prompt_text(prompt, hint):
    """交互读取；Git Bash 等环境把 /dev/null 当 tty 时 input 会抛 EOFError，
    必须转成带操作指引的业务错误，不能把裸 traceback 抛给用户（F-403）。"""
    try:
        return input(prompt).strip()
    except (EOFError, OSError):
        raise CloudError(f"非交互环境无法读取输入；{hint}")


def setup_config(args):
    repo = args.repo
    if not repo and sys.stdin.isatty():
        repo = prompt_text("GitHub/Gitee 仓库链接：", "请显式传 --repo <仓库链接>")
    if not repo:
        raise CloudError("setup 需要 --repo；安装方应先询问用户仓库链接")
    parsed = validate_repo_url(repo, args.provider)
    branch = validate_branch(args.branch)
    subdir = validate_subdir(args.subdir)
    if args.confirm_private:
        visibility = "private"
    elif args.allow_public:
        visibility = "public"
    elif sys.stdin.isatty():
        answer = prompt_text("确认该仓库为私有仓库？[y/N] ",
                             "请显式加 --confirm-private；公开仓库加 --allow-public").lower()
        if answer != "y":
            raise CloudError("未确认私有仓库；如确实使用公开仓库，请明确加 --allow-public")
        visibility = "private"
    else:
        raise CloudError("需要 --confirm-private；公开仓库需明确加 --allow-public")
    target = config_path(args)
    existing = load_config(target)
    if existing and existing.get("repo") != repo:
        raise CloudError("已有不同仓库配置；请先运行 disable 或备份旧配置后再切换")
    run_git(["ls-remote", "--heads", repo, f"refs/heads/{branch}"])
    config = {
        "version": 1,
        "enabled": True,
        "choice": parsed["provider"],
        "provider": parsed["provider"],
        "repo": repo,
        "branch": branch,
        "subdir": subdir,
        "visibility": visibility,
        "public_confirmed": visibility == "public",
        "created_at": (existing or {}).get("created_at", utc_now()),
        "updated_at": utc_now(),
    }
    save_config(target, config)
    print(f"CONFIGURED provider={parsed['provider']} branch={branch} subdir={subdir or '<root>'} visibility={visibility}")
    if not os.path.isdir(os.path.expanduser(args.casebook)):
        raise CloudError("配置已保存，但本地案例库不存在；请先初始化，或对已有云端数据运行 restore")
    return backup_casebook(args.casebook, target)


def choose_local(args):
    target = config_path(args)
    existing = load_config(target)
    if existing and existing.get("repo"):
        raise CloudError("已有仓库配置；停用请用 disable，choose local 只用于记录纯本地选择")
    config = {
        "version": 1,
        "enabled": False,
        "choice": "local",
        "created_at": (existing or {}).get("created_at", utc_now()),
        "updated_at": utc_now(),
    }
    save_config(target, config)
    print("CLOUD LOCAL BY CHOICE（已记录使用者选择：纯本地，不上传）")
    return config


def disable_config(args):
    target = config_path(args)
    config = load_config(target)
    if config is None:
        print("CLOUD NO CHOICE RECORDED（记录纯本地选择请用 choose local）")
        return {"status": "not_configured"}
    config["enabled"] = False
    config["updated_at"] = utc_now()
    save_config(target, config)
    print("CLOUD DISABLED；本地和云端数据均未删除")
    return config


def show_status(args):
    target = config_path(args)
    config = load_config(target)
    if config is None:
        print("CLOUD NO CHOICE RECORDED（安装后必须询问使用者：choose local 或 setup）")
        return 3
    if config.get("choice") == "local" and not config.get("repo"):
        print("CLOUD LOCAL BY CHOICE（使用者已选纯本地，不上传）")
        return 0
    print(f"CLOUD enabled={str(config['enabled']).lower()} provider={config['provider']} repo={config['repo']} branch={config['branch']} subdir={config['subdir'] or '<root>'} visibility={config['visibility']}")
    state = load_state(state_path(target))
    if not config["enabled"]:
        print("STATE disabled")
        return 0
    casebook = Path(os.path.abspath(os.path.expanduser(args.casebook)))
    if not casebook.is_dir():
        print("STATE local-casebook-missing")
        return 0
    digest, count, total = snapshot_digest(casebook)
    pending = state.get("pending", True) or state.get("manifest_hash") != digest
    print(f"STATE status={state.get('status', 'unknown')} pending={str(pending).lower()} files={count} bytes={total} commit={state.get('last_commit', '<none>')} last_success={state.get('last_success_at', '<none>')}")
    if state.get("last_error"):
        print("LAST ERROR " + compact_error(state["last_error"]))
    return 0


def make_test_config(remote, branch, subdir=""):
    return {
        "version": 1,
        "enabled": True,
        "provider": "local",
        "test_local": True,
        "repo": str(remote),
        "branch": branch,
        "subdir": subdir,
        "visibility": "private",
        "created_at": utc_now(),
    }


def init_temp_casebook(path):
    result = subprocess.run(
        [sys.executable, os.path.join(HERE, "init_casebook.py"), "--target", str(path)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW)
    if result.returncode != 0:
        raise AssertionError(result.stdout)


def init_bare(path):
    run_git(["init", "--bare", str(path)])


def clone_repo(remote, target, branch):
    run_git(["clone", "--branch", branch, str(remote), str(target)])


def commit_all(path, message):
    run_git(["add", "-A"], cwd=str(path))
    run_git(["-c", "user.name=test", "-c", "user.email=test@localhost", "commit", "-m", message], cwd=str(path))
    return run_git(["rev-parse", "HEAD"], cwd=str(path)).stdout.strip()


def seed_remote(remote, branch, files):
    init_bare(remote)
    seed = remote.with_name(remote.name + "-seed")
    run_git(["clone", str(remote), str(seed)])
    run_git(["checkout", "-b", branch], cwd=str(seed))
    for rel, content in files.items():
        path = seed / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    head = commit_all(seed, "seed")
    run_git(["push", "-u", "origin", branch], cwd=str(seed))
    return head


def selftest():
    passed = 0
    total = 50

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print(f"PASS {label}")

    with tempfile.TemporaryDirectory(prefix="ai-experience-library-cloud-selftest-") as temp:
        root = Path(temp)
        check(
            validate_repo_url("https://github.com/example/book.git")["provider"] == "github"
            and validate_repo_url("git@gitee.com:example/book.git")["provider"] == "gitee",
            "GitHub/Gitee HTTPS 与 SSH 地址识别")
        for bad in ("https://example.com/a/b", "https://user:pass@github.com/a/b", "../book"):
            try:
                validate_repo_url(bad)
                raise AssertionError("非法仓库地址被接受")
            except CloudError:
                pass
        check(True, "非法平台与内嵌凭据被拒绝")

        casebook = root / "book"
        remote = root / "remote.git"
        branch = "ai-experience-library-casebook"
        init_temp_casebook(casebook)
        init_bare(remote)
        config_file = root / "state" / "cloud.json"
        save_config(config_file, make_test_config(remote, branch))

        privacy = casebook / "privacy.txt"
        privacy.write_text("value=" + "ghp_" + "A" * 30, encoding="utf-8")
        try:
            backup_casebook(str(casebook), str(config_file))
            raise AssertionError("隐私样本未被拒绝")
        except CloudError as error:
            check("隐私检查" in str(error) and remote_head(str(remote), branch) is None,
                  "隐私失败阻止首次上传且不创建远端分支")
        privacy.unlink()

        probe = root / "probe"
        probe.mkdir()

        def sample_path(drive, sep, *parts):
            # 拼接构造样本：完整盘符路径字面量会命中包自身的绝对路径扫描。
            return drive + ":" + sep + sep.join(parts)

        (probe / "tool.js").write_text(
            "const ADB = '" + sample_path("D", "/", "tools", "adb.exe") + "';", encoding="utf-8")
        check(any("tool.js" in item and "机器绝对路径" in item for item in scan_privacy(probe)),
              ".js 正斜杠盘符路径被隐私扫描命中")
        (probe / "tool.js").unlink()
        (probe / "doc.md").write_text(
            "路径 `" + sample_path("D", "\\", "tools", "adb.exe") + "`", encoding="utf-8")
        check(any("doc.md" in item for item in scan_privacy(probe)),
              "反斜杠盘符路径仍被命中")
        (probe / "doc.md").write_text("see http://example.com/a and file:///sdcard/x", encoding="utf-8")
        check(not scan_privacy(probe), "URL 与 file:// 不误报机器路径")
        (probe / "doc.md").unlink()
        (probe / "run.log").write_text(
            "路径 " + sample_path("D", "\\", "tools", "case.md") + "\n", encoding="utf-8")
        (probe / "page.vue").write_text(
            "const p = '" + sample_path("D", "/", "tools", "case.md") + "';\n", encoding="utf-8")
        check(any("run.log" in i and "机器绝对路径" in i for i in scan_privacy(probe))
              and any("page.vue" in i for i in scan_privacy(probe)),
              "白名单外扩展名（.log/.vue）的机器路径不再漏检")
        (probe / "run.log").unlink()
        (probe / "page.vue").unlink()
        (probe / "url.md").write_text("参见 https://example.com/home/x 与 https://x.com/Users/a\n",
                                     encoding="utf-8")
        check(not scan_privacy(probe), "URL 内家目录路径不误报")
        (probe / "url.md").unlink()

        for prefix in ("gho_", "ghs_", "ghu_"):
            (probe / "tok.md").write_text("token" + ": " + prefix + "D" * 40, encoding="utf-8")
            check(any("tok.md" in i and "github-token" in i for i in scan_privacy(probe)),
                  f"{prefix} 令牌不再漏检")
        (probe / "tok.md").unlink()
        (probe / "key.md").write_text(
            "key: sk-ant-api03-" + "E" * 40 + "\nkey: sk-proj-" + "F" * 40, encoding="utf-8")
        check(any("key.md" in i and "openai-key" in i for i in scan_privacy(probe)),
              "sk-ant-/sk-proj- 带连字符密钥不再漏检")
        (probe / "key.md").unlink()
        (probe / "phone.md").write_text("联系电话 +8613812345678\n备用 13812345678\n", encoding="utf-8")
        check(any("phone.md" in i and "mobile-phone" in i for i in scan_privacy(probe)),
              "+86 前缀手机号不再被 lookbehind 挡住")
        (probe / "phone.md").unlink()
        (probe / "id.md").write_text("身份证 11010119900307851X\n", encoding="utf-8")
        check(any("id.md" in i and "id-card" in i for i in scan_privacy(probe)),
              "身份证号不再漏检")
        (probe / "id.md").unlink()
        (probe / "unc.md").write_text(
            "共享目录 " + "\\\\" + "fileserver" + "\\" + "share" + "\\" + "案例.md\n",
            encoding="utf-8")
        check(any("unc.md" in i and "unc-path" in i for i in scan_privacy(probe)),
              "UNC 路径不再漏检")
        (probe / "unc.md").unlink()
        (probe / "neg.md").write_text("订单号 123456789012345678 与 sk-short 不算密钥\n", encoding="utf-8")
        check(not scan_privacy(probe), "非证件事务号与短 sk- 串不误报")
        (probe / "neg.md").unlink()
        (probe / "enc.md").write_text(
            "encoded" + ": " + base64.b64encode(("ghp_" + "D" * 30).encode()).decode(),
            encoding="utf-8")
        check(any("enc.md" in i and "github-token" in i for i in scan_privacy(probe)),
              "Base64 编码令牌被解码复扫命中")
        (probe / "enc.md").unlink()
        (probe / "u16.md").write_bytes(("ghp_" + "E" * 30 + "\n").encode("utf-16"))
        check(any("u16.md" in i and "github-token" in i for i in scan_privacy(probe)),
              "UTF-16 编码令牌被解码复扫命中")
        (probe / "u16.md").unlink()
        (probe / "plain-b64.md").write_text(
            "note: " + base64.b64encode(b"a normal sentence, not a secret").decode(),
            encoding="utf-8")
        check(not scan_privacy(probe), "普通 Base64 文本不误报")
        (probe / "plain-b64.md").unlink()

        token = "ghp_" + "B" * 30
        redacted = compact_error(
            f"fatal: unable to access 'https://{token}@github.com/a/b.git/': err "
            f"token={token} sk-{'c' * 24}")
        check(token not in redacted and "sk-" + "c" * 24 not in redacted
              and "<redacted>" in redacted,
              "compact_error 脱敏 token@host 与 token=/sk- 形态")

        check(os.path.basename(state_path(str(root / "x" / "cloudA.json"))) != "state.json"
              and state_path(str(root / "x" / "cloudA.json")) != state_path(str(root / "x" / "cloudB.json"))
              and os.path.basename(state_path(str(root / "x" / "cloud.json"))) == "state.json",
              "state 文件名随配置派生且默认配置兼容旧名")

        lockfile = root / "nested.lock"
        with exclusive_lock(lockfile):
            try:
                with exclusive_lock(lockfile, timeout=0.3):
                    raise AssertionError("嵌套加锁未拒绝")
            except CloudError as error:
                check("正在运行" in str(error), "锁竞争报业务错误而非 PermissionError")

        inj_remote = root / "inject.git"
        inj_book = root / "inject-book"
        init_bare(inj_remote)
        init_temp_casebook(inj_book)
        inj_cfg = root / "inject-state" / "cloud.json"
        save_config(inj_cfg, make_test_config(inj_remote, "main"))
        orig_remote_head = remote_head

        def injecting_remote_head(repo, branch_name):
            (inj_book / "cases" / "_drafts" / "leaked.md").write_text(
                "token: " + "ghp_" + "C" * 30, encoding="utf-8")
            return orig_remote_head(repo, branch_name)

        globals()["remote_head"] = injecting_remote_head
        try:
            backup_casebook(str(inj_book), str(inj_cfg))
        finally:
            globals()["remote_head"] = orig_remote_head
        clone_repo(inj_remote, root / "verify-inject", "main")
        check(not (root / "verify-inject" / "cases" / "_drafts" / "leaked.md").exists(),
              "扫描后注入的密钥文件不进入远端（扫描与上传同一快照）")

        legacy_remote = root / "legacy.git"
        legacy_book = root / "legacy-book"
        init_bare(legacy_remote)
        init_temp_casebook(legacy_book)
        legacy_cfg = root / "legacy-state" / "cloud.json"
        save_config(legacy_cfg, make_test_config(legacy_remote, "main"))
        backup_casebook(str(legacy_book), str(legacy_cfg))
        legacy_wt = root / "legacy-wt"
        legacy_head = remote_head(str(legacy_remote), "main")
        prepare_worktree(str(legacy_wt), str(legacy_remote), "main", legacy_head)
        import migrate_casebook_ascii as mig
        reverse = {new: old for old, new in mig.TOKEN_MAP.items()}
        for path in legacy_wt.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            for new, old in reverse.items():
                text = text.replace(new, old)
            path.write_text(text, encoding="utf-8")
        (legacy_wt / "00_index.md").rename(legacy_wt / "00_索引.md")
        (legacy_wt / "Rules_Structure.md").rename(legacy_wt / "维护规则_结构条款.md")
        commit_snapshot(str(legacy_wt), "main")
        run_git(["push", "origin", "main"], cwd=str(legacy_wt))
        legacy_state_file = state_path(str(legacy_cfg))
        legacy_state = load_state(legacy_state_file)
        legacy_head_now = remote_head(str(legacy_remote), "main")
        legacy_state["last_commit"] = "0" * 40
        save_state(legacy_state_file, legacy_state)
        try:
            backup_casebook(str(legacy_book), str(legacy_cfg))
            raise AssertionError("他设备旧布局变更未走严格校验")
        except CloudError as error:
            check("账目校验失败" in str(error), "他设备变更的旧布局远端仍走严格账目校验")
        legacy_state["last_commit"] = legacy_head_now
        save_state(legacy_state_file, legacy_state)
        legacy_result = backup_casebook(str(legacy_book), str(legacy_cfg))
        check(legacy_result["status"] == "synced",
              "旧布局远端（本机上次快照）不阻塞迁移后备份")
        clone_repo(legacy_remote, root / "verify-legacy", "main")
        check((root / "verify-legacy" / "00_index.md").is_file()
              and not (root / "verify-legacy" / "00_索引.md").exists(),
              "迁移后备份把远端替换为 ASCII 布局")

        first = backup_casebook(str(casebook), str(config_file))
        head1 = remote_head(str(remote), branch)
        check(first["status"] == "synced" and head1 == first["last_commit"], "首次备份推送并核对远端提交")

        second = backup_casebook(str(casebook), str(config_file))
        check(second["last_commit"] == head1 and remote_head(str(remote), branch) == head1,
              "重复备份不产生空提交")

        rules = casebook / "Rules_Structure.md"
        rules.write_text(rules.read_text(encoding="utf-8") + "\ncloud test change\n", encoding="utf-8")
        third = backup_casebook(str(casebook), str(config_file))
        check(third["last_commit"] != head1, "案例库变更生成新提交")

        extra = casebook / "extra.txt"
        extra.write_text("temporary", encoding="utf-8")
        backup_casebook(str(casebook), str(config_file))
        head_before_delete = remote_head(str(remote), branch)
        extra.unlink()
        backup_casebook(str(casebook), str(config_file))
        clone_repo(remote, root / "verify-delete", branch)
        check(not (root / "verify-delete" / "extra.txt").exists()
              and remote_head(str(remote), branch) != head_before_delete,
              "文件删除同步到远端")

        good_repo = str(remote)
        rules.write_text(rules.read_text(encoding="utf-8") + "\noffline local change\n", encoding="utf-8")
        config = load_config(config_file)
        config["repo"] = str(root / "missing.git")
        save_config(config_file, config)
        try:
            backup_casebook(str(casebook), str(config_file))
            raise AssertionError("离线备份被误报成功")
        except CloudError:
            state = load_state(state_path(config_file))
            check(state["pending"] and "offline local change" in rules.read_text(encoding="utf-8"),
                  "断网保留本地写入并标记待备份")
        config["repo"] = good_repo
        save_config(config_file, config)
        backup_casebook(str(casebook), str(config_file))
        check(not load_state(state_path(config_file))["pending"], "恢复连接后重试成功")

        local_extra = casebook / "local-only.txt"
        local_extra.write_text("keep during dry-run", encoding="utf-8")
        restore_casebook(str(casebook), str(config_file), dry_run=True)
        check(local_extra.exists(), "恢复预演不改本地目录")
        try:
            restore_casebook(str(casebook), str(config_file))
            raise AssertionError("未确认覆盖却执行恢复")
        except CloudError:
            check(local_extra.exists(), "恢复已有目录必须显式确认")
        restored = restore_casebook(str(casebook), str(config_file), yes=True)
        check(restored["status"] == "synced" and not local_extra.exists(), "确认恢复后替换为远端快照")
        backups = list(root.glob("book.backup-*"))
        check(len(backups) == 1 and (backups[0] / "local-only.txt").exists(), "恢复前原案例库被完整保留")

        absent = root / "restored-absent"
        restore_casebook(str(absent), str(config_file), yes=True)
        check_casebook(absent)
        check(True, "空目录可恢复并通过账目校验")

        other = root / "other"
        clone_repo(remote, other, branch)
        other_rules = other / "Rules_Structure.md"
        other_rules.write_text(other_rules.read_text(encoding="utf-8") + "\nremote change\n", encoding="utf-8")
        remote_change = commit_all(other, "remote change")
        run_git(["push", "origin", branch], cwd=str(other))
        rules.write_text(rules.read_text(encoding="utf-8") + "\ncompeting local change\n", encoding="utf-8")
        try:
            backup_casebook(str(casebook), str(config_file))
            raise AssertionError("远端冲突被强推覆盖")
        except ConflictError:
            check(remote_head(str(remote), branch) == remote_change
                  and "competing local change" in rules.read_text(encoding="utf-8"),
                  "远端领先时拒绝强推且保留本地变更")

        foreign_remote = root / "foreign.git"
        seed_remote(foreign_remote, branch, {"README.md": "not a casebook"})
        foreign_book = root / "foreign-book"
        init_temp_casebook(foreign_book)
        foreign_config = root / "foreign-state" / "cloud.json"
        save_config(foreign_config, make_test_config(foreign_remote, branch))
        try:
            backup_casebook(str(foreign_book), str(foreign_config))
            raise AssertionError("外部仓库内容被覆盖")
        except ConflictError:
            clone_repo(foreign_remote, root / "foreign-verify", branch)
            check((root / "foreign-verify" / "README.md").read_text(encoding="utf-8") == "not a casebook",
                  "无备份标记的远端内容不被覆盖")

        subdir_remote = root / "subdir.git"
        seed_remote(subdir_remote, branch, {"README.md": "unrelated"})
        subdir_book = root / "subdir-book"
        init_temp_casebook(subdir_book)
        subdir_config = root / "subdir-state" / "cloud.json"
        save_config(subdir_config, make_test_config(subdir_remote, branch, "casebook"))
        backup_casebook(str(subdir_book), str(subdir_config))
        clone_repo(subdir_remote, root / "subdir-verify", branch)
        check((root / "subdir-verify" / "README.md").read_text(encoding="utf-8") == "unrelated"
              and (root / "subdir-verify" / "casebook" / "00_index.md").is_file(),
              "指定子目录备份不覆盖仓库其他文件")

        absent_config = root / "absent" / "cloud.json"
        check(show_status(build_parser().parse_args(
            ["status", "--config", str(absent_config), "--casebook", str(casebook)])) == 3,
            "无选择记录 status 退出 3")
        choice_config = root / "choice" / "cloud.json"
        choose_local(build_parser().parse_args(
            ["choose", "local", "--config", str(choice_config), "--casebook", str(casebook)]))
        recorded = load_config(choice_config)
        check(recorded.get("choice") == "local" and recorded["enabled"] is False,
            "choose local 写入使用者纯本地选择")
        check(show_status(build_parser().parse_args(
            ["status", "--config", str(choice_config), "--casebook", str(casebook)])) == 0,
            "choose 后 status 退出 0")
        try:
            choose_local(build_parser().parse_args(
                ["choose", "local", "--config", str(config_file), "--casebook", str(casebook)]))
            raise AssertionError("choose 覆盖了已有仓库配置")
        except CloudError:
            check(True, "choose 拒绝覆盖已有仓库配置")
        legacy_config = root / "legacy" / "cloud.json"
        save_config(legacy_config, make_test_config(remote, branch))
        check(show_status(build_parser().parse_args(
            ["status", "--config", str(legacy_config), "--casebook", str(casebook)])) == 0,
            "旧配置无 choice 字段仍视为已记录")
        unconfigured = backup_casebook(str(casebook), str(root / "absent2" / "cloud.json"))
        check(unconfigured["status"] == "not_configured",
            "未配置 backup 仍本地放行不报错")

        slow_remote = root / "slow.git"
        init_bare(slow_remote)
        slow_repo = "--upload-pack=sleep 20; " + slow_remote.as_posix()
        started = time.monotonic()
        try:
            run_git(["ls-remote", "--heads", slow_repo, "refs/heads/main"], timeout=2)
            raise AssertionError("慢仓库未超时")
        except CloudError as error:
            elapsed = time.monotonic() - started
            check("超时" in str(error) and elapsed < 6,
                  "git 超时按墙钟返回（子进程树被终止，不等孙进程）")

        import builtins
        original_input = builtins.input

        def eof_input(prompt=""):
            raise EOFError("EOF when reading a line")

        try:
            builtins.input = eof_input
            try:
                prompt_text("链接：", "请显式传 --repo <仓库链接>")
                raise AssertionError("EOF 未转为业务错误")
            except CloudError as error:
                check("--repo" in str(error) and "EOF" not in str(error),
                      "非交互 EOF 转为带操作指引的业务错误")
        finally:
            builtins.input = original_input

        probe_code = ("import sys; sys.path.insert(0, r'" + HERE + "'); "
                      "import cloud_casebook as c; print(c.GIT_TIMEOUT)")
        probe_env = os.environ.copy()
        probe_env["AI_EXP_LIB_GIT_TIMEOUT"] = "3"
        override = subprocess.run([sys.executable, "-c", probe_code],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8", errors="replace",
                                  env=probe_env, timeout=30,
                                  creationflags=CREATE_NO_WINDOW)
        check(override.returncode == 0 and override.stdout.strip() == "3",
              "git 超时可经 AI_EXP_LIB_GIT_TIMEOUT 调整")
        probe_env["AI_EXP_LIB_GIT_TIMEOUT"] = "abc"
        invalid = subprocess.run([sys.executable, "-c", probe_code],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace",
                                 env=probe_env, timeout=30,
                                 creationflags=CREATE_NO_WINDOW)
        check(invalid.returncode != 0 and "正整数" in invalid.stdout,
              "非法超时值显式报错而非静默兜底")

    print(f"RESULT: {passed}/{total} PASS")
    return 0 if passed == total else 1


def build_parser():
    parser = argparse.ArgumentParser(description="ai-experience-library 案例库云端快照备份")
    parser.add_argument("--selftest", action="store_true", help="使用临时裸仓库运行正反向自测")

    def add_base(subparser):
        subparser.add_argument("--casebook", default=DEFAULT_CASEBOOK)
        subparser.add_argument("--config", default=DEFAULT_CONFIG)

    subparsers = parser.add_subparsers(dest="command")
    setup_parser = subparsers.add_parser("setup", help="配置 GitHub/Gitee 并首次备份")
    add_base(setup_parser)
    setup_parser.add_argument("--repo")
    setup_parser.add_argument("--provider", choices=("auto", "github", "gitee"), default="auto")
    setup_parser.add_argument("--branch", default=DEFAULT_BRANCH)
    setup_parser.add_argument("--subdir", default="")
    setup_parser.add_argument("--confirm-private", action="store_true")
    setup_parser.add_argument("--allow-public", action="store_true")

    status = subparsers.add_parser("status", help="查看本地同步状态，不访问网络；未记录选择退出 3")
    add_base(status)

    choose = subparsers.add_parser("choose", help="记录使用者的选择：local=明确不启用云端备份")
    add_base(choose)
    choose.add_argument("choice", choices=("local",), help="启用 GitHub/Gitee 请走 setup 并提供仓库链接")

    backup = subparsers.add_parser("backup", help="立即备份并核对远端")
    add_base(backup)

    restore = subparsers.add_parser("restore", help="从云端恢复，已有目录需 --yes")
    add_base(restore)
    restore.add_argument("--yes", action="store_true", help="确认替换，原目录先整体移走")
    restore.add_argument("--dry-run", action="store_true", help="只验证并打印恢复计划")

    disable = subparsers.add_parser("disable", help="关闭备份，不删除数据")
    add_base(disable)
    return parser


def main():
    args = build_parser().parse_args()
    if args.selftest:
        try:
            return selftest()
        except Exception as error:
            print(f"FAIL CLOUD SELFTEST：{type(error).__name__}: {compact_error(str(error))}")
            return 1
    if not args.command:
        build_parser().print_help()
        return 1
    try:
        if args.command == "setup":
            setup_config(args)
        elif args.command == "status":
            return show_status(args)
        elif args.command == "choose":
            choose_local(args)
        elif args.command == "backup":
            backup_casebook(args.casebook, config_path(args))
        elif args.command == "restore":
            restore_casebook(args.casebook, config_path(args), args.yes, args.dry_run)
        elif args.command == "disable":
            disable_config(args)
        return 0
    except CloudError as error:
        print("FAIL CLOUD " + compact_error(str(error)))
        return 1
    except Exception as error:
        print(f"FAIL CLOUD 未预期错误：{type(error).__name__}: {compact_error(str(error))}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
