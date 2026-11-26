#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 6 / P3 使用反馈隔离回归。"""
import argparse
import datetime
import hashlib
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import casebook_model as model
import recall_hook
import sediment_hook
import usage_feedback as usage

DEFAULT_TEST_ROOT = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
DEFAULT_REAL = os.path.join(os.path.dirname(os.path.dirname(HERE)), ".ai-casebook")
P3_ROOT = os.path.join(DEFAULT_TEST_ROOT, "phase6-p3-20261126")
BASELINE = os.path.join(P3_ROOT, "evidence", "real-casebook.before.json")


def write_book(root):
    os.makedirs(os.path.join(root, "cases", "_drafts"))
    os.makedirs(os.path.join(root, "archive"))
    model.write_text(os.path.join(root, "cases", "_drafts", "README.md"),
                     "# _drafts/\n\n当前草稿数：0\n")
    now = model.now_iso_us()
    rows = []
    specs = [
        ("C-001", "环境检测假阳性", "探测显示成功但运行时不可用", "global", None),
        ("C-002", "项目专属验证", "项目内校验必须使用独立证据", "project", "demo"),
    ]
    for case_id, name, signal, scope, project in specs:
        meta = {
            "schema": "2", "id": case_id, "name": name, "scope": scope,
            "project": project or "null", "status": "provisional",
            "confidence": "low", "source": "execution_failure",
            "created_at": now, "updated_at": now, "hit_count": "0",
            "tags": signal, "related": "null", "playbook": "null",
        }
        text = model.insert_metadata(
            "# {} {}\n\n**信号**：{}\n\n**事故**：P3 隔离夹具。\n\n"
            "**根因**：把未验证状态当成成功。\n\n**红线**：先验证再宣称。\n\n"
            "**检查**：真实执行并解析结果。\n\n*变体*：无\n".format(
                case_id, name, signal), meta)
        path = os.path.join(root, "cases", "{}_{}.md".format(case_id, name))
        model.write_text(path, text)
        case = model.parse_case_file(path)
        case["file"] = os.path.basename(path)
        rows.append(model.index_row_from_case(case))
    model.write_text(os.path.join(root, "00_index.md"),
                     model.render_index(rows, "p3-fixture", "无"))


