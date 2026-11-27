#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Positive/negative tests for legacy_redline external exceptions.

The tests build temporary casebooks and ledgers; they never touch the real
casebook or the staging library.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

import casebook_model as model
import check_casebook
import manage_casebook
import switch_casebook

ROOT = Path(__file__).resolve().parent.parent
REAL_LEDGER = ROOT / "docs" / "design" / "phase5-redline-exceptions.json"

# Python 3.9 Path.write_text has no newline argument; keep fixture bytes stable.
if sys.version_info < (3, 10):
    def _write_text(self, data, encoding=None, errors=None, newline=None):
        with open(str(self), "w", encoding=encoding or "utf-8",
                  errors=errors, newline=newline) as handle:
            handle.write(data)
    Path.write_text = _write_text


def sha_file(path):
    return model.sha256_file(str(path))


def redline_hash(case):
    return model.sha256_text((case.get("redline") or "").strip())


def legacy_text(cid, name, redline="旧红线"):
    return (
        "# {cid} {name}\n"
        "> 家族：§T 自测\n\n"
        "**信号**：旧格式自测信号。\n\n"
        "**事故**：旧格式自测事故。\n\n"
        "**根因**：旧格式自测根因。\n\n"
        "**红线**：{redline}\n\n"
        "*变体*：无\n"
    ).format(cid=cid, name=name, redline=redline)


def d_text(did, name, redline="D 来源长红线"):
    return (
        "# {did} {name}\n"
        "> 家族：§T 自测\n\n"
        "**信号**：D 来源信号。\n\n"
        "**事故**：D 来源事故。\n\n"
        "**根因**：D 来源根因。\n\n"
        "**红线**：{redline}\n\n"
        "*变体*：无\n"
    ).format(did=did, name=name, redline=redline)


