#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""init_casebook.py — 初始化用户级案例库骨架。

用法：
  python scripts/init_casebook.py [--target <path>] [--force]

在 Skill 根目录（包含 scripts/ 的目录）执行；从其他目录调用时用脚本绝对路径，
否则 shell 找不到 scripts/init_casebook.py（F-402）。

默认目标：~/.ai-casebook
种子来源：assets/casebook_seed/

已存在时不覆盖：退出 1，并提示追加 --force。
--force：删除并重建骨架；会丢失现有案例账目，仅在确认放弃时使用。

退出码：0 = 骨架已生成；1 = 已存在未重建 / 种子缺失 / 重建失败。
"""
import argparse
import os
import shutil
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
SEED_DIR = os.path.join(REPO_ROOT, "assets", "casebook_seed")
DEFAULT_TARGET = str(Path.home() / ".ai-casebook")
REQUIRED_SEED = [
    "00_index.md",
    "Rules_Structure.md",
    os.path.join("cases", "_drafts", "README.md"),
]


def fail(msg):
    print("FAIL " + msg)
    return 1


def check_seed():
    missing = [rel for rel in REQUIRED_SEED
               if not os.path.isfile(os.path.join(SEED_DIR, rel))]
    if missing:
        return fail(f"种子目录缺失: {SEED_DIR}（缺少 {', '.join(missing)}）")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="初始化用户级案例库骨架（默认 ~/.ai-casebook）")
    parser.add_argument("--target", default=DEFAULT_TARGET,
                        help="目标目录（默认 ~/.ai-casebook）")
    parser.add_argument("--force", action="store_true",
                        help="删除并重建已存在的目标目录（会丢失现有案例账目）")
    args = parser.parse_args()

    rc = check_seed()
    if rc:
        return rc

    target = os.path.abspath(os.path.expanduser(args.target))
    protected = {
        os.path.abspath(os.path.expanduser("~")),
        os.path.abspath(os.sep),
        os.path.abspath(REPO_ROOT),
    }
    if target in protected:
        return fail(f"拒绝在受保护目录上初始化/重建: {target}")

    if os.path.exists(target):
        if not args.force:
            print(f"CASEBOOK 已存在: {target}")
            print("未覆盖。确认重建，请加 --force；现有目录会先整体移走备份。")
            return 1
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = "{}.backup-{}".format(target, stamp)
        print(f"WARNING: --force 将重建 {target}；原目录先整体移走：{backup}")
        shutil.move(target, backup)

    os.makedirs(target, exist_ok=True)
    shutil.copytree(SEED_DIR, target, dirs_exist_ok=True)
    os.makedirs(os.path.join(target, "cases"), exist_ok=True)
    os.makedirs(os.path.join(target, "cases", "_drafts"), exist_ok=True)
    os.makedirs(os.path.join(target, "archive"), exist_ok=True)
    os.makedirs(os.path.join(target, "config"), exist_ok=True)

    missing = [rel for rel in REQUIRED_SEED
               if not os.path.isfile(os.path.join(target, rel))]
    if missing:
        return fail(f"初始化后仍缺文件: {', '.join(missing)}")

    cases_dir = os.path.join(target, "cases")
    case_count = len([n for n in os.listdir(cases_dir)
                      if n.startswith("C-") and n.endswith(".md")])
    print(f"已初始化 CASEBOOK: {target}")
    print(f"案例数 {case_count}；空库账目 0 = 0，X=0 / Y=0 / Z=0（新增案例后同步账目）")
    print("新建案例: 先运行 python scripts/sediment.py probe --casebook <测试库> "
          "--query \"<经验摘要>\"，再用 sediment.py create/append；只有 ok=true 才算成功")
    print("边界: 自动写入只限测试根下的独立 v2 库；真实库保持只读")
    print("校验: python scripts/check_casebook.py --casebook <测试库> --mode auto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
