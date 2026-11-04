#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""9.7 轻量任务豁免反向验证。

验证三件事：
1. 只有白名单两条（纯问答 / 单文件≤10行且一次通过且未命中9.1）可豁免；
2. 任一条件不满足（多文件、超行数、命中9.1、自称很小）都不得豁免；
3. 即使豁免，报告仍必须写沉淀三节（新坑可写豁免理由）。

用法：python scripts/verify_exemption.py
退出码：0 = 全部断言通过；1 = 有反例被误判。
"""
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CASES = [
    dict(name="纯问答无代码变更", files=0, lines=0, first_pass=True, triggers=[], expect="exempt-1"),
    dict(name="单文件恰好10行一次通过", files=1, lines=10, first_pass=True, triggers=[], expect="exempt-2"),
    dict(name="单文件11行", files=1, lines=11, first_pass=True, triggers=[], expect="none"),
    dict(name="两个文件各10行", files=2, lines=10, first_pass=True, triggers=[], expect="none"),
    dict(name="单文件10行但命中9.1", files=1, lines=10, first_pass=True, triggers=["用户报障"], expect="none"),
    dict(name="自称任务很小但两文件", files=2, lines=20, first_pass=True, triggers=[], expect="none"),
    dict(name="单文件10行但非一次通过", files=1, lines=10, first_pass=False, triggers=[], expect="none"),
]


def classify(case):
    if case["files"] == 0 and case["lines"] == 0 and case["first_pass"] and not case["triggers"]:
        return "exempt-1"
    if case["files"] == 1 and case["lines"] <= 10 and case["first_pass"] and not case["triggers"]:
        return "exempt-2"
    return "none"


def has_three_sections(report):
    return all(k in report for k in ("新坑", "旧线", "资产"))


REPORTS = [
    ("豁免报告带三节", "已修复\n新坑：豁免：白名单第 1 条\n旧线：无\n资产：无", True),
    ("豁免报告缺资产", "已修复\n新坑：豁免：白名单第 2 条\n旧线：无", False),
    ("非豁免报告缺新坑", "已修复\n旧线：无\n资产：无", False),
]


def main():
    fails = []
    for case in CASES:
        got = classify(case)
        ok = got == case["expect"]
        print(("PASS " if ok else "FAIL ") + case["name"] + f" | got={got} expect={case['expect']}")
        if not ok:
            fails.append(case["name"])
    for name, report, expected in REPORTS:
        got = has_three_sections(report)
        ok = got == expected
        print(("PASS " if ok else "FAIL ") + name + f" | three_sections={got}")
        if not ok:
            fails.append(name)
    print("RESULT:", "GREEN" if not fails else "RED")
    if fails:
        print("失败:", fails)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
