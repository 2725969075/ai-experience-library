#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""migrate_casebook_ascii.py — 案例库中文文件名一次性迁移到 ASCII。

用法：python scripts/migrate_casebook_ascii.py [--casebook <path>] [--dry-run]
      python scripts/migrate_casebook_ascii.py --selftest
缺省案例库：~/.ai-casebook

重命名（旧 → 新）：
  00_索引.md               → 00_index.md
  维护规则_结构条款.md      → Rules_Structure.md
  playbooks/00_手册索引.md  → playbooks/00_playbooks_index.md
  playbooks/<目录>/手册.md  → playbooks/<目录>/manual.md
同时重写案例库内所有文本文件（.md 与 .py/.js 等资产）里的文件名引用（索引链接、手册指针、脚本路径）。

安全口径：旧名与新名同时存在即中止，不静默覆盖；--dry-run 只打印计划。
迁移后跑 check_casebook.py 核对账目；不绿则非 0 退出并保留失败清单。
退出码：0 = 迁移完成且账目绿（或无需迁移）；1 = 冲突、失败或账目红。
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
                conflicts.append(f"{old} 与 {new} 同时存在")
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
                    conflicts.append(f"{sub.name}/手册.md 与 manual.md 同时存在")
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
        print(f"FAIL 案例库目录不存在: {base}")
        return 1
    renames, rewrites, conflicts = collect_plan(base)
    if conflicts:
        for item in conflicts:
            print(f"FAIL 新旧名冲突（不静默覆盖）: {item}")
        return 1
    if not renames and not rewrites:
        print("已是 ASCII 布局，无需迁移")
    for src, dst in renames:
        print(f"{'将重命名' if dry_run else '重命名'}: {src.relative_to(base)} -> {dst.relative_to(base)}")
    for path, hits in rewrites:
        print(f"{'将重写' if dry_run else '重写'}引用: {path.relative_to(base)}（{hits} 处）")
    if dry_run:
        print("DRY-RUN 结束，未改动任何文件")
        return 0
    for path, _ in rewrites:
        path.write_text(rewrite_text(path.read_text(encoding="utf-8")), encoding="utf-8")
    for src, dst in renames:
        src.rename(dst)
    check = subprocess.run(
        [sys.executable, os.path.join(HERE, "check_casebook.py"), "--casebook", str(base)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(check.stdout.strip())
    if check.returncode != 0:
        print("FAIL 迁移后账目校验未通过（文件已改名，按失败清单人工修复）")
        return 1
    print("✓ 迁移完成，账目全绿")
    return 0


def selftest():
    import tempfile
    passed = 0
    total = 11

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print(f"PASS {label}")

    def run(args):
        r = subprocess.run([sys.executable] + args, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "")

    sys.path.insert(0, HERE)
    import manage_casebook as mc
    manage = os.path.join(HERE, "manage_casebook.py")
    init = os.path.join(HERE, "init_casebook.py")
    with tempfile.TemporaryDirectory(prefix="migrate-ascii-selftest-") as temp:
        base = Path(temp, "book")
        code, out = run([init, "--target", str(base)])
        assert code == 0, out
        src = Path(temp, "s.md")
        src.write_text(mc.source_text("迁移自测形状"), encoding="utf-8")
        code, out = run([manage, "create", "--casebook", str(base), "--source", str(src),
                         "--family", "迁移族", "--dedup-checked", "--no-cloud"])
        assert code == 0, out
        draft = sorted((base / "cases" / "_drafts").glob("D-*.md"))[0]
        draft.write_text(draft.read_text(encoding="utf-8")
                         + "\n**操作知识**：playbooks/test/manual.md\n", encoding="utf-8")
        pb = base / "playbooks" / "test"
        pb.mkdir(parents=True)
        (base / "playbooks" / "00_playbooks_index.md").write_text(
            "# 手册索引\n\n| 项目名 | 适用范围 | 内容概要 | 关联案例 | 手册 |\n"
            "|---|---|---|---|---|\n| test | 自测 | 迁移 | D-001 | [手册](test/manual.md) |\n",
            encoding="utf-8")
        (pb / "manual.md").write_text("# test 操作手册\n\n> 关联案例：D-001\n", encoding="utf-8")
        assets = pb / "assets"
        assets.mkdir()
        (assets / "tool.py").write_text('index = casebook / "00_index.md"\n', encoding="utf-8")

        reverse = {new: old for old, new in TOKEN_MAP.items()}
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in TEXT_EXT:
                continue
            text = path.read_text(encoding="utf-8")
            for new, old in reverse.items():
                text = text.replace(new, old)
            path.write_text(text, encoding="utf-8")
        (base / "00_index.md").rename(base / "00_索引.md")
        (base / "Rules_Structure.md").rename(base / "维护规则_结构条款.md")
        (base / "playbooks" / "00_playbooks_index.md").rename(base / "playbooks" / "00_手册索引.md")
        (pb / "manual.md").rename(pb / "手册.md")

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
              and (pb / "manual.md").exists() and not (pb / "手册.md").exists(),
              "手册索引与手册改 ASCII 名")
        check("playbooks/test/manual.md" in draft.read_text(encoding="utf-8"),
              "草稿操作知识指针同步重写")
        check('"00_index.md"' in (assets / "tool.py").read_text(encoding="utf-8"),
              "资产脚本里的索引路径同步重写")
        check("(test/manual.md)" in (base / "playbooks" / "00_playbooks_index.md").read_text(encoding="utf-8"),
              "手册索引链接同步重写")
        code, out = run([os.path.join(HERE, "check_casebook.py"), "--casebook", str(base)])
        check(code == 0, "迁移后独立账目校验全绿")

        # 历史库里的重复正式编号必须被迁移收尾的账目校验拦住，不能静默带过。
        for suffix in ("a", "b"):
            dup = base / "cases" / f"C-900_{suffix}.md"
            dup.write_text((base / "cases" / "_drafts" / "D-001_迁移自测形状.md")
                           .read_text(encoding="utf-8"), encoding="utf-8")
        code, out = run([os.path.abspath(__file__), "--casebook", str(base)])
        check(code == 1 and "编号重复" in out, "迁移收尾账目拦截重复正式编号")

        clash = Path(temp, "clash")
        clash.mkdir()
        (clash / "00_索引.md").write_text("旧", encoding="utf-8")
        (clash / "00_index.md").write_text("新", encoding="utf-8")
        code, out = run([os.path.abspath(__file__), "--casebook", str(clash)])
        check(code == 1 and "冲突" in out, "新旧名并存时中止不覆盖")
    print(f"RESULT: {passed}/{total} PASS")
    return 0


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    base = DEFAULT_CASEBOOK
    dry_run = False
    i = 0
    while i < len(args):
        if args[i] == "--casebook" and i + 1 < len(args):
            i += 1
            base = args[i]
        elif args[i] == "--dry-run":
            dry_run = True
        elif args[i] in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            print(f"未知参数: {args[i]}")
            return 1
        i += 1
    return migrate(base, dry_run)


if __name__ == "__main__":
    sys.exit(main())