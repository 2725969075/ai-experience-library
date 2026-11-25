#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""migrate_casebook_ascii.py — 一次性把旧中文文件名迁移到 ASCII。

旧名 -> 新名：
  00_索引.md -> 00_index.md
  维护规则_结构条款.md -> Rules_Structure.md
  playbooks/00_手册索引.md -> playbooks/00_playbooks_index.md
  playbooks/<目录>/手册.md -> playbooks/<目录>/manual.md

同时重写案例库内文本文件中的旧文件名引用。新旧名并存即中止，不静默覆盖。
这是历史工具，不是 Phase 1 的 v2 数据迁移器。
"""
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

from check_skill import TEXT_EXT

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CASEBOOK = str(Path.home() / ".ai-casebook")
TOKEN_MAP = {
    "00_索引.md": "00_index.md",
    "维护规则_结构条款.md": "Rules_Structure.md",
    "00_手册索引.md": "00_playbooks_index.md",
    "手册.md": "manual.md",
    "00_索引": "00_index",
    "维护规则_结构条款": "Rules_Structure",
    "00_手册索引": "00_playbooks_index",
}
ROOT_RENAMES = [("00_索引.md", "00_index.md"),
                ("维护规则_结构条款.md", "Rules_Structure.md")]


def collect_plan(base):
    renames = []
    conflicts = []
    for old, new in ROOT_RENAMES:
        if (base / old).exists():
            if (base / new).exists():
                conflicts.append("{} 与 {} 同时存在".format(old, new))
            else:
                renames.append((base / old, base / new))
    playbooks = base / "playbooks"
    if playbooks.is_dir():
        old_idx = playbooks / "00_手册索引.md"
        if old_idx.exists():
            if (playbooks / "00_playbooks_index.md").exists():
                conflicts.append("playbooks/00_手册索引.md 与 00_playbooks_index.md 同时存在")
            else:
                renames.append((old_idx, playbooks / "00_playbooks_index.md"))
        for sub in sorted(playbooks.iterdir()):
            if not sub.is_dir():
                continue
            old_manual = sub / "手册.md"
            if old_manual.exists():
                if (sub / "manual.md").exists():
                    conflicts.append("{}/手册.md 与 manual.md 同时存在".format(sub.name))
                else:
                    renames.append((old_manual, sub / "manual.md"))
    rewrites = []
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXT:
            continue
        if any(part in {".git", "__pycache__"} for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        hits = sum(text.count(old) for old in TOKEN_MAP)
        if hits:
            rewrites.append((path, hits))
    return renames, rewrites, conflicts


def rewrite_text(text):
    for old, new in TOKEN_MAP.items():
        text = text.replace(old, new)
    return text


def migrate(base, dry_run):
    base = Path(base)
    if not base.is_dir():
        print("FAIL 案例库目录不存在: {}".format(base))
        return 1
    renames, rewrites, conflicts = collect_plan(base)
    if conflicts:
        for item in conflicts:
            print("FAIL 新旧名冲突（不静默覆盖）: {}".format(item))
        return 1
    if not renames and not rewrites:
        print("已是 ASCII 布局，无需迁移")
    for src, dst in renames:
        print("{}: {} -> {}".format("将重命名" if dry_run else "重命名",
                                   src.relative_to(base), dst.relative_to(base)))
    for path, hits in rewrites:
        print("{}引用: {}（{} 处）".format("将重写" if dry_run else "重写",
                                       path.relative_to(base), hits))
    if dry_run:
        print("DRY-RUN 结束，未改动任何文件")
        return 0
    for path, _ in rewrites:
        path.write_text(rewrite_text(path.read_text(encoding="utf-8")), encoding="utf-8")
    for src, dst in renames:
        src.rename(dst)
    result = subprocess.run(
        [sys.executable, os.path.join(HERE, "check_casebook.py"), "--casebook", str(base)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", timeout=120,
        creationflags=CREATE_NO_WINDOW)
    print(result.stdout.strip())
    if result.returncode != 0:
        print("FAIL 迁移后账目校验未通过（文件已改名，按失败清单人工修复）")
        return 1
    print("✓ 迁移完成，账目全绿")
    return 0


def make_legacy_book(base):
    base.mkdir(parents=True, exist_ok=True)
    (base / "cases" / "_drafts").mkdir(parents=True)
    (base / "playbooks" / "test" / "assets").mkdir(parents=True)
    (base / "cases" / "C-001_迁移自测形状.md").write_text(
        "# C-001 迁移自测形状\n\n"
        "> 家族：§T 自测\n\n"
        "**信号**：旧格式信号。\n\n"
        "**事故**（2026-01-01）：旧格式事故。\n\n"
        "**根因**：旧格式根因。\n\n"
        "**红线**：先验证再宣称。\n\n"
        "**操作知识**：playbooks/test/手册.md\n\n"
        "*变体*：无\n", encoding="utf-8")
    (base / "00_索引.md").write_text(
        "# CASEBOOK v2 · 00_index\n\n"
        "| 编号 | 形状名 | 信号（什么现象=踩了这个坑） | 红线（≤30字级） | 详情 |\n"
        "|---|---|---|---|---|\n"
        "| C-001 | 迁移自测形状 | 旧格式信号 | 先验证再宣称 | [C-001](cases/C-001_迁移自测形状.md) |\n\n"
        "**对账行**：索引条目数 = 1 = 详情文件数（不含 _drafts/）= 1。"
        "最后核对：2026-01-01（测试）\n"
        "**健康行**：当前：X=1 / Y=1 / Z=0\n"
        "**转正链**：无\n", encoding="utf-8")
    (base / "维护规则_结构条款.md").write_text("# 旧维护规则\n", encoding="utf-8")
    (base / "cases" / "_drafts" / "README.md").write_text(
        "# _drafts/\n\n当前草稿数：0\n", encoding="utf-8")
    (base / "playbooks" / "00_手册索引.md").write_text(
        "# 手册索引\n\n| 项目名 | 适用范围 | 内容概要 | 关联案例 | 手册 |\n"
        "|---|---|---|---|---|\n| test | 自测 | 迁移 | C-001 | [手册](test/手册.md) |\n",
        encoding="utf-8")
    (base / "playbooks" / "test" / "手册.md").write_text(
        "# test 操作手册\n\n> 关联案例：C-001\n", encoding="utf-8")
    (base / "playbooks" / "test" / "assets" / "tool.py").write_text(
        'index = casebook / "00_索引.md"\n', encoding="utf-8")


def selftest():
    import tempfile
    passed = 0
    total = 10

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    def run(args):
        result = subprocess.run([sys.executable] + args, capture_output=True,
                                text=True, encoding="utf-8", errors="replace",
                                creationflags=CREATE_NO_WINDOW)
        return result.returncode, (result.stdout or "")

    with tempfile.TemporaryDirectory(prefix="migrate-ascii-selftest-") as temp:
        base = Path(temp, "book")
        make_legacy_book(base)
        code, out = run([os.path.abspath(__file__), "--casebook", str(base), "--dry-run"])
        check(code == 0 and (base / "00_索引.md").exists() and not (base / "00_index.md").exists(),
              "dry-run 只打印计划不改文件")
        code, out = run([os.path.abspath(__file__), "--casebook", str(base)])
        check(code == 0, "迁移退出码 0")
        check((base / "00_index.md").exists() and (base / "Rules_Structure.md").exists()
              and not (base / "00_索引.md").exists(), "索引与结构条款改 ASCII 名")
        check("00_索引" not in (base / "00_index.md").read_text(encoding="utf-8"),
              "索引标题与散文提及同步改 ASCII")
        check((base / "playbooks" / "00_playbooks_index.md").exists()
              and (base / "playbooks" / "test" / "manual.md").exists()
              and not (base / "playbooks" / "test" / "手册.md").exists(),
              "手册索引与手册改 ASCII 名")
        case_text = (base / "cases" / "C-001_迁移自测形状.md").read_text(encoding="utf-8")
        check("playbooks/test/manual.md" in case_text, "案例操作知识指针同步重写")
        check('"00_index.md"' in (base / "playbooks" / "test" / "assets" / "tool.py")
              .read_text(encoding="utf-8"), "资产脚本里的索引路径同步重写")
        check("(test/manual.md)" in (base / "playbooks" / "00_playbooks_index.md")
              .read_text(encoding="utf-8"), "手册索引链接同步重写")
        code, out = run([os.path.join(HERE, "check_casebook.py"), "--casebook", str(base)])
        check(code == 0, "迁移后独立账目校验全绿")
        clash = Path(temp, "clash")
        clash.mkdir()
        (clash / "00_索引.md").write_text("旧", encoding="utf-8")
        (clash / "00_index.md").write_text("新", encoding="utf-8")
        code, out = run([os.path.abspath(__file__), "--casebook", str(clash)])
        check(code == 1 and "冲突" in out, "新旧名并存时中止不覆盖")
    print("RESULT: {}/{} PASS".format(passed, total))
    return 0 if passed == total else 1


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    base = DEFAULT_CASEBOOK
    dry_run = False
    index = 0
    while index < len(args):
        if args[index] == "--casebook" and index + 1 < len(args):
            index += 1
            base = args[index]
        elif args[index] == "--dry-run":
            dry_run = True
        elif args[index] in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            print("未知参数: {}".format(args[index]))
            return 1
        index += 1
    return migrate(base, dry_run)


if __name__ == "__main__":
    sys.exit(main())
