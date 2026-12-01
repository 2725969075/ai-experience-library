#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_skill.py — validate the skill package itself.

Usage: python scripts/check_skill.py [SKILL_DIR]
       python scripts/check_skill.py --selftest
       python scripts/check_skill.py --installed <安装目录>
Exit: 0 = pass; 1 = one or more checks failed.

Checks:
  1. SKILL.md exists; YAML frontmatter has name/description.
  2. name is hyphen-case and matches the folder name.
  3. description is one line and <= 1024 characters.
  4. SKILL.md body is under 500 lines.
  5. Required open-source and skill files exist; casebook data is external.
  6. No TODO/FIXME placeholders in SKILL.md or README.md.
  7. No obvious secrets (明文或 Base64/UTF-16 编码形态), machine-specific absolute paths,
     or unexpected control characters.
  8. Package must not contain the legacy in-package casebook or exemption script.
  9. 发布副本（非源仓库）不得携带 .git/.idea 目录：zip 漏剔会把仓库历史随包分发。
  10. 加载目录卫生：同级目录里不得有同名 Skill 副本（会被平台二次加载）。
  11. 自动触发元数据：description/when_to_use/正文含双入口与强制加载要素。
  12. --installed 只读比对源包与安装副本，不覆盖、不写入。
"""
import base64
import binascii
import hashlib
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

REQUIRED = [
    "SKILL.md",
    "README.md",
    "LICENSE",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    "references/protocol-v3.4.md",
    "references/startup-prompt.md",
    "references/examples.md",
    "assets/casebook_seed/00_index.md",
    "assets/casebook_seed/Rules_Structure.md",
    "assets/casebook_seed/cases/_drafts/README.md",
    "assets/external_case_ids.txt",
    "assets/incident_ledger_template.md",
    "scripts/init_casebook.py",
    "scripts/manage_casebook.py",
    "scripts/cloud_casebook.py",
    "scripts/check_casebook.py",
    "scripts/casebook_model.py",
    "scripts/search_memory.py",
    "scripts/experience_quality.py",
    "scripts/test_p5_quality.py",
    "scripts/migrate_casebook_ascii.py",
    "scripts/check_report_sediment.py",
    "scripts/check_forbidden_patterns.py",
    "scripts/check_skill.py",
    "scripts/check_all.py",
    "scripts/stop_gate.py",
    "scripts/wire_install.py",
    "scripts/trigger_hint.py",
]

# 自动触发元数据的最小断言集：缺任一条，说明触发语义被改回「收尾才用」。
TRIGGER_PHRASES = ("主动加载", "调试进入第三轮", "结论被推翻", "找到根因",
                   "Word/DOCX", "纯排版", "不得只提醒用户")
TRIGGER_SECTION_MARKERS = ("## 触发判定", "自动入口", "斜杠命令不是唯一入口", "触发后的首要动作")
DRIFT_SKIP_DIRS = {".git", ".idea", "__pycache__", ".pytest_cache"}
DRIFT_SKIP_SUFFIXES = (".pyc", ".pyo")

SECRET_PATTERNS = [
    ("aws-access-key", re.compile(r"AKIA[0-9A-Z]{16}")),
    # 令牌前缀按大小写不敏感处理：编码/改写大小写不是脱敏（F-12-04 变体）。
    ("github-token", re.compile(r"(?i)gh[posu]_[A-Za-z0-9]{30,}")),
    ("github-pat", re.compile(r"(?i)github_pat_[A-Za-z0-9_]{20,}")),
    ("openai-key", re.compile(r"(?i)sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    ("slack-token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("google-api-key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("quoted-secret", re.compile(
        r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*[\"'][^\"']{12,}[\"']")),
]

ABS_PATH_PATTERNS = [
    #  lookbehind 排除 http:// / file:// 等 URL  scheme 里的「字母:/」
    ("windows-abs-path", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")),
    # 家目录路径拆成拼接：完整字面量会命中扫描器自身源码（模式自匹配）。
    ("mac-home", re.compile("/Us" + "ers/")),
    ("linux-home", re.compile("/ho" + "me/")),
    ("unc-path", re.compile(r"\\\\[A-Za-z0-9_.-]+\\[^\s]+")),
]

URL_RE = re.compile(r"(?:https?|file|ssh|git)://\S+")


def strip_urls(text):
    # URL 里的家目录路径不是机器绝对路径；扫描前先移除 URL 防误报。
    return URL_RE.sub(" ", text)


def find_abs_paths(text):
    cleaned = strip_urls(text)
    return [label for label, pattern in ABS_PATH_PATTERNS if pattern.search(cleaned)]


def secret_labels(text):
    return {label for label, pattern in SECRET_PATTERNS if pattern.search(text)}


# 编码不是脱敏：明文模式匹配看不到 Base64/UTF-16 形态，先解码再复扫（F-12-04/F-71）。
# 覆盖常见编码；加密、压缩、十六进制等形态不保证识别，文档里必须如实声明边界。
BASE64_CANDIDATE = re.compile(r"[A-Za-z0-9+/_-]{24,}={0,2}")
# 分段行允许短尾行（换行位置不固定），但至少一行够长、总长够长才算编码块。
BASE64_SEGMENT = re.compile(r"(?m)^[ \t]*([A-Za-z0-9+/_-]{4,}={0,2})[ \t]*$")
MIN_JOINED_CHARS = 24
MIN_SEGMENT_LINE = 20
# 预算按「候选数 + 解码字节」限制，而不是按文件大小整份跳过：
# 按大小跳过会让大文件里的编码密钥静默漏检。
MAX_BASE64_CANDIDATES = 400
MAX_CANDIDATE_CHARS = 65536
MAX_DECODE_DEPTH = 2
MAX_DECODED_CHARS = 4 * 1024 * 1024
# 空格/换行拆开的令牌：前缀与实际内容之间允许空白，再拼回去复扫。
SPLIT_TOKEN = re.compile(
    r"(?i)(gh[posu]_|github_pat_|sk-(?:ant-|proj-)?)\s+([A-Za-z0-9_-]{10,})")


def text_views(raw):
    """同一文件的文本视图：UTF-8（含 BOM 去 BOM）+ UTF-16 变体（有 BOM 或 NUL 间隔时）。"""
    views = [raw.decode("utf-8", errors="replace")]
    if raw.startswith(b"\xef\xbb\xbf"):
        views.append(raw.decode("utf-8-sig", errors="replace"))
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:4096]:
        for encoding in ("utf-16", "utf-16-le", "utf-16-be"):
            try:
                decoded = raw.decode(encoding)
            except UnicodeDecodeError:
                continue
            if decoded not in views:
                views.append(decoded)
    return views


def _decode_blob(chunk):
    chunk = chunk[:MAX_CANDIDATE_CHARS].rstrip("=")
    if len(chunk) % 4 == 1:
        chunk = chunk[:-1]
    padded = chunk + "=" * (-len(chunk) % 4)
    altchars = b"-_" if ("-" in chunk or "_" in chunk) else None
    try:
        return base64.b64decode(padded.encode("ascii"), altchars=altchars, validate=False)
    except (binascii.Error, ValueError):
        return None


def _base64_blobs(text, budget):
    """解出 Base64 blob；偏移 0–3 各试一次，避免前缀字符导致分组错位。
    budget 同时限制候选数与累计解码字节，防止大文件消耗失控。"""
    blobs = []
    for match in BASE64_CANDIDATE.finditer(text):
        if budget["candidates"] <= 0 or budget["decoded"] <= 0:
            break
        chunk = match.group(0)
        for offset in range(4):
            if budget["candidates"] <= 0 or budget["decoded"] <= 0:
                break
            part = chunk[offset:]
            if len(part) < 24:
                break
            budget["candidates"] -= 1
            blob = _decode_blob(part)
            if not blob or len(blob) > budget["decoded"]:
                continue
            budget["decoded"] -= len(blob)
            blobs.append(blob)
    return blobs


def _joined_base64_lines(text):
    """把连续多行纯 Base64 拼回单串（换行/分段编码）；单行里用空格分隔的也拼。"""
    joined = []
    current = []

    def flush():
        if (len(current) >= 2 and max(len(part) for part in current) >= MIN_SEGMENT_LINE
                and sum(len(part) for part in current) >= MIN_JOINED_CHARS):
            joined.append("".join(current))
        current.clear()

    for line in text.splitlines():
        match = BASE64_SEGMENT.match(line)
        if match:
            current.append(match.group(1))
            continue
        flush()
        stripped = line.strip()
        if " " in stripped or "\t" in stripped:
            compact = re.sub(r"[ \t]+", "", stripped)
            if len(compact) >= MIN_JOINED_CHARS and BASE64_SEGMENT.match(compact):
                joined.append(compact)
    flush()
    return joined


def decoded_payloads(text):
    """按层解码 Base64（最多 MAX_DECODE_DEPTH 层）；只用于复扫，不写盘。
    解不出的候选按「不是有效编码」跳过；扫描框架自身异常不在此吞掉。"""
    budget = {"candidates": MAX_BASE64_CANDIDATES, "decoded": MAX_DECODED_CHARS}
    results = []
    frontier = [text] + _joined_base64_lines(text)
    for _ in range(MAX_DECODE_DEPTH):
        next_frontier = []
        for view in frontier:
            for blob in _base64_blobs(view, budget):
                decoded = blob.decode("utf-8", errors="replace")
                results.append(decoded)
                next_frontier.append(decoded)
                for encoding in ("utf-16-le", "utf-16-be"):
                    try:
                        results.append(blob.decode(encoding))
                    except UnicodeDecodeError:
                        continue
        frontier = next_frontier
    return results


def split_token_labels(text):
    """空格/换行把令牌拆成两段时，拼回去再匹配。"""
    labels = set()
    for match in SPLIT_TOKEN.finditer(text):
        labels |= secret_labels(match.group(1) + match.group(2))
    return labels


def _extra_hits(text, extra_patterns):
    """附加模式命中；条目可带第三个元素做「必含字符」预过滤，
    避免无该字符的超长文本进入回溯代价高的正则（邮件模式实测会卡死）。"""
    for entry in extra_patterns:
        label, pattern = entry[0], entry[1]
        if len(entry) > 2 and entry[2] not in text:
            continue
        if pattern.search(text):
            yield label


def scan_text_leaks(text, extra_patterns=()):
    """返回 (密钥标签集合, 机器路径标签集合)，含编码解码复扫。
    UTF-16 原文先由调用方用 text_views 转成文本视图再逐视图调用；
    解码失败按「非有效编码」跳过，扫描框架异常向上抛（不静默放行）。"""
    labels = set(secret_labels(text)) | split_token_labels(text)
    labels.update(_extra_hits(text, extra_patterns))
    paths = set(find_abs_paths(text))
    for payload in decoded_payloads(text):
        labels.update(secret_labels(payload))
        labels.update(_extra_hits(payload, extra_patterns))
        paths.update(find_abs_paths(payload))
    return labels, paths

RELEASE_FORBIDDEN_DIRS = {".git", ".idea", "__pycache__", ".pytest_cache", ".mypy_cache"}
RELEASE_FORBIDDEN_SUFFIXES = (".pyc", ".pyo", ".tmp", ".bak", ".log", ".orig", ".rej")
RELEASE_FORBIDDEN_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}

TEXT_EXT = (
    ".md", ".py", ".txt", ".yml", ".yaml", ".json",
    ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx",
    ".c", ".h", ".cpp", ".lua", ".sh", ".bash",
    ".ps1", ".bat", ".cmd", ".toml", ".ini", ".cfg",
    ".csv", ".xml", ".html", ".css", ".rs", ".go", ".java", ".sql",
)

fails = []


def fail(msg):
    fails.append(msg)
    print("FAIL " + msg)
    return False


def ok(msg):
    print("PASS " + msg)
    return True


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def parse_frontmatter(text):
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    if not m:
        return None
    data = {}
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            return None
        key, val = line.split(":", 1)
        data[key.strip()] = val.strip()
    return data


def walk_text_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__", ".venv", "node_modules"}]
        for name in filenames:
            if name.lower().endswith(TEXT_EXT):
                yield os.path.join(dirpath, name)


def selftest():
    import base64
    import shutil
    import subprocess
    import tempfile
    create_no_window = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    passed = 0
    total = 9
    with tempfile.TemporaryDirectory(prefix="check-skill-selftest-") as temp:
        copy = os.path.join(temp, os.path.basename(ROOT))
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        probe = os.path.join(copy, "scripts", "zz_abs_probe.py")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write('PATH = "D:' + '/tools/case.md"\n')
        bad = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if bad.returncode == 1 and "zz_abs_probe" in bad.stdout and "机器绝对路径" in bad.stdout:
            passed += 1
            print("PASS 代码文件里的盘符路径被扫描命中")
        else:
            raise AssertionError("代码文件绝对路径漏检: " + bad.stdout[-300:])
        os.unlink(probe)
        encoded = os.path.join(copy, "scripts", "zz_b64_probe.md")
        with open(encoded, "w", encoding="utf-8") as handle:
            handle.write("token" + ": " + base64.b64encode(("ghp_" + "F" * 30).encode()).decode() + "\n")
        bad64 = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if bad64.returncode == 1 and "zz_b64_probe" in bad64.stdout and "疑似密钥" in bad64.stdout:
            passed += 1
            print("PASS 代码文件里的 Base64 编码密钥被解码复扫命中")
        else:
            raise AssertionError("Base64 编码密钥漏检: " + bad64.stdout[-300:])
        os.unlink(encoded)
        zwsp = os.path.join(copy, "scripts", "zz_zwsp_probe.py")
        with open(zwsp, "w", encoding="utf-8") as handle:
            handle.write('CONFIG_DIR = os.path.join(os.path.expanduser("~"), "\u200b.ai-exp-lib")\n')
        badzw = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if badzw.returncode == 1 and "zz_zwsp_probe" in badzw.stdout and "异常控制字符" in badzw.stdout:
            passed += 1
            print("PASS 代码文件里的零宽字符被扫描命中")
        else:
            raise AssertionError("零宽字符漏检: " + badzw.stdout[-300:])
        os.unlink(zwsp)
        packaged_git = os.path.join(copy, ".git")
        os.makedirs(packaged_git)
        badgit = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if badgit.returncode == 1 and "发布副本不应包含 .git" in badgit.stdout:
            passed += 1
            print("PASS 发布副本携带 .git 被拒绝")
        else:
            raise AssertionError("发布副本 .git 未拒绝: " + badgit.stdout[-300:])
        shutil.rmtree(packaged_git)
        twin = os.path.join(temp, "ai-experience-library-backup")
        os.makedirs(twin)
        with open(os.path.join(twin, "SKILL.md"), "w", encoding="utf-8") as handle:
            handle.write("---\nname: ai-experience-library\ndescription: backup copy\n---\n")
        twin_run = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if twin_run.returncode == 1 and "同名 Skill 副本" in twin_run.stdout:
            passed += 1
            print("PASS 加载目录同名 Skill 副本被机械检查拦下")
        else:
            raise AssertionError("同名 Skill 副本未拦下: " + twin_run.stdout[-300:])
        shutil.rmtree(twin)
        good = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if good.returncode == 0:
            passed += 1
            print("PASS 移除探针后副本全绿")
        else:
            raise AssertionError("干净副本应全绿: " + good.stdout[-300:])

        backup = os.path.join(copy, "assets", "backup")
        os.makedirs(backup)
        with open(os.path.join(backup, "SKILL.md"), "w", encoding="utf-8") as handle:
            handle.write("---\nname: ai-experience-library\ndescription: backup copy\n---\n")
        nested_run = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if nested_run.returncode == 1 and "嵌套 SKILL.md" in nested_run.stdout:
            passed += 1
            print("PASS 包内嵌套 SKILL.md 被拒绝")
        else:
            raise AssertionError("嵌套 SKILL.md 未拒绝: " + nested_run.stdout[-300:])
        shutil.rmtree(backup)

        cache = os.path.join(copy, "__pycache__")
        os.makedirs(cache)
        with open(os.path.join(cache, "x.pyc"), "wb") as handle:
            handle.write(b"\x00")
        junk = os.path.join(copy, "scripts", "debug.log")
        with open(junk, "w", encoding="utf-8") as handle:
            handle.write("noise\n")
        release_bad = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--release", copy],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if (release_bad.returncode == 1 and "缓存/临时文件" in release_bad.stdout
                and "__pycache__" in release_bad.stdout and "debug.log" in release_bad.stdout):
            passed += 1
            print("PASS 发布模式拒绝 __pycache__ 与日志")
        else:
            raise AssertionError("发布模式未拒绝缓存: " + release_bad.stdout[-400:])
        shutil.rmtree(cache)
        os.unlink(junk)
        release_good = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--release", copy],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=create_no_window)
        if release_good.returncode == 0 and "发布包无缓存/临时文件" in release_good.stdout:
            passed += 1
            print("PASS 发布模式干净副本全绿并输出文件数")
        else:
            raise AssertionError("发布模式干净副本应全绿: " + release_good.stdout[-300:])
    print(f"RESULT: {passed}/{total} PASS")
    return 0 if passed == total else 1


def release_scan(root):
    """发布包卫生：缓存/仓库元数据/临时文件不得混入 zip；打印文件数便于核对。"""
    files = 0
    dirs = 0
    bad = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        for name in list(dirnames):
            if name in RELEASE_FORBIDDEN_DIRS:
                bad.append(os.path.join(rel_dir, name) if rel_dir != "." else name)
                dirnames.remove(name)
        dirs += len(dirnames)
        for name in filenames:
            files += 1
            if (name in RELEASE_FORBIDDEN_NAMES
                    or name.lower().endswith(RELEASE_FORBIDDEN_SUFFIXES)
                    or ".bak." in name.lower()):
                bad.append(os.path.join(rel_dir, name) if rel_dir != "." else name)
    for item in bad:
        fail(f"发布包不应包含缓存/临时文件: {item}")
    if not bad:
        ok(f"发布包无缓存/临时文件（{files} 个文件 / {dirs} 个目录）")
    return files


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def drift_files(root):
    found = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in DRIFT_SKIP_DIRS)
        for filename in sorted(filenames):
            if filename.endswith(DRIFT_SKIP_SUFFIXES) or filename == ".gitkeep":
                continue
            path = os.path.join(dirpath, filename)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            found[rel] = path
    return found


def compare_installed(source_root, installed_root):
    """只读比对源包与安装副本；差异只报告，不覆盖。"""
    if not os.path.isdir(installed_root):
        fail(f"[installed] 安装目录不存在: {installed_root}")
        return
    source = drift_files(source_root)
    target = drift_files(installed_root)
    missing = sorted(set(source) - set(target))
    extra = sorted(set(target) - set(source))
    changed = sorted(rel for rel in set(source) & set(target)
                     if _sha256(source[rel]) != _sha256(target[rel]))
    if missing:
        fail(f"[installed] 安装副本缺少 {len(missing)} 个文件: {', '.join(missing[:12])}")
    if extra:
        fail(f"[installed] 安装副本多出 {len(extra)} 个文件: {', '.join(extra[:12])}")
    if changed:
        fail(f"[installed] 内容不同 {len(changed)} 个文件: {', '.join(changed[:12])}")
    if not (missing or extra or changed):
        ok(f"[installed] 源包与安装副本一致（{len(source)} 个文件）")
    else:
        print("[installed] 只读比对完成；未覆盖安装副本，同步需使用者明确授权。")


def main():
    argv = list(sys.argv[1:])
    installed = None
    if "--installed" in argv:
        idx = argv.index("--installed")
        if idx + 1 >= len(argv):
            fail("--installed 缺少安装目录参数")
            return 1
        installed = argv[idx + 1]
        del argv[idx:idx + 2]
    release = "--release" in argv
    args = [arg for arg in argv if arg != "--release"]
    if args and args[0] == "--selftest":
        return selftest()
    root = os.path.abspath(args[0]) if args else ROOT
    skill_md = os.path.join(root, "SKILL.md")

    print(f"ROOT {root}")

    if not os.path.isfile(skill_md):
        fail("SKILL.md 不存在")
        return 1
    text = read(skill_md)
    fm = parse_frontmatter(text)
    if fm is None:
        fail("SKILL.md 缺少合法 YAML frontmatter（--- ... ---）")
        return 1

    name = fm.get("name", "")
    desc = fm.get("description", "")
    if not name:
        fail("frontmatter 缺少 name")
    elif not re.match(r"^[a-z0-9-]+$", name):
        fail(f"name 不是 hyphen-case: {name}")
    elif name != os.path.basename(root):
        fail(f"name 与目录名不一致: {name} != {os.path.basename(root)}")
    else:
        ok(f"name={name}")

    # 加载目录卫生：skills/ 下若留着同名备份，平台会把它注册成第二个 Skill（D-016）。
    if name:
        twins = []
        parent = os.path.dirname(os.path.abspath(root))
        if os.path.isdir(parent):
            for entry in sorted(os.listdir(parent)):
                sibling_root = os.path.join(parent, entry)
                if os.path.abspath(sibling_root) == os.path.abspath(root):
                    continue
                sibling_md = os.path.join(sibling_root, "SKILL.md")
                if not os.path.isfile(sibling_md):
                    continue
                try:
                    sibling = parse_frontmatter(read(sibling_md))
                except (OSError, UnicodeDecodeError):
                    continue
                if sibling and sibling.get("name") == name:
                    twins.append(entry)
        if twins:
            fail(f"加载目录存在同名 Skill 副本（会被二次加载）: {twins}；"
                 f"把备份移到 skills/ 加载目录之外")
        else:
            ok("加载目录无同名 Skill 副本")

    # 包内嵌套 SKILL.md（典型是备份目录）同样会被加载器当成第二个 Skill（F-102）。
    nested = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in RELEASE_FORBIDDEN_DIRS]
        if os.path.abspath(dirpath) == os.path.abspath(root):
            continue
        if "SKILL.md" in filenames:
            nested.append(os.path.relpath(os.path.join(dirpath, "SKILL.md"), root))
    if nested:
        fail(f"包内含嵌套 SKILL.md（备份目录会被二次加载）: {nested}")
    else:
        ok("包内无嵌套 SKILL.md")

    if release:
        release_scan(root)

    if not desc:
        fail("frontmatter 缺少 description")
    elif len(desc) > 1024:
        fail(f"description 超过 1024 字符: {len(desc)}")
    else:
        ok(f"description {len(desc)} 字符")

    missing_triggers = [p for p in TRIGGER_PHRASES if p not in desc]
    if missing_triggers:
        fail("description 缺少自动触发短语: " + "、".join(missing_triggers))
    else:
        ok(f"description 含 {len(TRIGGER_PHRASES)} 个自动触发短语")

    when = fm.get("when_to_use", "")
    if when:
        if "主动加载" not in when:
            fail("when_to_use 缺少「主动加载」：触发语义会被读成收尾沉淀")
        else:
            ok("when_to_use 含主动加载")

    missing_markers = [m for m in TRIGGER_SECTION_MARKERS if m not in text]
    if missing_markers:
        fail("SKILL.md 缺少触发判定要素: " + "、".join(missing_markers))
    else:
        ok(f"SKILL.md 含 {len(TRIGGER_SECTION_MARKERS)} 个触发判定要素")

    body = re.sub(r"^---\s*\n.*?\n---\s*\n", "", text, count=1, flags=re.S)
    body_lines = len(body.splitlines())
    if body_lines >= 500:
        fail(f"SKILL.md 正文 {body_lines} 行，超过 500 行上限")
    else:
        ok(f"SKILL.md 正文 {body_lines} 行")

    for rel in REQUIRED:
        if os.path.exists(os.path.join(root, rel)):
            ok("存在 " + rel)
        else:
            fail("缺少 " + rel)

    legacy_casebook = os.path.join(root, "references", "casebook")
    if os.path.exists(legacy_casebook):
        fail("v1.1 案例库应外置：包内不应存在案例库目录（references 下的 casebook）")
    else:
        ok("包内无案例库目录（已外置）")

    legacy_exemption = os.path.join(root, "scripts", "verify_exemption.py")
    if os.path.exists(legacy_exemption):
        fail("轻量任务豁免已移除：包内不应存在 scripts/verify_exemption.py")
    else:
        ok("包内无旧豁免脚本")

    # 源仓库允许有 .git（版本控制元数据）；发布副本必须剔除，否则 zip 会随包分发仓库历史。
    if os.path.abspath(root) != os.path.abspath(ROOT):
        for name in (".git", ".idea"):
            if os.path.exists(os.path.join(root, name)):
                fail(f"发布副本不应包含 {name}/：打包时剔除，避免分发仓库历史与远端配置")
            else:
                ok(f"发布副本无 {name}/")

    for rel in ("SKILL.md", "README.md"):
        p = os.path.join(root, rel)
        if os.path.exists(p) and re.search(r"\bTODO\b|\bFIXME\b", read(p)):
            fail(f"{rel} 仍有 TODO/FIXME 占位符")

    for path in walk_text_files(root):
        rel = os.path.relpath(path, root)
        try:
            content = read(path)
        except UnicodeDecodeError:
            fail(f"文本文件不是 UTF-8 编码: {rel}")
            continue
        labels, paths = scan_text_leaks(content)
        for label in sorted(labels):
            fail(f"疑似密钥 [{label}] {rel}")
        control = re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u200b\u200c\u200d\u2060]", content)
        if control:
            line = content.count("\n", 0, control.start()) + 1
            fail(f"文本含异常控制字符 U+{ord(control.group()):04X}: {rel}:{line}")
        for label in sorted(paths):
            fail(f"文本含机器绝对路径 [{label}] {rel}")

    if installed:
        compare_installed(root, os.path.abspath(installed))

    if fails:
        print(f"\n{len(fails)} 项失败")
        return 1
    print("\n✓ SKILL 结构检查全绿")
    return 0


if __name__ == "__main__":
    sys.exit(main())
