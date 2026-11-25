#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付报告沉淀三节检查。

用法：
  python scripts/check_report_sediment.py <report.md> [more.md ...]
  python scripts/check_report_sediment.py --selftest

规则：与 stop_gate 同一口径——全文出现任一完成宣称（共用 stop_gate.has_completion_claim，
含「已修复/验证通过/全绿/修复完成/完成」及完成形态）时，
整篇必须同时出现「新坑」「旧线」「资产」三个标签；标题式（## 新坑）与列表式（- 新坑：）都认。
无宣称词的报告直接通过。脚本只验标签是否存在，不验内容真伪——内容真假仍由审查方看。

退出码：0 = 全部满足；1 = 有缺失；2 = 用法错误。
"""
import os
import re
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
from stop_gate import has_completion_claim

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

LABELS = ("新坑", "旧线", "资产")


def analyze(text):
    if not has_completion_claim(text):
        return []
    lack = [label for label in LABELS if label not in text]
    return [("（全文）", lack)] if lack else []


def check_file(path):
    text = open(path, encoding="utf-8").read()
    missing = analyze(text)
    if not missing:
        print(f"PASS {path}")
        return True
    print(f"FAIL {path}")
    for title, lack in missing:
        print(f"  - {title}: 缺 {'/'.join(lack)}")
    return False


GOOD = """# 修复报告

## 某测评详情

已修复。截图与接口均通过。

- 新坑：无
- 旧线：C-028 测量工具先自检
- 资产：scripts/verify_batch3_ui.py
"""

BAD = """# 修复报告

## 某测评详情

已修复。截图与接口均通过。

- 新坑：无
- 旧线：C-028 测量工具先自检
"""

OFFICIAL = """# 完成汇报

## 新坑
无

## 旧线
C-028 测量工具先自检

## 资产
scripts/x.py

本轮已修复，验证通过。
"""

CLAIM_ONLY = """验证通过，测试全绿，修改完成。
"""

COMPLETION_ONLY = """任务已完成。新坑：无
"""

DISCUSSION = """本轮只是解释代码：check_all 自测全绿，没有改动文件。
"""


def selftest():
    ok = True
    got = analyze(GOOD)
    print(("PASS " if not got else "FAIL ") + "正例：列表式三节齐全应通过")
    ok = ok and not got
    got = analyze(BAD)
    bad_expected = got and got[0][1] == ["资产"]
    print(("PASS " if bad_expected else "FAIL ") + "反例：缺资产应报红")
    ok = ok and bad_expected
    got = analyze(OFFICIAL)
    print(("PASS " if not got else "FAIL ") + "正例：SKILL.md 官方 ## 三节模板应通过")
    ok = ok and not got
    got = analyze(CLAIM_ONLY)
    claim_expected = got and got[0][1] == ["新坑", "旧线", "资产"]
    print(("PASS " if claim_expected else "FAIL ") + "反例：只宣称无三节应报红（与 stop_gate 同口径）")
    ok = ok and claim_expected
    got = analyze(COMPLETION_ONLY)
    completion_expected = got and got[0][1] == ["旧线", "资产"]
    print(("PASS " if completion_expected else "FAIL ") + "反例：裸完成宣称缺节应报红")
    ok = ok and completion_expected
    got = analyze(DISCUSSION)
    print(("PASS " if not got else "FAIL ") + "正例：讨论语境含弱宣称词应放行")
    ok = ok and not got
    print("RESULT:", "GREEN" if ok else "RED")
    return 0 if ok else 1


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__.strip())
        return 2
    if args == ["--selftest"]:
        return selftest()
    results = [check_file(p) for p in args]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
