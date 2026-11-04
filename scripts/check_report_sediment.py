#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S12 交付报告沉淀三节检查。

用法：
  python scripts/check_report_sediment.py <report.md> [more.md ...]
  python scripts/check_report_sediment.py --selftest

规则：报告中每个包含「已修复」的标题节，必须同时出现「新坑」「旧线」「资产」三个标签；
无标题的报告按整篇一节处理。脚本只验标签是否存在，不验内容真伪——内容真假仍由审查方看。

退出码：0 = 全部满足；1 = 有缺失；2 = 用法错误。
"""
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

LABELS = ("新坑", "旧线", "资产")


def sections(text):
    """按 markdown 标题切节；没有标题时整篇为一节。"""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(r"^#{1,6}\s+", line)]
    if not starts:
        return [("（全文）", text)]
    result = []
    if starts[0] > 0:
        result.append(("（标题前）", "\n".join(lines[:starts[0]])))
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        result.append((lines[start].strip(), "\n".join(lines[start:end])))
    return result


def analyze(text):
    missing = []
    for title, body in sections(text):
        if "已修复" not in body:
            continue
        lack = [label for label in LABELS if label not in body]
        if lack:
            missing.append((title, lack))
    return missing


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


def selftest():
    ok = True
    got = analyze(GOOD)
    print(("PASS " if not got else "FAIL ") + "正例：三节齐全应通过")
    ok = ok and not got
    got = analyze(BAD)
    bad_expected = got and got[0][1] == ["资产"]
    print(("PASS " if bad_expected else "FAIL ") + "反例：缺资产应报红")
    ok = ok and bad_expected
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