def build_fixture(root, extra_long=False, tamper=None):
    book = root / "book"
    legacy = root / "legacy"
    cases = book / "cases"
    drafts = cases / "_drafts"
    archive = book / "archive" / "drafts"
    legacy_cases = legacy / "cases"
    for path in (cases, drafts, archive, legacy_cases):
        path.mkdir(parents=True, exist_ok=True)

    long_redline = "一" * 31
    a_text = check_casebook.make_case_text("C-001", "历史长红线", long_redline)
    b_text = check_casebook.make_case_text("C-002", "迁移长红线", long_redline)
    a_text = a_text.replace("> playbook：null\n", "> playbook：null\n> legacy_redline：true\n")
    b_text = b_text.replace("> playbook：null\n", "> playbook：null\n> legacy_redline：true\n")

    if extra_long:
        c_text = check_casebook.make_case_text("C-003", "新增长红线", long_redline)
        (cases / "C-003_新增长红线.md").write_text(c_text, encoding="utf-8", newline="")

    a_path = cases / "C-001_历史长红线.md"
    b_path = cases / "C-002_迁移长红线.md"
    a_path.write_text(a_text, encoding="utf-8", newline="")
    b_path.write_text(b_text, encoding="utf-8", newline="")
    origin_a = legacy_cases / "C-001_旧案.md"
    origin_a.write_text(legacy_text("C-001", "旧案"), encoding="utf-8", newline="")
    origin_d = archive / "D-001_来源.md"
    origin_d.write_text(d_text("D-001", "来源"), encoding="utf-8", newline="")
    (drafts / "README.md").write_text("# _drafts/\n\n当前草稿数：0\n",
                                     encoding="utf-8", newline="")
    protocol = root / "protocol.md"
    protocol.write_text("# test protocol\n", encoding="utf-8", newline="")

    a_case = model.parse_case_file(str(a_path))
    b_case = model.parse_case_file(str(b_path))
    rows = [model.index_row_from_case(a_case), model.index_row_from_case(b_case)]
    if extra_long:
        c_case = model.parse_case_file(str(cases / "C-003_新增长红线.md"))
        rows.append(model.index_row_from_case(c_case))
    (book / "00_index.md").write_text(
        model.render_index(rows, "test", "无"), encoding="utf-8", newline="")

    a_origin = model.parse_case_text(origin_a.read_text(encoding="utf-8"))
    d_origin = model.parse_case_text(origin_d.read_text(encoding="utf-8"))
    entries = [
        {
            "id": "C-001", "class": "A", "migration_batch": "phase5-20261125",
            "origin_type": "legacy_c", "origin_id": "C-001",
            "origin_file_sha256": sha_file(origin_a),
            "origin_body_sha256": model.file_no_meta_hash_text(a_origin),
            "case_file_sha256": sha_file(a_path),
            "redline_sha256": redline_hash(a_case),
            "approved_by": "selftest", "approved_at": "2026-11-26",
            "reason": "A class selftest",
        },
        {
            "id": "C-002", "class": "B", "migration_batch": "phase5-20261125",
            "origin_type": "d_draft", "origin_id": "D-001",
            "origin_file_sha256": sha_file(origin_d),
            "origin_body_sha256": model.sections_hash_text(d_origin),
            "case_file_sha256": sha_file(b_path),
            "redline_sha256": redline_hash(b_case),
            "approved_by": "selftest", "approved_at": "2026-11-26",
            "reason": "B class selftest",
        },
    ]
    if tamper == "forged_id":
        entries[0]["id"] = "C-999"
        entries[0]["origin_id"] = "C-999"
    if tamper == "origin":
        origin_d.write_text(d_text("D-001", "来源", "D 来源长红线被改"), encoding="utf-8", newline="")
    if tamper in ("redline", "body"):
        original = a_path.read_text(encoding="utf-8")
        if tamper == "redline":
            changed = original.replace("**红线**：" + long_redline, "**红线**：" + "二" * 31)
        else:
            changed = original.replace("*变体*：无", "正文被篡改。\n\n*变体*：无")
        a_path.write_text(changed, encoding="utf-8", newline="")
        refreshed = [model.parse_case_file(str(a_path)),
                     model.parse_case_file(str(b_path))]
        if extra_long:
            refreshed.append(model.parse_case_file(str(cases / "C-003_新增长红线.md")))
        (book / "00_index.md").write_text(
            model.render_index([model.index_row_from_case(item) for item in refreshed],
                               "test", "无"),
            encoding="utf-8", newline="")
    ledger = {
        "schema": "ai-experience-library-redline-exceptions-v1",
        "migration_batch": "phase5-20261125",
        "status": "approved",
        "entries": entries,
    }
    ledger_path = root / "ledger.json"
    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="")
    return book, ledger_path, legacy, protocol


