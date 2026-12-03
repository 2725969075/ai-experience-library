#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 6 / P5 可信度、修正、隔离与回滚回归。"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys
import tempfile
from unittest import mock

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import casebook_model as model
import experience_quality as quality
import recall_hook
import sediment_hook
import test_p3_usage as p3
import usage_feedback as usage

DEFAULT_TEST_ROOT = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
DEFAULT_REAL = os.path.join(os.path.dirname(os.path.dirname(HERE)), ".ai-casebook")
P5_ROOT = os.path.join(DEFAULT_TEST_ROOT, "phase6-p5-20261126")
ENV_KEYS = (
    "AI_EXP_LIB_USAGE_CONFIG", "AI_EXP_LIB_QUALITY_CONFIG",
    "AI_EXP_LIB_TEST_ROOT", "AI_EXP_LIB_REAL_CASEBOOK", "AI_EXP_LIB_CASEBOOK",
)


def write_json(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def file_hash(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def add_case(book, case_id, name, signal, root_cause="把未验证状态当成成功。"):
    now = model.now_iso_us()
    meta = {
        "schema": "2", "id": case_id, "name": name, "scope": "global",
        "project": "null", "status": "provisional", "confidence": "low",
        "source": "execution_failure", "created_at": now, "updated_at": now,
        "hit_count": "0", "tags": signal, "related": "null", "playbook": "null",
    }
    text = model.insert_metadata(
        "# {} {}\n\n**信号**：{}\n\n**事故**：P5 隔离夹具。\n\n"
        "**根因**：{}\n\n**红线**：先验证再宣称。\n\n"
        "**检查**：真实执行并解析结果。\n\n*变体*：无\n".format(
            case_id, name, signal, root_cause), meta)
    path = os.path.join(book, "cases", "{}_{}.md".format(case_id, name))
    model.write_text(path, text)
    index_path = os.path.join(book, "00_index.md")
    index = model.parse_index_file(index_path)
    case = model.parse_case_file(path)
    case["file"] = os.path.basename(path)
    index["rows"].append(model.index_row_from_case(case))
    model.write_text(index_path, model.render_index(index["rows"], "p5-fixture", "无"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-root", default=P5_ROOT)
    parser.add_argument("--real", default=DEFAULT_REAL)
    args = parser.parse_args()
    test_root = os.path.abspath(os.path.expanduser(args.test_root))
    real = os.path.abspath(os.path.expanduser(args.real))
    if not usage.inside(test_root, DEFAULT_TEST_ROOT):
        print("FAIL P5 测试根必须位于 ~/.ai-casebook-test 下")
        return 1
    runs = os.path.join(test_root, "runs")
    os.makedirs(runs, exist_ok=True)
    run_id = datetime.datetime.now().strftime("run-%Y%m%d-%H%M%S-%f")
    base = tempfile.mkdtemp(prefix=run_id + "-", dir=runs)
    book = os.path.join(base, "book")
    logs = os.path.join(base, "logs")
    store = os.path.join(base, "quality-store")
    usage_path = os.path.join(base, "usage.json")
    quality_path = os.path.join(base, "quality.json")
    usage_config = {"enabled": True, "mode": "test", "log_root": logs,
                    "test_root": DEFAULT_TEST_ROOT, "max_per_session": 2}
    quality_config = {"enabled": True, "mode": "test", "store_root": store,
                      "test_root": DEFAULT_TEST_ROOT, "casebook_writes": True,
                      "usage_config": usage_path, "casebook": book}
    write_json(usage_path, usage_config)
    write_json(quality_path, quality_config)
    p3.write_book(book)
    add_case(book, "C-003", "部分有效步骤", "部分有效步骤需要保留条件")
    add_case(book, "C-004", "反复无效方法", "反复无效方法需要失效评估")
    add_case(book, "C-006", "冲突旧方法", "冲突旧方法保留原始证据")
    add_case(book, "C-007", "环境变化范围", "环境变化后需要新的适用范围")
    add_case(book, "C-008", "修正事务失败", "修正事务失败必须完整回滚")
    add_case(book, "C-009", "只有自述有效", "只有自述有效不能提升可信度")
    passed = 0
    results = []

    def check(condition, label, detail=""):
        nonlocal passed
        item = {"test": label, "ok": bool(condition), "detail": detail}
        results.append(item)
        if condition:
            passed += 1
            print("PASS " + label)
        else:
            print("FAIL " + label + ((" :: " + detail) if detail else ""))

    def expect_error(label, function, code=None):
        try:
            function()
        except (quality.QualityError, usage.UsageError) as error:
            check(error.code == code if code else True, label,
                  "{}: {}".format(error.code, error))
            return error
        check(False, label, "未拒绝")
        return None

    def feedback(case_id, session, outcome, environment=None, evidence=None,
                 partition=None, project=None, device_key=None, needs_review=False):
        adopted = outcome in ("effective", "partially_effective", "ineffective")
        applicability = "not_applicable" if outcome == "not_applicable" else "applicable"
        evidence_text = evidence or ("{} 会话完成真实执行并记录结果。".format(outcome))
        evidence_ref = hashlib.sha256(
            "{}|{}|{}".format(session, outcome, evidence_text).encode("utf-8")).hexdigest()
        return usage.record(
            book, case_id, session, logs, retrieved=True, detail_read=True,
            applicability=applicability, adopted=adopted,
            action_changed=True if adopted else False, outcome=outcome,
            evidence=evidence_text, evidence_ref=evidence_ref if adopted else None,
            needs_review=needs_review, finalized=True, environment_key=environment,
            partition=partition, project=project, device_key=device_key,
            config=usage_config)

    def context(case_id):
        return quality.case_context(book, case_id)

    def summary(case_id, **kwargs):
        return quality.summarize(context(case_id), quality_config, **kwargs)

    def assessment(case_id, decision, **overrides):
        data = {
            "schema": quality.ASSESSMENT_SCHEMA, "case_id": case_id,
            "base_case_sha256": context(case_id)["case_sha256"],
            "decision": decision, "reason": "根据真实反馈比较根因和适用条件后修正。",
            "applicability": "clear", "verification_status": "model_assessed",
            "adds_value": True, "conditions": [], "validated_steps": [],
            "unresolved": [], "missing_checks": [], "evidence_usage_ids": [],
            "related_case_id": None, "conflict": None, "environment_change": None,
        }
        data.update(overrides)
        path = os.path.join(base, "{}-{}.json".format(case_id, uuid_name()))
        write_json(path, data)
        return path

    def uuid_name():
        return datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")

    old_env = {key: os.environ.get(key) for key in ENV_KEYS}
    os.environ["AI_EXP_LIB_USAGE_CONFIG"] = usage_path
    os.environ["AI_EXP_LIB_QUALITY_CONFIG"] = quality_path
    os.environ["AI_EXP_LIB_TEST_ROOT"] = DEFAULT_TEST_ROOT
    os.environ["AI_EXP_LIB_REAL_CASEBOOK"] = real
    os.environ.pop("AI_EXP_LIB_CASEBOOK", None)
    has_real = os.path.isdir(real) and os.path.isfile(os.path.join(real, "00_index.md"))
    real_before = p3.tree_entries(real) if has_real else {}
    if not has_real:
        print("SKIP 真实库只读检查：skill 同级未找到 .ai-casebook（{}）；无真实库环境属正常".format(real))
    original_ids = ("C-001", "C-003", "C-004", "C-006", "C-007", "C-008")
    original_hashes = {case_id: file_hash(context(case_id)["path"]) for case_id in original_ids}
    original_texts = {case_id: open(context(case_id)["path"], encoding="utf-8").read()
                      for case_id in original_ids}
    original_protected = {case_id: model.protected_hash(context(case_id)["case"])
                          for case_id in original_ids}
    original_index_hash = file_hash(context("C-001")["index_path"])
    try:
        first = feedback("C-001", "p5-effective-a", "effective", "win-py39")
        feedback("C-001", "p5-effective-a", "effective", "win-py39",
                 evidence="同一会话补充复验，仍只能算一个会话证据。")
        single = summary("C-001")["confidence"]
        check(single["effective_sessions"] == 1 and single["independent_effective"] == 1
              and single["confidence_state"] == "verified_effective",
              "1/2 同会话重复反馈只算一次有效验证")
        feedback("C-001", "p5-effective-b", "effective", "win-py310")
        repeated = summary("C-001")["confidence"]
        check(repeated["independent_effective"] == 2
              and repeated["confidence_state"] == "repeatedly_verified_effective",
              "1 多次独立 effective 提升可信度")
        feedback("C-001", "p5-effective-c", "effective", "win-py39")
        same_env = summary("C-001")["confidence"]
        check(same_env["effective_sessions"] == 3 and same_env["independent_effective"] == 2
              and same_env["same_environment_repeats"] >= 1,
              "1/4 同环境重复结果不盲算完全独立证据", json.dumps(same_env, ensure_ascii=False))
        before_unknown = summary("C-001")["confidence"]
        feedback("C-001", "p5-unknown", "unknown", "win-py311")
        after_unknown = summary("C-001")["confidence"]
        check(after_unknown["independent_effective"] == before_unknown["independent_effective"]
              and after_unknown["confidence_state"] == before_unknown["confidence_state"],
              "3 unknown 不提升可信度")
        feedback("C-001", "p5-not-applicable", "not_applicable")
        after_na = summary("C-001")["confidence"]
        check(after_na["ineffective_sessions"] == 0
              and after_na["confidence_state"] == "repeatedly_verified_effective",
              "4 not_applicable 不误判为 ineffective")
        usage.record(book, "C-009", "p5-self-report", logs, retrieved=True,
                     detail_read=True, applicability="applicable", adopted=True,
                     action_changed=True, outcome="effective",
                     evidence="模型声明有效，但没有附实际证据摘要引用。",
                     finalized=True, environment_key="win-py39", config=usage_config)
        self_report = summary("C-009")["confidence"]
        check(self_report["confidence_state"] == "unverified"
              and self_report["reported_effective_sessions"] == 1
              and self_report["verified_effective_sessions"] == 0,
              "P5 模型自述有效不代替真实验证证据")

        partial = feedback("C-003", "p5-partial", "partially_effective", "linux-py39",
                           evidence="旧步骤在 Linux 有效，但 Windows 下缺少编码检查。")
        observed = quality.observe(context("C-003"), quality_config)
        check(observed["observation_written"] is True
              and quality.observe(context("C-003"), quality_config)["observation_written"] is False,
              "5 自动观察幂等且不重复计数")
        partial_path = assessment(
            "C-003", "supplement", evidence_usage_ids=[partial["usage_id"]],
            applicability="changed", conditions=["仅在显式 UTF-8 编码环境直接执行"],
            validated_steps=["先运行旧步骤确认主流程"], unresolved=["Windows 默认编码仍可能失败"],
            missing_checks=["补充非 ASCII 输入的反向验证"])
        applied = quality.apply_assessment(context("C-003"),
                                           quality.load_assessment(partial_path), quality_config)
        check(applied["ok"] and applied["application"] == "evaluation_only"
              and file_hash(context("C-003")["path"]) == original_hashes["C-003"],
              "5 部分有效补充不覆盖原始案例正文")
        supplemented = summary("C-003")
        check(supplemented["conditions"] == ["仅在显式 UTF-8 编码环境直接执行"]
              and supplemented["validated_steps"] and supplemented["missing_checks"],
              "5 补充保留有效条件、步骤与缺失检查")

        failure_one = feedback("C-004", "p5-fail-a", "ineffective", "win-py39",
                               evidence="相同前提下方法未解决问题，保留失败输出。")
        one_failure = summary("C-004")
        check(one_failure["confidence"]["confidence_state"] == "ineffective_evidence"
              and os.path.isfile(context("C-004")["path"])
              and context("C-004")["case"]["status"] == "provisional",
              "6 单次 ineffective 不删除或废弃旧经验")
        expect_error("6 单次无效不能直接标记失效", lambda: quality.apply_assessment(
            context("C-004"), quality.load_assessment(assessment(
                "C-004", "mark_superseded", evidence_usage_ids=[failure_one["usage_id"]])),
            quality_config), "insufficient_independent_failure")
        feedback("C-004", "p5-fail-same-env", "ineffective", "win-py39",
                 evidence="相同环境中另一会话复现，仍不算新的独立环境。")
        same_env_failure = summary("C-004")["confidence"]
        check(same_env_failure["ineffective_sessions"] == 2
              and same_env_failure["independent_ineffective"] == 1,
              "7 同环境重复无效不满足独立失效条件")
        feedback("C-004", "p5-fail-b", "ineffective", "linux-py39",
                 evidence="更换独立环境后方法仍无效。")
        repeated_failure = summary("C-004")["confidence"]
        check(repeated_failure["independent_ineffective"] == 2
              and repeated_failure["confidence_state"] == "repeatedly_ineffective",
              "7 多次独立 ineffective 触发失效评估")
        supersede_path = assessment(
            "C-004", "mark_superseded", evidence_usage_ids=[failure_one["usage_id"]],
            reason="两个独立环境均复现无效，且没有有效证据，语义根因仍相同。")
        superseded = quality.apply_assessment(context("C-004"),
                                              quality.load_assessment(supersede_path), quality_config)
        check(superseded["application"] == "test_casebook"
              and superseded["suggested_status"] == "superseded"
              and context("C-004")["case"]["status"] == "superseded"
              and os.path.isfile(os.path.join(store, ".casebook.lock")),
              "7/11 明确失效后案例与索引同步 superseded 且使用库级锁")
        index_row = next(item for item in context("C-004")["index"]["rows"]
                         if item["id"] == "C-004")
        check(index_row["status"] == "superseded"
              and model.protected_hash(context("C-004")["case"]) == original_protected["C-004"],
              "11 索引状态与案例版本一致且正文受保护")
        revision_id = superseded["revision_id"]
        records_path = os.path.join(store, "global", context("C-004")["casebook_key"],
                                    "C-004.jsonl")
        revision = next(item for item in quality.read_records(records_path)
                        if item.get("revision_id") == revision_id)
        check(revision["snapshot"]["case_before"] == original_texts["C-004"]
              and revision["before_version"]["case_sha256"] == original_hashes["C-004"]
              and revision["after_version"]["case_sha256"] == context("C-004")["case_sha256"],
              "13 修正保留原始快照与前后版本")
        rolled_back = quality.rollback_revision(context("C-004"), revision_id,
                                                quality_config, reason="验证回滚恢复原始状态")
        check(rolled_back["ok"] and context("C-004")["case"]["status"] == "provisional"
              and file_hash(context("C-004")["path"]) == original_hashes["C-004"]
              and file_hash(context("C-004")["index_path"]) == original_index_hash,
              "10/13 修正失败或回滚可恢复原始经验与索引")
        check(any(item.get("record_type") == "rollback"
                  and item.get("rollback_of") == revision_id
                  for item in quality.read_records(records_path)),
              "13 回滚历史保留且不删除修正记录")

        feedback("C-003", "p5-conflict-new", "effective", "linux-py39")
        conflict_path = assessment(
            "C-003", "record_conflict", related_case_id="C-006",
            evidence_usage_ids=[partial["usage_id"]],
            conflict={"status": "unresolved",
                      "comparison": "两者根因表述冲突，现有证据不足以区分适用范围。"})
        quality.apply_assessment(context("C-003"), quality.load_assessment(conflict_path),
                                 quality_config)
        conflicted = summary("C-003")
        check(conflicted["contradictions"]
              and conflicted["contradictions"][0]["status"] == "unresolved"
              and conflicted["related_case_sha256"] == original_hashes["C-006"]
              and file_hash(context("C-003")["path"]) == original_hashes["C-003"]
              and file_hash(context("C-006")["path"]) == original_hashes["C-006"],
              "8 新旧矛盾保留双方原始内容与未决状态")
        cross_scope = assessment(
            "C-003", "record_conflict", related_case_id="C-002",
            evidence_usage_ids=[partial["usage_id"]],
            conflict={"status": "unresolved", "comparison": "跨作用域关联必须被拒绝。"})
        expect_error("12 矛盾关联不得跨 Global/Project 作用域", lambda: quality.apply_assessment(
            context("C-003"), quality.load_assessment(cross_scope), quality_config),
            "scope_mismatch")

        env_partial = feedback("C-007", "p5-env", "partially_effective", "win11-py312",
                               evidence="新环境主流程有效，但旧参数已不适用。")
        env_path = assessment(
            "C-007", "supplement", evidence_usage_ids=[env_partial["usage_id"]],
            applicability="changed", conditions=["Python 3.12 且 Windows 11"],
            environment_change={"from": "Python 3.9", "to": "Python 3.12",
                                "impact": "旧参数不再适用，需要新检查步骤。"})
        quality.apply_assessment(context("C-007"), quality.load_assessment(env_path), quality_config)
        env_summary = summary("C-007")
        check(env_summary["environment_change"]["to"] == "Python 3.12"
              and env_summary["conditions"] == ["Python 3.12 且 Windows 11"],
              "9 环境变化形成新的适用范围")

        rollback_a = feedback("C-008", "p5-rollback-a", "ineffective", "win-py39")
        rollback_b = feedback("C-008", "p5-rollback-b", "ineffective", "linux-py39")
        before_case = file_hash(context("C-008")["path"])
        before_index = file_hash(context("C-008")["index_path"])
        fail_path = assessment("C-008", "mark_superseded",
                               evidence_usage_ids=[rollback_a["usage_id"], rollback_b["usage_id"]])
        original_atomic = quality._atomic_write
        calls = {"count": 0}

        def fail_second(path, data):
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("simulated index write failure")
            return original_atomic(path, data)

        with mock.patch.object(quality, "_atomic_write", side_effect=fail_second):
            expect_error("10 修正写入失败返回错误", lambda: quality.apply_assessment(
                context("C-008"), quality.load_assessment(fail_path), quality_config),
                "quality_write_failed")
        check(file_hash(context("C-008")["path"]) == before_case
              and file_hash(context("C-008")["index_path"]) == before_index
              and summary("C-008")["current_revision_id"] is None,
              "10 修正失败回滚案例、索引与修正记录")

        project_feedback = feedback("C-002", "p5-project", "effective", "project-env",
                                    partition="project", project="demo")
        device_a = feedback("C-001", "p5-device-a", "effective", "device-env",
                            partition="device-local", device_key="raw-device-A")
        device_b = feedback("C-001", "p5-device-b", "effective", "device-env",
                            partition="device-local", device_key="raw-device-B")
        global_summary = summary("C-001")
        project_summary = summary("C-002", partition="project", project="demo")
        device_summary_a = summary("C-001", partition="device-local", device_key="raw-device-A")
        device_summary_b = summary("C-001", partition="device-local", device_key="raw-device-B")
        check(global_summary["confidence"]["effective_sessions"] == 3
              and project_summary["confidence"]["effective_sessions"] == 1
              and device_summary_a["confidence"]["effective_sessions"] == 1
              and device_summary_b["confidence"]["effective_sessions"] == 1,
              "12 Global / Project / Device-local 证据隔离")
        sensitive_text = ""
        for sensitive_root in (logs, store):
            for dirpath, _dirnames, filenames in os.walk(sensitive_root):
                for name in filenames:
                    with open(os.path.join(dirpath, name), encoding="utf-8",
                              errors="ignore") as handle:
                        sensitive_text += handle.read()
        check("raw-device-A" not in sensitive_text and "raw-device-B" not in sensitive_text
              and "win-py39" not in sensitive_text and "demo" not in sensitive_text,
              "12 设备键、环境键和项目名不明文持久化")
        unsafe = assessment("C-003", "none", evidence_usage_ids=[partial["usage_id"]],
                            conditions=[os.path.join(base, "private.txt")])
        expect_error("12 修正内容含绝对路径被拒绝", lambda: quality.apply_assessment(
            context("C-003"), quality.load_assessment(unsafe), quality_config), "privacy_blocked")

        pending = quality.pending_cases(book, quality_config)
        check(any(item["case_id"] == "C-008" for item in pending),
              "P5 已结束反馈可自动进入语义评估待办")
        stop_state = os.path.join(base, "quality-stop-state")
        stop_payload = {"session_id": "p5-quality-stop", "cwd": base,
                        "stop_hook_active": False,
                        "last_assistant_message": "已完成本轮修复并验证：真实运行了测试，记录退出码和结果，检查原始经验未被覆盖；现在需要按事实完成经验质量评估，不能把模型声明当成实际证据，也不能按反馈数量直接改写历史经验。"}
        quality_block = sediment_hook.handle(stop_payload, stop_state,
                                              {"enabled": False, "casebook": ""})
        check(bool(quality_block) and "经验质量修正" in quality_block.get("reason", ""),
              "P2 Stop 自动观察并提醒语义评估")
        check(sediment_hook.handle(dict(stop_payload, stop_hook_active=True),
                                   stop_state, {"enabled": False, "casebook": ""}) is None,
              "P5 Stop 提醒同样防循环")
        state_dir = os.path.join(base, "recall-state")
        output = recall_hook.handle(
            {"session_id": "p5-new-session", "cwd": base,
             "prompt": "帮我排查部分有效步骤需要保留条件"}, state_dir,
            {"casebook": book, "top_n": 3, "cooldown_minutes": 0})
        notice = output["hookSpecificOutput"]["additionalContext"] if output else ""
        check("P5 可信度" in notice and "仅在显式 UTF-8 编码环境直接执行" in notice,
              "14 新会话召回修正后的条件与可信度")

        if has_real:
            production_store = os.path.join(tempfile.gettempdir(), "p5-production-store-{}".format(uuid_name()))
            production_logs = os.path.join(tempfile.gettempdir(), "p5-production-logs-{}".format(uuid_name()))
            production_usage_path = os.path.join(base, "production-usage.json")
            production_quality_path = os.path.join(base, "production-quality.json")
            production_usage = {"enabled": True, "mode": "production", "log_root": production_logs,
                                "allowed_production_roots": [production_logs]}
            production_quality = {"enabled": True, "mode": "production",
                                  "store_root": production_store,
                                  "allowed_production_stores": [production_store],
                                  "casebook_writes": False, "usage_config": production_usage_path}
            write_json(production_usage_path, production_usage)
            write_json(production_quality_path, production_quality)
            real_context = quality.case_context(real, "C-029")
            for session, environment in (("p5-real-a", "win-py39"), ("p5-real-b", "linux-py39")):
                usage.record(real, "C-029", session, production_logs, retrieved=True,
                             detail_read=True, applicability="applicable", adopted=True,
                             action_changed=True, outcome="ineffective",
                             evidence="受控验证：该方法在独立环境未解决目标问题。",
                             evidence_ref=hashlib.sha256(
                                 "{}|ineffective|controlled".format(session).encode("utf-8")).hexdigest(),
                             finalized=True, environment_key=environment,
                             config=production_usage)
            production_assessment = {
                "schema": quality.ASSESSMENT_SCHEMA, "case_id": "C-029",
                "base_case_sha256": real_context["case_sha256"],
                "decision": "mark_superseded", "reason": "受控测试验证生产只评估不改写。",
                "applicability": "clear", "verification_status": "model_assessed",
                "adds_value": False, "conditions": [], "validated_steps": [],
                "unresolved": [], "missing_checks": [],
                "evidence_usage_ids": [item["usage_id"] for item in usage.show(
                    production_logs, config=production_usage)["records"]],
            }
            production_input = os.path.join(base, "production-assessment.json")
            write_json(production_input, production_assessment)
            production_result = quality.apply_assessment(
                real_context, quality.load_assessment(production_input), production_quality)
            check(production_result["application"] == "evaluation_only"
                  and real_context["case"]["status"] != "superseded",
                  "9 生产 Legacy 修正保持安全待启用")
            expect_error("9 生产存储不得进入真实案例库", lambda: quality.resolve_store(
                dict(production_quality, store_root=real,
                     allowed_production_stores=[real]), real), "protected_casebook")
            expect_error("9 生产配置不得开启案例写入", lambda: quality.resolve_store(
                dict(production_quality, casebook_writes=True), real),
                "production_casebook_write_forbidden")

        check(p3.tree_entries(real) == real_before if has_real else True,
              "8/9/12 真实 Legacy 案例库全过程逐文件一致")
        check(all(file_hash(context(case_id)["path"]) == original_hashes[case_id]
                  for case_id in original_hashes),
              "13 未被状态迁移的原始经验逐字节保留")
    finally:
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        summary_data = {"run_id": run_id, "passed": passed,
                        "failed": len(results) - passed, "results": results}
        write_json(os.path.join(base, "results.json"), summary_data)
        for temp_root in (locals().get("production_store"), locals().get("production_logs")):
            if temp_root and os.path.isdir(temp_root):
                shutil.rmtree(temp_root)
    print("\nRESULT: {} PASS, {} FAIL".format(passed, len(results) - passed))
    print("EVIDENCE_DIR " + base)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
