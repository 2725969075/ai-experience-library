#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_skill.py — validate the skill package itself.

Usage: python scripts/check_skill.py [SKILL_DIR]
       python scripts/check_skill.py --selftest
Exit: 0 = pass; 1 = one or more checks failed.

Checks:
  1. SKILL.md exists; YAML frontmatter has name/description.
  2. name is hyphen-case and matches the folder name.
  3. description is one line and <= 1024 characters.
  4. SKILL.md body is under 500 lines.
  5. Required open-source and skill files exist; casebook data is external.
  6. No TODO/FIXME placeholders in SKILL.md or README.md.
  7. No obvious secrets, machine-specific absolute paths, or unexpected control characters.
  8. Package must not contain the legacy in-package casebook or exemption script.
"""
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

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
    "scripts/migrate_casebook_ascii.py",
    "scripts/check_report_sediment.py",
    "scripts/check_forbidden_patterns.py",
    "scripts/check_skill.py",
    "scripts/check_all.py",
    "scripts/stop_gate.py",
    "scripts/wire_install.py",
]

SECRET_PATTERNS = [
    ("aws-access-key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github-token", re.compile(r"gh[posu]_[A-Za-z0-9]{30,}")),
    ("github-pat", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("openai-key", re.compile(r"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}")),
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
    import shutil
    import subprocess
    import tempfile
    passed = 0
    total = 2
    with tempfile.TemporaryDirectory(prefix="check-skill-selftest-") as temp:
        copy = os.path.join(temp, os.path.basename(ROOT))
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        probe = os.path.join(copy, "scripts", "zz_abs_probe.py")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write('PATH = "D:' + '/tools/case.md"\n')
        bad = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", timeout=120)
        if bad.returncode == 1 and "zz_abs_probe" in bad.stdout and "机器绝对路径" in bad.stdout:
            passed += 1
            print("PASS 代码文件里的盘符路径被扫描命中")
        else:
            raise AssertionError("代码文件绝对路径漏检: " + bad.stdout[-300:])
        os.unlink(probe)
        good = subprocess.run([sys.executable, os.path.abspath(__file__), copy],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", timeout=120)
        if good.returncode == 0:
            passed += 1
            print("PASS 移除探针后副本全绿")
        else:
            raise AssertionError("干净副本应全绿: " + good.stdout[-300:])
    print(f"RESULT: {passed}/{total} PASS")
    return 0 if passed == total else 1


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        return selftest()
    root = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else ROOT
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

    if not desc:
        fail("frontmatter 缺少 description")
    elif len(desc) > 1024:
        fail(f"description 超过 1024 字符: {len(desc)}")
    else:
        ok(f"description {len(desc)} 字符")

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
        for label, pat in SECRET_PATTERNS:
            if pat.search(content):
                fail(f"疑似密钥 [{label}] {rel}")
        control = re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", content)
        if control:
            line = content.count("\n", 0, control.start()) + 1
            fail(f"文本含异常控制字符 U+{ord(control.group()):04X}: {rel}:{line}")
        for label in find_abs_paths(content):
            fail(f"文本含机器绝对路径 [{label}] {rel}")

    if fails:
        print(f"\n{len(fails)} 项失败")
        return 1
    print("\n✓ SKILL 结构检查全绿")
    return 0


if __name__ == "__main__":
    sys.exit(main())