def tree_entries(root):
    entries = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            with open(path, "rb") as handle:
                raw = handle.read()
            entries.append({
                "path": os.path.relpath(path, root).replace(os.sep, "/"),
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            })
    return sorted(entries, key=lambda item: item["path"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-root", default=P3_ROOT)
    parser.add_argument("--real", default=DEFAULT_REAL)
    args = parser.parse_args()
    test_root = os.path.abspath(os.path.expanduser(args.test_root))
    real = os.path.abspath(os.path.expanduser(args.real))
    if not usage.inside(test_root, DEFAULT_TEST_ROOT):
        print("FAIL P3 测试根必须位于 ~/.ai-casebook-test 下")
        return 1
    runs = os.path.join(test_root, "runs")
    os.makedirs(runs, exist_ok=True)
    run_id = datetime.datetime.now().strftime("run-%Y%m%d-%H%M%S-%f")
    base = tempfile.mkdtemp(prefix=run_id + "-", dir=runs)
    book = os.path.join(base, "book")
    logs = os.path.join(base, "logs")
    write_book(book)
    config_path = os.path.join(base, "usage.json")
    config = {
        "enabled": True,
        "log_root": logs,
        "test_root": DEFAULT_TEST_ROOT,
        "max_per_session": 2,
    }
    with open(config_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(config, handle, ensure_ascii=False, indent=2)
    old_env = {key: os.environ.get(key) for key in (
        "AI_DEV_GATE_USAGE_CONFIG", "AI_DEV_GATE_QUALITY_CONFIG", "AI_DEV_GATE_TEST_ROOT",
        "AI_DEV_GATE_REAL_CASEBOOK", "AI_DEV_GATE_CASEBOOK")}
    os.environ["AI_DEV_GATE_USAGE_CONFIG"] = config_path
    os.environ["AI_DEV_GATE_QUALITY_CONFIG"] = os.path.join(base, "missing-quality.json")
    os.environ["AI_DEV_GATE_TEST_ROOT"] = DEFAULT_TEST_ROOT
    os.environ["AI_DEV_GATE_REAL_CASEBOOK"] = real
    os.environ.pop("AI_DEV_GATE_CASEBOOK", None)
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

    def expect_error(label, function):
        try:
            function()
        except usage.UsageError as error:
            check(True, label, str(error))
        else:
            check(False, label, "未拒绝")

    def latest(session_id):
        return {item["case_id"]: item for item in usage.show(logs, session_id)["records"]}

    try:
        check(os.path.isdir(book) and os.path.isfile(os.path.join(book, "00_index.md")),
              "T0 独立 v2 测试库已建立")

        usage.record_retrieved(book, "C-001", "p3-t1", logs, retrieval_id="t1")
        only_hit = latest("p3-t1")["C-001"]
        check(only_hit["retrieved"] is True and only_hit["detail_read"] is None
              and only_hit["adopted"] is None and only_hit["outcome"] == "unknown",
              "T1 只检索不虚报读取或采用")
        usage.record(book, "C-001", "p3-t1", logs, detail_read=True,
                     applicability="not_applicable", adopted=False,
                     action_changed=False, outcome="not_applicable", finalized=True)
        t1 = latest("p3-t1")["C-001"]
        check(t1["detail_read"] is True and t1["adopted"] is False
              and t1["outcome"] == "not_applicable",
              "T1 读详情但判断不适用不记为采用")

        usage.record_retrieved(book, "C-001", "p3-t2", logs, retrieval_id="t2")
        usage.record(book, "C-001", "p3-t2", logs, detail_read=True)
        after_read = latest("p3-t2")["C-001"]
        check(after_read["detail_read"] is True and after_read["adopted"] is None,
              "T2 读取与采用字段保持分离")
        usage.record(book, "C-001", "p3-t2", logs, applicability="applicable")
        usage.record(book, "C-001", "p3-t2", logs, adopted=True, action_changed=True)
        usage.record(book, "C-001", "p3-t2", logs, outcome="unknown", finalized=True)
        t2 = latest("p3-t2")["C-001"]
        check(t2["retrieved"] is True and t2["detail_read"] is True
              and t2["adopted"] is True and t2["action_changed"] is True
              and t2["outcome"] == "unknown",
              "T2 读取并采用可关联到同一会话和案例")

        usage.record(book, "C-001", "p3-t3", logs, retrieved=True, detail_read=True,
                     applicability="applicable", adopted=True, action_changed=True,
                     outcome="effective", evidence="真实执行探针，退出码0并解析出版本号",
                     finalized=True)
        t3 = latest("p3-t3")["C-001"]
        check(t3["outcome"] == "effective" and bool(t3["evidence"]),
              "T3 有效结果保留必要证据")

        usage.record(book, "C-001", "p3-t4", logs, retrieved=True, detail_read=True,
                     applicability="applicable", adopted=True, action_changed=True,
                     outcome="partially_effective", evidence="方法修好探测，仍需补另一个边界用例",
                     finalized=True)
        check(latest("p3-t4")["C-001"]["outcome"] == "partially_effective",
              "T4 部分有效单独记录")

        usage.record(book, "C-001", "p3-t5", logs, retrieved=True, detail_read=True,
                     applicability="applicable", adopted=True, action_changed=True,
                     outcome="ineffective", evidence="按历史方法执行后原失败仍复现",
                     needs_review=True, finalized=True)
        usage.record(book, "C-002", "p3-t5", logs, retrieved=True, detail_read=True,
                     applicability="not_applicable", adopted=False,
                     action_changed=False, outcome="not_applicable", finalized=True)
        t5 = latest("p3-t5")
        check(t5["C-001"]["outcome"] == "ineffective" and t5["C-001"]["needs_review"] is True
              and t5["C-002"]["outcome"] == "not_applicable",
              "T5 无效与不适用均可记录且不强制成功")

        usage.record(book, "C-001", "p3-t6", logs, retrieved=True, detail_read=True,
                     applicability="applicable", adopted=True, action_changed=True,
                     outcome="unknown", finalized=True)
        check(latest("p3-t6")["C-001"]["outcome"] == "unknown",
              "T6 已采用但未验证保持 unknown")
        unknown_done = sediment_hook.handle(
            {"session_id": "p3-t6", "cwd": base, "stop_hook_active": False,
             "last_assistant_message": "已采用历史方法，但当前任务尚未验证，结果保持未知。"},
            os.path.join(base, "stop-state"), {"enabled": False, "casebook": ""})
        check(unknown_done is None,
              "T6 finalized unknown 不被强迫改判有效")
        before_bad = len(usage.read_events(logs))
        expect_error("T6 种坏：未采用不得记 effective", lambda: usage.record(
            book, "C-001", "p3-t6-bad", logs, outcome="effective",
            evidence="伪造有效", finalized=True))
        expect_error("T6 种坏：有效结果不得无证据", lambda: usage.record(
            book, "C-001", "p3-t6-bad", logs, retrieved=True, detail_read=True,
            applicability="applicable", adopted=True, action_changed=True,
            outcome="effective", finalized=True))
        expect_error("T6 种坏：部分有效不得无行动改变", lambda: usage.record(
            book, "C-001", "p3-t6-bad", logs, retrieved=True, detail_read=True,
            applicability="applicable", adopted=True, action_changed=False,
            outcome="partially_effective", evidence="缺少行动改变", finalized=True))
        check(len(usage.read_events(logs)) == before_bad,
              "T6 非法成功记录被拒绝且不落盘")

        usage.record(book, "C-001", "p3-t7", logs, retrieved=True, detail_read=True,
                     applicability="applicable", adopted=True, action_changed=True,
                     outcome="effective", evidence="案例C-001方法验证有效", finalized=True)
        usage.record(book, "C-002", "p3-t7", logs, retrieved=True, detail_read=True,
                     applicability="applicable", adopted=True, action_changed=True,
                     outcome="ineffective", evidence="案例C-002方法未解决当前问题",
                     needs_review=True, finalized=True)
        t7 = latest("p3-t7")
        check(set(t7) == {"C-001", "C-002"}
              and t7["C-001"]["usage_id"] != t7["C-002"]["usage_id"]
              and t7["C-001"]["outcome"] == "effective"
              and t7["C-002"]["outcome"] == "ineffective",
              "T7 多案例使用不混淆 ID 和结果")

        expect_error("T8 种坏：测试根外日志目录被拒绝", lambda: usage.record(
            book, "C-001", "p3-t8-outside", os.path.join(tempfile.gettempdir(), "p3-outside"),
            retrieved=True))
        expect_error("T8 种坏：项目案例不得写入 global", lambda: usage.record(
            book, "C-002", "p3-t8-project", logs, retrieved=True, partition="global"))
        expect_error("T8 种坏：项目作用域不匹配被拒绝", lambda: usage.record(
            book, "C-002", "p3-t8-project", logs, retrieved=True,
            partition="project", project="other"))
        usage.record(book, "C-002", "p3-t8-project", logs, retrieved=True,
                     partition="project", project="demo")
        project_record = latest("p3-t8-project")["C-002"]
        check(project_record["partition"] == "project" and project_record["project"].startswith("project-"),
              "T8 项目反馈写入独立哈希分区")
        expect_error("T8 种坏：Device-local 缺少设备键被拒绝", lambda: usage.record(
            book, "C-001", "p3-t8-device", logs, retrieved=True, partition="device-local"))
        usage.record(book, "C-001", "p3-t8-device-a", logs, retrieved=True,
                     partition="device-local", device_key="device-secret-A")
        usage.record(book, "C-001", "p3-t8-device-b", logs, retrieved=True,
                     partition="device-local", device_key="device-secret-B")
        device_a = latest("p3-t8-device-a")["C-001"]
        device_b = latest("p3-t8-device-b")["C-001"]
        check(device_a["device"] != device_b["device"],
              "T8 不同设备反馈不越权关联")
        private_path = "C:" + chr(92) + "Users" + chr(92) + "Alice" + chr(92) + "private.txt"
        expect_error("T8 种坏：证据含本机路径被拒绝", lambda: usage.record(
            book, "C-001", "p3-t8-privacy", logs, retrieved=True,
            evidence="证据位于 " + private_path))
        expect_error("T8 种坏：证据含凭据被拒绝", lambda: usage.record(
            book, "C-001", "p3-t8-privacy", logs, retrieved=True,
            evidence="ghp_" + "A" * 30))
        expect_error("T8 种坏：超长证据被拒绝", lambda: usage.record(
            book, "C-001", "p3-t8-privacy", logs, retrieved=True, evidence="证" * 241))

        state_dir = os.path.join(base, "recall-state")
        payload = {"session_id": "p3-t8-hook", "cwd": base,
                   "prompt": "帮我排查环境检测假阳性：探测显示成功但运行时不可用"}
        before_book = tree_entries(book)
        output = recall_hook.handle(payload, state_dir,
                                    {"casebook": book, "cooldown_minutes": 0,
                                     "max_per_session": 3, "top_n": 3})
        check(bool(output) and "使用反馈已启用" in output["hookSpecificOutput"]["additionalContext"],
              "T8 P1 命中后自动写 retrieved 并注入反馈边界")
        hook_record = latest("p3-t8-hook")["C-001"]
        check(hook_record["retrieved"] is True and hook_record["adopted"] is None,
              "T8 P1 自动记录不冒充模型采用")
        stop_payload = {"session_id": "p3-t8-hook", "cwd": base,
                        "stop_hook_active": False,
                        "last_assistant_message": "已完成排查并验证通过：先复现缺失命令误报，再读取历史经验并修复成功分支，四项测试全部通过，直接运行确认缺失项返回非零，现等待按事实完成使用反馈；未验证的结果保持未知，不提前宣称有效。"}
        blocked = sediment_hook.handle(stop_payload, os.path.join(base, "stop-state"),
                                       {"enabled": False, "casebook": ""})
        check(bool(blocked) and blocked.get("decision") == "block"
              and "C-001" in blocked.get("reason", ""),
              "T8 P2 Stop 对已检索未结束反馈注入补记提醒")
        active_payload = dict(stop_payload, stop_hook_active=True)
        check(sediment_hook.handle(active_payload, os.path.join(base, "stop-state"),
                                   {"enabled": False, "casebook": ""}) is None,
              "T8 stop_hook_active 放行防止反馈提醒循环")
        usage.record(book, "C-001", "p3-t8-hook", logs, detail_read=True,
                     applicability="not_applicable", adopted=False,
                     action_changed=False, outcome="not_applicable", finalized=True)
        stop_payload["last_assistant_message"] = "已按事实记录不适用，未采用历史方法；修复与四项验证均已完成，反馈已 finalized，现正常结束任务，不再追加未发生的采用或有效结论。"
        after = sediment_hook.handle(stop_payload, os.path.join(base, "stop-state"),
                                     {"enabled": False, "casebook": ""})
        check(after is None, "T8 finalized 后 Stop 不重复阻断")
        usage.record_retrieved(book, "C-001", "p3-t8-unread", logs, retrieval_id="unread")
        usage.record(book, "C-001", "p3-t8-unread", logs, detail_read=False,
                     outcome="unknown")
        unread_payload = dict(stop_payload, session_id="p3-t8-unread")
        check(sediment_hook.handle(unread_payload, os.path.join(base, "stop-state"),
                                   {"enabled": False, "casebook": ""}) is None,
              "T8 明确未读详情时 Stop 不打扰")
        check(tree_entries(book) == before_book,
              "T8 召回与反馈过程不修改测试案例库")

        all_log_text = ""
        for path in usage.event_files(logs):
            with open(path, encoding="utf-8") as handle:
                all_log_text += handle.read()
        check("p3-t8-hook" in all_log_text and "device-secret-A" not in all_log_text
              and "device-secret-B" not in all_log_text and "Alice" not in all_log_text,
              "T8 日志保留会话关联但不存设备键或用户名")
        check(base not in all_log_text and real not in all_log_text
              and "prompt" not in all_log_text and "query_preview" not in all_log_text,
              "T8 反馈日志不含任务正文或本机绝对路径")
        with open(BASELINE, encoding="utf-8") as handle:
            baseline = json.load(handle)
        current_entries = {item["path"]: item for item in tree_entries(real)}
        baseline_entries = {item["path"]: item for item in baseline["entries"]}
        check(current_entries == baseline_entries,
              "T8 真实库前后逐文件哈希一致")
    finally:
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        summary = {
            "run_id": run_id,
            "passed": passed,
            "failed": len(results) - passed,
            "results": results,
        }
        with open(os.path.join(base, "results.json"), "w", encoding="utf-8", newline="\n") as handle:
            json.dump(summary, handle, ensure_ascii=False, indent=2)
    print("\nRESULT: {} PASS, {} FAIL".format(passed, len(results) - passed))
    print("EVIDENCE_DIR " + base)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
