#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 6 / P4 生产使用反馈与故障保护回归。"""
import argparse
import datetime
import errno
import hashlib
import json
import os
import shutil
import stat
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

import recall_hook
import sediment_hook
import test_p3_usage as p3
import usage_feedback as usage

DEFAULT_TEST_ROOT = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
DEFAULT_REAL = os.path.join(os.path.dirname(os.path.dirname(HERE)), ".ai-casebook")
P4_ROOT = os.path.join(DEFAULT_TEST_ROOT, "phase6-p4-20261126")
ENV_KEYS = (
    "AI_DEV_GATE_USAGE_CONFIG", "AI_DEV_GATE_QUALITY_CONFIG", "AI_DEV_GATE_TEST_ROOT",
    "AI_DEV_GATE_REAL_CASEBOOK", "AI_DEV_GATE_CASEBOOK",
)


def write_config(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def file_hash(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-root", default=P4_ROOT)
    parser.add_argument("--real", default=DEFAULT_REAL)
    args = parser.parse_args()
    test_root = os.path.abspath(os.path.expanduser(args.test_root))
    real = os.path.abspath(os.path.expanduser(args.real))
    if not usage.inside(test_root, DEFAULT_TEST_ROOT):
        print("FAIL P4 测试根必须位于 ~/.ai-casebook-test 下")
        return 1
    runs = os.path.join(test_root, "runs")
    os.makedirs(runs, exist_ok=True)
    run_id = datetime.datetime.now().strftime("run-%Y%m%d-%H%M%S-%f")
    base = tempfile.mkdtemp(prefix=run_id + "-", dir=runs)
    book = os.path.join(base, "book")
    p3.write_book(book)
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
        except usage.UsageError as error:
            ok = error.code == code if code else True
            check(ok, label, "{}: {}".format(error.code, error))
            return error
        check(False, label, "未拒绝")
        return None

    old_env = {key: os.environ.get(key) for key in ENV_KEYS}
    os.environ["AI_DEV_GATE_TEST_ROOT"] = DEFAULT_TEST_ROOT
    os.environ["AI_DEV_GATE_REAL_CASEBOOK"] = real
    os.environ.pop("AI_DEV_GATE_CASEBOOK", None)

    try:
        with tempfile.TemporaryDirectory(prefix="ai-dev-gate-p4-production-") as prod_temp:
            logs = os.path.join(prod_temp, "feedback")
            config = {
                "enabled": True,
                "mode": "production",
                "log_root": logs,
                "allowed_production_roots": [logs],
                "max_per_session": 2,
                "custom_marker": "keep-me",
            }
            config_path = os.path.join(base, "usage.json")
            write_config(config_path, config)
            before_real = p3.tree_entries(real)

            missing_path = os.path.join(base, "missing-usage.json")
            os.environ["AI_DEV_GATE_USAGE_CONFIG"] = missing_path
            os.environ["AI_DEV_GATE_QUALITY_CONFIG"] = os.path.join(base, "missing-quality.json")
            missing_state = os.path.join(base, "state-missing")
            missing_payload = {"session_id": "p4-config-missing", "cwd": base,
                               "prompt": "帮我排查环境检测假阳性：探测显示成功但运行时不可用"}
            missing_output = recall_hook.handle(
                missing_payload, missing_state, {"casebook": book, "top_n": 3})
            check(bool(missing_output), "配置缺失时 P1 仍注入召回且不阻断")
            missing_events = read_jsonl(os.path.join(missing_state, "events.jsonl"))
            check(any(item.get("event") == "usage_skip"
                      and item.get("reason") == "config_missing" for item in missing_events),
                  "配置缺失保留可诊断状态")
            check(not os.path.exists(logs), "配置缺失不会隐式创建或启用日志根")

            invalid_path = os.path.join(base, "invalid-usage.json")
            with open(invalid_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("{not-json")
            os.environ["AI_DEV_GATE_USAGE_CONFIG"] = invalid_path
            invalid_state = os.path.join(base, "state-invalid")
            invalid_output = recall_hook.handle(
                dict(missing_payload, session_id="p4-config-invalid"),
                invalid_state, {"casebook": book, "top_n": 3})
            check(bool(invalid_output), "坏配置时 P1 fail-open 仍可工作")
            invalid_events = read_jsonl(os.path.join(invalid_state, "events.jsonl"))
            check(any(item.get("error_code") == "config_invalid"
                      for item in invalid_events), "坏配置记录 config_invalid 诊断")

            os.environ["AI_DEV_GATE_USAGE_CONFIG"] = config_path
            config_before = open(config_path, "rb").read()
            usage.load_config()
            usage.load_config()
            check(open(config_path, "rb").read() == config_before
                  and json.loads(config_before.decode("utf-8"))["custom_marker"] == "keep-me",
                  "加载默认配置不会覆盖已有用户配置")
            check(usage.assert_log_root(logs, config, casebook=real) == usage.norm(logs),
                  "显式允许的生产日志根通过守卫")
            check(not os.path.exists(logs), "路径校验本身不提前创建日志目录")

            first = usage.record_retrieved(book, "C-001", "p4-normal", logs,
                                           retrieval_id="normal", config=config)
            check(first["ok"] and os.path.isfile(first["log_path"]),
                  "生产日志目录不存在时安全创建并写入")
            shown = usage.show(logs, "p4-normal", config=config)["records"]
            check(len(shown) == 1 and shown[0] == first["record"],
                  "写入成功后 show 可独立读回并复验")
            final = usage.record(
                book, "C-001", "p4-normal", logs, detail_read=True,
                applicability="applicable", adopted=True, action_changed=True,
                outcome="effective", evidence="移除无证据成功分支后，缺失命令返回失败且退出码为1",
                finalized=True, config=config)
            latest = usage.show(logs, "p4-normal", config=config)["records"][0]
            check(final["usage_id"] == first["usage_id"] and latest["outcome"] == "effective"
                  and latest["finalized"] is True,
                  "读取、采用、验证、反馈关联同一 usage_id")

            duplicate = usage.record_retrieved(book, "C-001", "p4-dupe", logs,
                                               retrieval_id="same", config=config)
            duplicate_again = usage.record_retrieved(book, "C-001", "p4-dupe", logs,
                                                     retrieval_id="same", config=config)
            duplicate_events = usage.read_events(logs)
            check(duplicate_again["duplicate"] is True
                  and duplicate_again["event_id"] == duplicate["event_id"]
                  and sum(item.get("event_id") == duplicate["event_id"]
                          for item in duplicate_events) == 1,
                  "重复 retrieved 不产生无意义重复记录")
            fixed_event = "e-p4-fixed-duplicate"
            usage.record(book, "C-001", "p4-dupe", logs, detail_read=True,
                         applicability="not_applicable", adopted=False,
                         action_changed=False, outcome="not_applicable", finalized=True,
                         event_id=fixed_event, config=config)
            fixed_again = usage.record(book, "C-001", "p4-dupe", logs,
                                       event_id=fixed_event, config=config)
            check(fixed_again["duplicate"] is True,
                  "重复人工反馈按 event_id 幂等处理")
            before_unread = len(usage.read_events(logs))
            expect_error("未读取详情不得记录为已采用", lambda: usage.record(
                book, "C-001", "p4-unread-bad", logs, adopted=True, config=config))
            check(len(usage.read_events(logs)) == before_unread,
                  "未读取采用的非法记录不落盘")

            corrupt_root = os.path.join(prod_temp, "corrupt")
            corrupt_path = os.path.join(corrupt_root, "global", "events.jsonl")
            os.makedirs(os.path.dirname(corrupt_path), exist_ok=True)
            with open(corrupt_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("{not-json\n")
            corrupt_before = open(corrupt_path, "rb").read()
            corrupt_config = dict(config, log_root=corrupt_root,
                                  allowed_production_roots=[corrupt_root])
            expect_error("损坏日志返回 log_corrupt", lambda: usage.record_retrieved(
                book, "C-001", "p4-corrupt", corrupt_root, config=corrupt_config),
                "log_corrupt")
            check(open(corrupt_path, "rb").read() == corrupt_before,
                  "损坏日志不会被覆盖或静默修复")

            permission_root = os.path.join(prod_temp, "permission")
            permission_config = dict(config, log_root=permission_root,
                                     allowed_production_roots=[permission_root])
            permission_record = usage.record_retrieved(
                book, "C-001", "p4-permission-a", permission_root,
                config=permission_config)
            permission_path = permission_record["log_path"]
            permission_before = file_hash(permission_path)
            os.chmod(permission_path, stat.S_IREAD)
            try:
                expect_error("只读日志返回 log_write_failed", lambda: usage.record_retrieved(
                    book, "C-001", "p4-permission-b", permission_root,
                    config=permission_config), "log_write_failed")
                check(file_hash(permission_path) == permission_before,
                      "权限不足时已有日志字节不变")
            finally:
                os.chmod(permission_path, stat.S_IREAD | stat.S_IWRITE)

            disk_root = os.path.join(prod_temp, "disk-failure")
            disk_config = dict(config, log_root=disk_root,
                               allowed_production_roots=[disk_root])
            original_fsync = os.fsync
            fsync_calls = {"count": 0}

            def fail_first_fsync(fd):
                fsync_calls["count"] += 1
                if fsync_calls["count"] == 1:
                    raise OSError(errno.ENOSPC, "simulated disk full")
                return original_fsync(fd)

            with mock.patch.object(usage.os, "fsync", side_effect=fail_first_fsync):
                expect_error("磁盘写入失败返回 log_write_failed", lambda: usage.record_retrieved(
                    book, "C-001", "p4-disk-failure", disk_root,
                    config=disk_config), "log_write_failed")
            disk_path = os.path.join(disk_root, "global", "events.jsonl")
            check(os.path.getsize(disk_path) == 0,
                  "写入失败回滚后不残留半条反馈")

            verify_root = os.path.join(prod_temp, "verify-failure")
            verify_config = dict(config, log_root=verify_root,
                                 allowed_production_roots=[verify_root])
            original_read = usage.read_events
            read_calls = {"count": 0}

            def fail_verification(root):
                read_calls["count"] += 1
                if read_calls["count"] == 2:
                    return []
                return original_read(root)

            with mock.patch.object(usage, "read_events", side_effect=fail_verification):
                expect_error("写后复验失败返回 log_verify_failed", lambda: usage.record_retrieved(
                    book, "C-001", "p4-verify-failure", verify_root,
                    config=verify_config), "log_verify_failed")
            verify_path = os.path.join(verify_root, "global", "events.jsonl")
            check(os.path.getsize(verify_path) == 0,
                  "写后复验失败会回滚未验证记录")

            expect_error("生产日志不得写入真实案例库", lambda: usage.assert_log_root(
                real, dict(config, log_root=real, allowed_production_roots=[real]),
                casebook=real), "protected_casebook")
            not_allowed = os.path.join(prod_temp, "not-allowed")
            expect_error("未显式允许的生产路径被拒绝", lambda: usage.assert_log_root(
                not_allowed, config), "production_root_not_allowed")
            test_overlap = os.path.join(DEFAULT_TEST_ROOT, "p4-forbidden-production")
            expect_error("生产日志不得进入测试根", lambda: usage.assert_log_root(
                test_overlap, dict(config, log_root=test_overlap,
                                   allowed_production_roots=[test_overlap])),
                "production_test_overlap")
            expect_error("测试模式仍拒绝测试根外路径", lambda: usage.assert_log_root(
                prod_temp, {"mode": "test", "test_root": DEFAULT_TEST_ROOT}),
                "test_root_required")

            project_record = usage.record(book, "C-002", "p4-project", logs,
                                          retrieved=True, partition="project", project="demo",
                                          config=config)
            check(project_record["record"]["partition"] == "project"
                  and project_record["record"]["project"].startswith("project-")
                  and os.path.join("project", project_record["record"]["project"])
                  in project_record["log_path"],
                  "项目反馈进入独立哈希分区")
            device_a = usage.record(book, "C-001", "p4-device-a", logs, retrieved=True,
                                    partition="device-local", device_key="device-secret-A",
                                    config=config)
            device_b = usage.record(book, "C-001", "p4-device-b", logs, retrieved=True,
                                    partition="device-local", device_key="device-secret-B",
                                    config=config)
            check(device_a["record"]["device"] != device_b["record"]["device"],
                  "不同设备反馈不越权关联")
            expect_error("生产反馈证据含绝对路径被拒绝", lambda: usage.record(
                book, "C-001", "p4-privacy", logs, retrieved=True,
                evidence="证据位于 " + os.path.join(prod_temp, "private.txt"),
                config=config))
            all_valid_logs = "".join(open(path, encoding="utf-8").read()
                                     for path in usage.event_files(logs))
            check("device-secret-A" not in all_valid_logs
                  and "device-secret-B" not in all_valid_logs
                  and base not in all_valid_logs and real not in all_valid_logs
                  and prod_temp not in all_valid_logs and "环境检测假阳性" not in all_valid_logs,
                  "生产日志不存设备键、任务正文或本机绝对路径")

            hook_state = os.path.join(base, "state-production-hook")
            hook_payload = {"session_id": "p4-production-hook", "cwd": base,
                            "prompt": "帮我排查环境检测假阳性：探测显示成功但运行时不可用"}
            hook_output = recall_hook.handle(hook_payload, hook_state,
                                             {"casebook": book, "top_n": 3})
            check(bool(hook_output) and "使用反馈已启用" in
                  hook_output["hookSpecificOutput"]["additionalContext"],
                  "P1 生产配置命中后自动写 retrieved")
            stop_payload = {"session_id": "p4-production-hook", "cwd": base,
                            "stop_hook_active": False,
                            "last_assistant_message": "已完成排查并验证：先复现缺失命令误报，再读取历史经验并修复成功分支，四项测试全部通过，直接运行确认缺失项返回非零，现等待按事实完成使用反馈；未验证的结果保持未知，不提前宣称有效。"}
            stop_state = os.path.join(base, "state-production-stop")
            blocked = sediment_hook.handle(stop_payload, stop_state,
                                           {"enabled": False, "casebook": ""})
            check(bool(blocked) and blocked.get("decision") == "block"
                  and "C-001" in blocked.get("reason", ""),
                  "P2 对已检索未结束反馈注入生产日志命令")
            check(sediment_hook.handle(dict(stop_payload, stop_hook_active=True),
                                       stop_state, {"enabled": False, "casebook": ""}) is None,
                  "stop_hook_active 放行防止循环")
            usage.record(book, "C-001", "p4-production-hook", logs,
                         outcome="unknown", finalized=True, config=config)
            check(sediment_hook.handle(stop_payload, stop_state,
                                       {"enabled": False, "casebook": ""}) is None,
                  "finalized unknown 允许正常结束")
            usage.record_retrieved(book, "C-001", "p4-unread-hook", logs,
                                   retrieval_id="unread", config=config)
            usage.record(book, "C-001", "p4-unread-hook", logs, detail_read=False,
                         outcome="unknown", config=config)
            check(sediment_hook.handle(dict(stop_payload, session_id="p4-unread-hook"),
                                       stop_state, {"enabled": False, "casebook": ""}) is None,
                  "明确未读详情的记录不触发打扰")

            os.environ["AI_DEV_GATE_USAGE_CONFIG"] = os.path.join(base, "corrupt-usage.json")
            write_config(os.environ["AI_DEV_GATE_USAGE_CONFIG"], corrupt_config)
            corrupt_stop_state = os.path.join(base, "state-corrupt-stop")
            check(sediment_hook.handle(stop_payload, corrupt_stop_state,
                                       {"enabled": False, "casebook": ""}) is None,
                  "P2 日志损坏时 fail-open 不阻断")
            corrupt_stop_events = read_jsonl(os.path.join(corrupt_stop_state, "events.jsonl"))
            check(any(item.get("error_code") == "log_corrupt"
                      for item in corrupt_stop_events), "P2 损坏日志保留错误码")
            corrupt_recall_state = os.path.join(base, "state-corrupt-recall")
            corrupt_recall_output = recall_hook.handle(
                dict(hook_payload, session_id="p4-corrupt-recall"),
                corrupt_recall_state, {"casebook": book, "top_n": 3})
            check(bool(corrupt_recall_output), "P1 日志损坏时仍注入召回并放行")
            corrupt_recall_events = read_jsonl(os.path.join(corrupt_recall_state, "events.jsonl"))
            check(any(item.get("error_code") == "log_corrupt"
                      for item in corrupt_recall_events), "P1 损坏日志保留错误码")

            check(p3.tree_entries(real) == before_real,
                  "P4 生产反馈全过程真实库逐文件一致")
            if os.path.isdir(logs):
                shutil.copytree(logs, os.path.join(base, "production-log-snapshot"))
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
        with open(os.path.join(base, "results.json"), "w", encoding="utf-8",
                  newline="\n") as handle:
            json.dump(summary, handle, ensure_ascii=False, indent=2)
    print("\nRESULT: {} PASS, {} FAIL".format(passed, len(results) - passed))
    print("EVIDENCE_DIR " + base)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