def main():
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    # Real ledger loads and is pending approval.
    if not REAL_LEDGER.exists():
        # docs/ 设计文档已随 v2.0.0 移除，真实台账不再是仓库资产；此项降级为 SKIP。
        print("SKIP 真实台账加载：docs/design/phase5-redline-exceptions.json 已随 v2.0.0 移除")
    else:
        entries, error, pending = model.load_redline_exceptions(str(REAL_LEDGER))
        check(error is None and len(entries) == 27 and pending == 27,
              "真实台账加载：27 条、全部待审批")

    with tempfile.TemporaryDirectory(prefix="redline-tests-") as temp:
        base = Path(temp)
        book, ledger, legacy, protocol = build_fixture(base / "positive")
        errors, warnings, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(ledger),
            legacy_origin=str(legacy))
        check(not errors and any("ledger matched" in w for w in warnings),
              "合法历史例外：匹配台账后只 WARN")

        book, ledger, legacy, protocol = build_fixture(base / "forged", tamper="forged_id")
        errors, _, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(ledger),
            legacy_origin=str(legacy))
        check(any("未绑定外部例外台账" in e for e in errors),
              "伪造 ID：台账找不到案例编号则 ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "redline", tamper="redline")
        errors, _, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(ledger),
            legacy_origin=str(legacy))
        check(any("红线哈希" in e for e in errors),
              "篡改红线：红线哈希不匹配则 ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "body", tamper="body")
        errors, _, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(ledger),
            legacy_origin=str(legacy))
        check(any("案例文件哈希" in e for e in errors),
              "篡改正文：案例文件哈希不匹配则 ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "missing")
        missing = base / "missing" / "no-ledger.json"
        errors, _, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(missing),
            legacy_origin=str(legacy))
        check(any("例外台账不存在" in e for e in errors),
              "缺失台账：历史例外必须 ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "new-long", extra_long=True)
        errors, _, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(ledger),
            legacy_origin=str(legacy))
        check(any("红线实际长度" in e for e in errors),
              "新建超长红线：无 legacy_redline 直接 ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "origin", tamper="origin")
        errors, _, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(ledger),
            legacy_origin=str(legacy))
        check(any("B 类来源" in e for e in errors),
              "B 类来源 D 文件被改：来源哈希不匹配则 ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "future")
        data = json.loads(ledger.read_text(encoding="utf-8"))
        data["migration_batch"] = "phase5-20990101"
        for item in data["entries"]:
            item["migration_batch"] = "phase5-20990101"
        ledger.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8", newline="")
        errors, _, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(ledger),
            legacy_origin=str(legacy))
        check(any("不支持的迁移批次" in e for e in errors),
              "未来迁移批次：不能复用历史例外")

        # manage create must reject a new long redline before writing.
        create_book = base / "create-book"
        (create_book / "cases" / "_drafts").mkdir(parents=True)
        (create_book / "00_index.md").write_text(
            model.render_index([], "test", "无"), encoding="utf-8", newline="")
        (create_book / "cases" / "_drafts" / "README.md").write_text(
            "# _drafts/\n\n当前草稿数：0\n", encoding="utf-8", newline="")
        source = base / "new-source.md"
        source.write_text(
            "# 新形状\n\n"
            "**信号**：自测信号。\n\n"
            "**事故**：自测事故。\n\n"
            "**根因**：自测根因。\n\n"
            "**红线**：" + "长" * 31 + "\n\n"
            "*变体*：无\n",
            encoding="utf-8", newline="")
        try:
            manage_casebook.create_case(
                str(create_book), str(source), "execution_failure", "global", None,
                "low", None, None, None, None, None, True, True)
            raise AssertionError("新建超长红线未被拒绝")
        except manage_casebook.CasebookError as error:
            check("红线必须≤30" in str(error), "manage create 拒绝新建超长红线")
        check(not list((create_book / "cases").glob("C-*.md")),
              "新建超长红线拒绝后无案例文件")

        legacy_source = base / "new-legacy.md"
        legacy_source.write_text(
            "# 新形状\n"
            "> legacy_redline：true\n\n"
            "**信号**：自测信号。\n\n"
            "**事故**：自测事故。\n\n"
            "**根因**：自测根因。\n\n"
            "**红线**：先验证再宣称\n\n"
            "*变体*：无\n",
            encoding="utf-8", newline="")
        try:
            manage_casebook.create_case(
                str(create_book), str(legacy_source), "execution_failure", "global", None,
                "low", None, None, None, None, None, True, True)
            raise AssertionError("新建 legacy_redline 未被拒绝")
        except manage_casebook.CasebookError:
            check(True, "manage create 拒绝新建案例设置 legacy_redline")
        check(not list((create_book / "cases").glob("C-*.md")),
              "新建 legacy_redline 拒绝后无案例文件")

        # Switch preflight gate: pending must ERROR, approved+hashes must pass.
        def gate_approval(ledger):
            return {
                "redline_exceptions_path": str(ledger),
                "redline_exceptions_sha256": model.sha256_file(str(ledger)),
            }

        def gate(book, ledger, legacy, approval=None):
            return switch_casebook.verify_redline_exceptions(
                str(legacy), str(book), approval or gate_approval(ledger))

        def rewrite_ledger(ledger, data):
            ledger.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8", newline="")

        book, ledger, legacy, protocol = build_fixture(base / "gate-pending")
        data = json.loads(ledger.read_text(encoding="utf-8"))
        data["status"] = "approved"
        for item in data["entries"]:
            item["approved_by"] = None
            item["approved_at"] = None
        rewrite_ledger(ledger, data)
        errors, warnings, _ = check_casebook.run_checks(
            str(book), "auto", [str(protocol)], exceptions_path=str(ledger),
            legacy_origin=str(legacy))
        check(not errors and any("待产品负责人批准" in w for w in warnings),
              "待审批台账：staging 检查只 WARN")
        try:
            gate(book, ledger, legacy)
            raise AssertionError("待审批台账未阻止切换")
        except switch_casebook.SwitchError as error:
            check("未审批" in str(error), "待审批台账：切换 preflight ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "gate-approved")
        check(gate(book, ledger, legacy) == 2,
              "全部审批且哈希匹配：切换 preflight 通过 2 条")

        book, ledger, legacy, protocol = build_fixture(base / "gate-case-hash")
        a_path = book / "cases" / "C-001_历史长红线.md"
        a_path.write_text(a_path.read_text(encoding="utf-8") + "\n",
                          encoding="utf-8", newline="")
        try:
            gate(book, ledger, legacy)
            raise AssertionError("案例哈希变化未阻止切换")
        except switch_casebook.SwitchError as error:
            check("案例文件哈希" in str(error), "已审批但案例哈希变化：preflight ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "gate-origin-hash")
        origin = legacy / "cases" / "C-001_旧案.md"
        origin.write_text(origin.read_text(encoding="utf-8") + "\n",
                          encoding="utf-8", newline="")
        try:
            gate(book, ledger, legacy)
            raise AssertionError("来源哈希变化未阻止切换")
        except switch_casebook.SwitchError as error:
            check("A 类来源" in str(error), "已审批但来源哈希变化：preflight ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "gate-missing-approval")
        data = json.loads(ledger.read_text(encoding="utf-8"))
        del data["entries"][0]["approved_by"]
        rewrite_ledger(ledger, data)
        try:
            gate(book, ledger, legacy)
            raise AssertionError("缺失审批字段未阻止切换")
        except switch_casebook.SwitchError as error:
            check("approved_by" in str(error), "审批字段缺失：preflight ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "gate-bad-time")
        data = json.loads(ledger.read_text(encoding="utf-8"))
        data["entries"][0]["approved_at"] = "not-a-date"
        rewrite_ledger(ledger, data)
        try:
            gate(book, ledger, legacy)
            raise AssertionError("审批时间格式错误未阻止切换")
        except switch_casebook.SwitchError as error:
            check("approved_at" in str(error), "审批时间格式错误：preflight ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "gate-future-batch")
        data = json.loads(ledger.read_text(encoding="utf-8"))
        data["migration_batch"] = "phase5-20990101"
        for item in data["entries"]:
            item["migration_batch"] = "phase5-20990101"
        rewrite_ledger(ledger, data)
        try:
            gate(book, ledger, legacy)
            raise AssertionError("未来批次未阻止切换")
        except switch_casebook.SwitchError as error:
            check("不支持的迁移批次" in str(error), "未来批次复用旧审批：preflight ERROR")

        book, ledger, legacy, protocol = build_fixture(base / "gate-ledger-hash")
        approval = gate_approval(ledger)
        data = json.loads(ledger.read_text(encoding="utf-8"))
        data["entries"][0]["reason"] += " changed"
        rewrite_ledger(ledger, data)
        try:
            gate(book, ledger, legacy, approval)
            raise AssertionError("台账文件哈希变化未阻止切换")
        except switch_casebook.SwitchError as error:
            check("文件哈希" in str(error), "台账文件哈希不匹配：preflight ERROR")

    print("RESULT: {} PASS".format(passed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
