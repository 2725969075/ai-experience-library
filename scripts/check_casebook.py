#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_casebook.py — Phase 1 casebook integrity checker.

Modes:
  auto    index format decides index checks; each case auto-detected
  strict  v2 index + v2 cases only
  legacy  old five-column index + legacy cases (read-only compatibility)

Checks index/rows/links, case metadata/body, variants, related warnings,
playbooks, protocol references and index rebuildability.  It does not verify
that the experience content is true.

Legacy redline exception ledgers are opt-in: they are loaded only when
--exceptions is passed explicitly (formal approval tooling).  By default a
legacy_redline case with a long redline only WARNs; a case without the
legacy_redline marker with a long redline is still ERROR.  Pass
--legacy-origin <real casebook> together with --exceptions to verify A-class
source files.
"""
import glob
import os
import re
import sys
import tempfile

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

import casebook_model as model

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
EXTERNAL_IDS_FILE = os.path.join(REPO_ROOT, "assets", "external_case_ids.txt")
DEFAULT_PROTOCOLS = [
    os.path.join(REPO_ROOT, "references", "protocol-v3.4.md"),
    os.path.join(REPO_ROOT, "SKILL.md"),
]


def load_external_ids():
    ids = set()
    if os.path.isfile(EXTERNAL_IDS_FILE):
        for line in open(EXTERNAL_IDS_FILE, encoding="utf-8"):
            match = re.match(r"\s*(C-\d+)\b", line)
            if match:
                ids.add(match.group(1))
    return ids


def collect_cases(base):
    c_files = sorted(glob.glob(os.path.join(base, "cases", "C-*.md")))
    d_files = sorted(glob.glob(os.path.join(base, "cases", "_drafts", "D-*.md")))
    c_cases = []
    d_cases = []
    for path in c_files:
        case = model.parse_case_file(path)
        case["file"] = os.path.basename(path)
        c_cases.append(case)
    for path in d_files:
        case = model.parse_case_file(path)
        case["file"] = os.path.basename(path)
        d_cases.append(case)
    return c_cases, d_cases


def check_cases(c_cases, d_cases, base, mode, errors, warnings,
                exceptions=None, legacy_origin=None, ledger_error=None,
                expected_batch=None, enforce_exceptions=False):
    seen = {}
    all_cases = c_cases + d_cases
    for case in all_cases:
        cid = case.get("id")
        expected = os.path.splitext(case.get("file", ""))[0].split("_")[0]
        if cid != expected:
            errors.append("正文编号与文件名不一致: {} 标题={}".format(case.get("file"), cid))
        if cid in seen:
            errors.append("案例编号重复: {}（{} / {}）".format(cid, seen[cid], case.get("file")))
        else:
            seen[cid] = case.get("file")
        if mode == "strict":
            case_mode = "strict"
        elif mode == "legacy":
            case_mode = "legacy"
        else:
            case_mode = "strict" if case.get("v2") else "legacy"
        case_errors, case_warnings = model.validate_case(
            case, mode=case_mode, casebook=base, exceptions=exceptions,
            legacy_origin=legacy_origin, enforce_exceptions=enforce_exceptions,
            ledger_error=ledger_error, expected_batch=expected_batch)
        errors.extend("{}: {}".format(cid, item) for item in case_errors)
        warnings.extend(case_warnings)
    ids = set(seen)
    for case in all_cases:
        for target in case.get("related") or []:
            if target not in ids:
                warnings.append("WARN: {} related -> {} not found".format(case.get("id"), target))
    shapes = {}
    for case in c_cases:
        key = model.normalize_shape(case.get("name"))
        if key in shapes:
            warnings.append("WARN: {} duplicate shape -> {}".format(case.get("id"), shapes[key]))
        else:
            shapes[key] = case.get("id")


def check_chain(index, ids, errors):
    chain = index.get("chain", "")
    if not chain:
        errors.append("索引缺少 **转正链** 行")
        return
    for source, target in re.findall(r"([CD]-\d{3,})\s*(?:→|->)\s*(C-\d{3,})", chain):
        if target not in ids:
            errors.append("转正链引用了不存在的正式案例: {}（{}）".format(target, source))


def check_index_v2(index, c_cases, base, errors):
    if not index.get("is_v2"):
        errors.append("索引不是 v2 格式")
        return
    ids = {case["id"] for case in c_cases}
    rows = index.get("rows", [])
    generated = [model.index_row_from_case(case) for case in c_cases]
    for diff in model.compare_rows(rows, generated):
        errors.append("索引行与案例不一致: " + diff)
    if index.get("health"):
        errors.append("v2 索引仍含健康行；应退役")
    if "此前" in index.get("ledger", ""):
        errors.append("v2 索引仍含对账历史链；应先 rebuild-index --migrate-history")
    ledger = index.get("ledger", "")
    ledger_match = re.search(
        r"索引条目数\s*=\s*(\d+)\s*=\s*详情文件数(?:（不含 _drafts/）)?\s*=\s*(\d+)", ledger)
    if not ledger_match:
        errors.append("对账行缺失或格式不合法")
    else:
        left, right = int(ledger_match.group(1)), int(ledger_match.group(2))
        if left != len(c_cases) or right != len(c_cases):
            errors.append("对账行数字与实际不符: {}/{} vs {}".format(left, right, len(c_cases)))
    check_chain(index, ids, errors)


def check_index_legacy(index, c_cases, d_cases, base, errors):
    if index.get("is_v2"):
        errors.append("legacy 模式收到 v2 索引；请改用 --mode auto/strict")
        return
    c_ids = {case["id"] for case in c_cases}
    rows = index.get("rows", [])
    row_ids = [row.get("id") for row in rows]
    if len(row_ids) != len(set(row_ids)):
        errors.append("索引登记了重复编号")
    if set(row_ids) != c_ids:
        missing = sorted(c_ids - set(row_ids))
        extra = sorted(set(row_ids) - c_ids)
        if missing:
            errors.append("文件存在但索引未登记: {}".format(missing))
        if extra:
            errors.append("索引登记但文件缺失: {}".format(extra))
    for row in rows:
        path = os.path.join(base, row.get("path", "").replace("/", os.sep))
        if row.get("path") and not os.path.exists(path):
            errors.append("索引断链: {}".format(row.get("path")))
    ledger = index.get("ledger", "")
    ledger_match = re.search(
        r"索引条目数\s*=\s*(\d+)\s*=\s*详情文件数(?:（不含 _drafts/）)?\s*=\s*(\d+)", ledger)
    if not ledger_match:
        errors.append("对账行缺失或格式不合法")
    else:
        left, right = int(ledger_match.group(1)), int(ledger_match.group(2))
        if left != len(c_cases) or right != len(c_cases):
            errors.append("对账行数字与实际不符: {}/{} vs {}".format(left, right, len(c_cases)))
    health = index.get("health", "")
    health_match = re.search(r"当前[：:]\s*X\s*=\s*(\d+)\s*/\s*Y\s*=\s*(\d+)\s*/\s*Z\s*=\s*(\d+)", health)
    if not health_match:
        errors.append("健康行缺失或格式不合法")
    else:
        x, y, z = map(int, health_match.groups())
        if not (x >= y >= z >= 0):
            errors.append("健康行单调性违反: X={} Y={} Z={}".format(x, y, z))
        if x > 0 and y == 0:
            errors.append("健康行沉淀失败状态: X={}>0 而 Y=0".format(x))
        targets = re.findall(r"([CD]-\d{3,})\s*(?:→|->)\s*(C-\d{3,})", index.get("chain", ""))
        if z > 0 and len({target for _, target in targets}) != z:
            errors.append("转正链条数与 Z 不符")
        for _, target in targets:
            if target not in c_ids:
                errors.append("转正链引用了不存在的正式案例: {}".format(target))
    readme = os.path.join(base, "cases", "_drafts", "README.md")
    if os.path.exists(readme):
        text = model.read_text(readme)
        match = re.search(r"当前草稿数[：:]\s*(\d+)", text)
        if match and int(match.group(1)) != len(d_cases):
            errors.append("草稿数不符: README={} 实际={}".format(match.group(1), len(d_cases)))
    for case in d_cases:
        if isinstance(case.get("hit_count"), int) and case["hit_count"] >= 3:
            errors.append("草稿命中次数已达到 3 但尚未转正: {}".format(case["id"]))


def check_playbooks(base, c_cases, d_cases, errors, warnings):
    playbooks = os.path.join(base, "playbooks")
    if not os.path.isdir(playbooks):
        return
    index_path = os.path.join(playbooks, "00_playbooks_index.md")
    if not os.path.isfile(index_path):
        errors.append("playbooks/ 存在但手册索引缺失")
        return
    text = model.read_text(index_path)
    links = set()
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if target.startswith(("http://", "https://", "#")):
            continue
        links.add(target.replace("\\", "/"))
        if not os.path.exists(os.path.join(playbooks, target)):
            errors.append("手册索引断链: {}".format(target))
    for name in sorted(os.listdir(playbooks)):
        folder = os.path.join(playbooks, name)
        if not os.path.isdir(folder):
            continue
        manual = "{}/manual.md".format(name)
        if not os.path.isfile(os.path.join(folder, "manual.md")):
            errors.append("手册目录缺 manual.md: {}/".format(name))
        elif manual not in links:
            errors.append("孤儿手册（手册索引未登记）: {}/".format(name))
    for case in c_cases + d_cases:
        playbook = case.get("playbook")
        if playbook and not os.path.exists(os.path.join(base, playbook)):
            message = "案例操作知识指针断链: {} -> {}".format(case.get("id"), playbook)
            if case.get("v2"):
                errors.append(message)
            else:
                warnings.append("WARN: " + message)


def check_protocol(casebook, c_cases, protocol_args, errors, warnings):
    candidates = protocol_args or DEFAULT_PROTOCOLS
    candidates = [path for path in candidates if os.path.exists(path)]
    if not candidates:
        errors.append("未找到协议文件；协议引用检查无法执行")
        return
    text = "\n".join(model.read_text(path) for path in candidates)
    refs = set(re.findall(r"\[案 (C-\d{3,})\]", text))
    c_ids = {case["id"] for case in c_cases}
    external = load_external_ids()
    missing = sorted(refs - c_ids - external)
    if missing:
        errors.append("协议引用了不存在的案例: {}".format(missing))
    draft_refs = re.findall(r"\[案 (D-\d{3,})\]|依据 (D-\d{3,})|按 (D-\d{3,})\b|参照 (D-\d{3,})", text)
    draft_ids = sorted({item for group in draft_refs for item in group if item})
    if draft_ids:
        errors.append("协议引用了未转正草稿: {}".format(draft_ids))
    if refs - c_ids:
        allowed = sorted((refs - c_ids) & external)
        if allowed:
            warnings.append("协议引用: {} 个作者编号本地不存在（external_case_ids 放行）".format(len(allowed)))


def run_checks(base, mode="auto", protocol_args=None, index_rebuild_check=False,
               exceptions_path=None, legacy_origin=None, expected_batch=None):
    errors = []
    warnings = []
    protocol_args = protocol_args or []
    index_file = os.path.join(base, "00_index.md")
    if not os.path.isfile(index_file):
        return ["索引文件不存在: {}".format(index_file)], warnings, "missing"
    index = model.parse_index_text(model.read_text(index_file))
    c_cases, d_cases = collect_cases(base)
    exceptions = None
    ledger_error = None
    pending = 0
    effective_batch = expected_batch
    if exceptions_path and (index.get("is_v2") or mode == "strict"):
        ledger_data, _ = model.load_redline_exceptions_data(exceptions_path)
        if ledger_data and effective_batch is None:
            effective_batch = ledger_data.get("migration_batch")
        exceptions, ledger_error, pending = model.load_redline_exceptions(
            exceptions_path, expected_batch=effective_batch)
    check_cases(c_cases, d_cases, base, mode, errors, warnings,
                exceptions=exceptions, legacy_origin=legacy_origin,
                ledger_error=ledger_error, expected_batch=effective_batch,
                enforce_exceptions=exceptions_path is not None)
    has_long_legacy = any(
        case.get("v2")
        and len((case.get("redline") or "").strip()) > 30
        and str(case.get("legacy_redline") or "").lower() == "true"
        for case in c_cases)
    if has_long_legacy and exceptions is not None:
        if pending:
            warnings.append("WARN: 例外台账 {} 条待产品负责人批准".format(pending))
        if not legacy_origin and any(
                entry.get("class") == "A" for entry in exceptions.values()):
            warnings.append(
                "WARN: 未提供 --legacy-origin，A 类历史来源文件未逐一验证（台账哈希仍参与匹配）")
    if mode == "strict" and not index.get("is_v2"):
        errors.append("strict 模式要求 v2 索引")
    if mode == "legacy":
        check_index_legacy(index, c_cases, d_cases, base, errors)
    elif index.get("is_v2"):
        check_index_v2(index, c_cases, base, errors)
    else:
        check_index_legacy(index, c_cases, d_cases, base, errors)
    if index_rebuild_check:
        if not index.get("is_v2"):
            errors.append("--index-rebuild-check 需要 v2 索引")
        else:
            generated = [model.index_row_from_case(case) for case in c_cases]
            for diff in model.compare_rows(index.get("rows", []), generated):
                errors.append("索引不可重建: " + diff)
            if "此前" in index.get("ledger", ""):
                errors.append("索引仍含历史链，不能视为可重建完成")
            if index.get("health"):
                errors.append("索引仍含健康行")
    check_playbooks(base, c_cases, d_cases, errors, warnings)
    check_protocol(base, c_cases, protocol_args, errors, warnings)
    return errors, warnings, "v2" if index.get("is_v2") else "legacy"


def print_result(base, mode, errors, warnings, index_kind):
    print("CASEBOOK {}".format(base))
    print("MODE {} / INDEX {}".format(mode, index_kind))
    for warning in warnings:
        print(warning)
    if errors:
        print("\n失败清单:")
        for error in errors:
            print("  ✗ " + error)
        return 1
    print("\n✓ CASEBOOK 账目全绿")
    return 0


def make_case_text(case_id, name, redline="先验证再宣称", related="null"):
    now = model.now_iso_us()
    return """# {cid} {name}

> schema：2
> id：{cid}
> name：{name}
> scope：global
> project：null
> status：provisional
> confidence：low
> source：execution_failure
> created_at：{now}
> updated_at：{now}
> hit_count：0
> tags：test
> related：{related}
> playbook：null

**信号**：出现可复现的测试信号。

**事故**：临时自测构造的真实路径与关键证据。

**根因**：把未验证状态误当成已验证。

**红线**：{redline}

**检查**：运行独立断言并核对退出码与输出。

*变体*：无
""".format(cid=case_id, name=name, now=now, related=related, redline=redline)


def selftest():
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="check-v2-selftest-") as temp:
        base = os.path.join(temp, "book")
        os.makedirs(os.path.join(base, "cases", "_drafts"))
        os.makedirs(os.path.join(base, "archive"))
        text = make_case_text("C-001", "自测形状")
        path = os.path.join(base, "cases", "C-001_自测形状.md")
        model.write_text(path, text)
        case = model.parse_case_file(path)
        index_text = model.render_index([model.index_row_from_case(case)], "seed", "无")
        model.write_text(os.path.join(base, "00_index.md"), index_text)
        model.write_text(os.path.join(base, "cases", "_drafts", "README.md"),
                         "# _drafts/\n\n当前草稿数：0\n")
        protocol = os.path.join(temp, "protocol.md")
        model.write_text(protocol, "# test protocol\n")
        errors, warnings, kind = run_checks(base, "auto", [protocol])
        check(not errors and kind == "v2", "v2 案例与索引全绿")
        check(any("WARN" in item and "related" in item for item in warnings) is False,
              "无 related 缺链时不产生 WARN")
        bad = text.replace("related：null", "related：C-999")
        model.write_text(path, bad)
        case = model.parse_case_file(path)
        model.write_text(os.path.join(base, "00_index.md"),
                         model.render_index([model.index_row_from_case(case)], "seed", "无"))
        errors, warnings, _ = run_checks(base, "auto", [protocol])
        check(not errors and any("WARN: C-001 related -> C-999 not found" in item for item in warnings),
              "related 缺失为 WARN 且退出码不变")
        long_redline = "一" * 31
        model.write_text(path, make_case_text("C-001", "自测形状", long_redline))
        case = model.parse_case_file(path)
        model.write_text(os.path.join(base, "00_index.md"),
                         model.render_index([model.index_row_from_case(case)], "seed", "无"))
        errors, warnings, _ = run_checks(base, "auto", [protocol])
        check(any("实际长度=31" in item for item in errors),
              "红线报错包含去空白后的实际长度")
        model.write_text(path, text)
        case = model.parse_case_file(path)
        model.write_text(os.path.join(base, "00_index.md"),
                         model.render_index([model.index_row_from_case(case)], "count-wrong", "无")
                         .replace("索引条目数 = 1", "索引条目数 = 2"))
        errors, warnings, _ = run_checks(base, "auto", [protocol])
        check(any("对账行数字与实际不符" in item for item in errors),
              "对账行数字不符报红")
        marker_text = make_case_text("C-002", "历史长红线", long_redline).replace(
            "> playbook：null\n", "> playbook：null\n> legacy_redline：true\n")
        marker_path = os.path.join(base, "cases", "C-002_历史长红线.md")
        model.write_text(marker_path, marker_text)
        marker_case = model.parse_case_file(marker_path)
        model.write_text(os.path.join(base, "00_index.md"),
                         model.render_index([model.index_row_from_case(case),
                                             model.index_row_from_case(marker_case)],
                                            "seed", "无"))
        errors, warnings, _ = run_checks(base, "auto", [protocol])
        check(not errors and any("legacy_redline" in item for item in warnings),
              "legacy_redline 长红线无台账只告警")
        legacy_text = "# C-004 旧式形状\n\n**信号**：旧格式。\n\n**事故**（2026-01-01）：旧事故。\n\n**根因**：旧根因。\n\n**红线**：" + "长" * 31 + "\n\n*变体*：无\n"
        model.write_text(os.path.join(base, "cases", "C-004_旧式形状.md"), legacy_text)
        legacy_case = model.parse_case_file(os.path.join(base, "cases", "C-004_旧式形状.md"))
        errors, warnings = model.validate_case(legacy_case, mode="legacy", casebook=base)
        check(not [item for item in errors if "事故" in item],
              "legacy 模式解析 **事故**（日期） 标签")
        check(any("redline length=31" in item for item in warnings),
              "legacy 超长红线只告警")
        print("RESULT: {} PASS".format(passed))
    return 0


def parse_args(argv):
    base = None
    mode = "auto"
    protocols = []
    rebuild = False
    selftest_flag = False
    exceptions_path = None
    legacy_origin = None
    expected_batch = model.CURRENT_MIGRATION_BATCH
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--casebook" and index + 1 < len(argv):
            index += 1
            base = argv[index]
        elif arg == "--mode" and index + 1 < len(argv):
            index += 1
            mode = argv[index]
        elif arg == "--protocol" and index + 1 < len(argv):
            index += 1
            protocols.append(argv[index])
        elif arg == "--exceptions" and index + 1 < len(argv):
            index += 1
            exceptions_path = argv[index]
        elif arg == "--legacy-origin" and index + 1 < len(argv):
            index += 1
            legacy_origin = argv[index]
        elif arg == "--expected-batch" and index + 1 < len(argv):
            index += 1
            expected_batch = argv[index]
        elif arg == "--index-rebuild-check":
            rebuild = True
        elif arg == "--selftest":
            selftest_flag = True
        elif arg in ("-h", "--help"):
            print(__doc__.strip())
            raise SystemExit(0)
        elif not arg.startswith("-") and base is None:
            base = arg
        else:
            raise SystemExit("未知参数: " + arg)
        index += 1
    return (base, mode, protocols, rebuild, selftest_flag, exceptions_path,
            legacy_origin, expected_batch)


def main(argv=None):
    (base, mode, protocols, rebuild, run_selftest,
     exceptions_path, legacy_origin, expected_batch) = parse_args(
        list(argv or sys.argv[1:]))
    if run_selftest:
        return selftest()
    if mode not in ("auto", "strict", "legacy"):
        print("FAIL --mode 只能是 auto/strict/legacy")
        return 2
    if not base:
        print("FAIL 缺少 --casebook")
        return 2
    base = os.path.abspath(os.path.expanduser(base))
    if not os.path.isdir(base):
        print("FAIL CASEBOOK 目录不存在: {}".format(base))
        return 1
    errors, warnings, kind = run_checks(base, mode, protocols, rebuild,
                                        exceptions_path, legacy_origin,
                                        expected_batch)
    return print_result(base, mode, errors, warnings, kind)


if __name__ == "__main__":
    sys.exit(main())
