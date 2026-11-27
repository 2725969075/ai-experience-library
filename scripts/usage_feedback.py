#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ai-experience-library 历史经验使用反馈：追加式记录与一致性校验。"""
import argparse
import contextlib
import datetime
import glob
import hashlib
import json
import os
import re
import sys
import time
import uuid

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import casebook_model as model
import privacy_filter as privacy

DEFAULT_CONFIG_PATH = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "usage.json")
DEFAULT_TEST_ROOT = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
DEFAULT_PRODUCTION_ROOT = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "usage")
SCHEMA = "ai-experience-library-usage-v1"
OUTCOMES = ("effective", "partially_effective", "ineffective", "not_applicable", "unknown")
APPLICABILITY = ("applicable", "not_applicable", "unknown")
PARTITIONS = ("global", "project", "device-local")
MAX_EVIDENCE_CHARS = 240
SESSION_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class UsageError(Exception):
    def __init__(self, message, code="usage_error"):
        super().__init__(message)
        self.code = code


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def norm(path):
    return os.path.normcase(os.path.realpath(os.path.abspath(os.path.expanduser(path))))


def inside(path, root):
    try:
        return os.path.commonpath([norm(path), norm(root)]) == norm(root)
    except ValueError:
        return False


def load_config(path=None):
    path = path or os.environ.get("AI_EXP_LIB_USAGE_CONFIG") or DEFAULT_CONFIG_PATH
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise UsageError("无法读取使用反馈配置：{}".format(type(error).__name__),
                         "config_invalid")
    if not isinstance(data, dict):
        raise UsageError("使用反馈配置不是对象", "config_invalid")
    return data


def protected_casebook_paths(config, casebook=None):
    values = [os.path.join(os.path.expanduser("~"), ".ai-casebook"),
              os.environ.get("AI_EXP_LIB_REAL_CASEBOOK"),
              os.environ.get("AI_EXP_LIB_CASEBOOK"),
              config.get("real_casebook"), casebook]
    return [norm(value) for value in values
            if isinstance(value, str) and value.strip()]


def assert_log_root(log_root, config=None, casebook=None):
    config = config or {}
    mode = config.get("mode", "test")
    if mode not in ("test", "production"):
        raise UsageError("mode 只能是 test 或 production", "config_invalid")
    root = norm(os.environ.get("AI_EXP_LIB_TEST_ROOT") or config.get("test_root")
                or DEFAULT_TEST_ROOT)
    value = log_root or config.get("log_root")
    if not isinstance(value, str) or not value.strip():
        raise UsageError("缺少 log_root", "log_root_missing")
    target = norm(value)
    for protected in protected_casebook_paths(config, casebook):
        if inside(target, protected) or inside(protected, target):
            raise UsageError("反馈日志根不得与真实案例库重叠", "protected_casebook")
    if mode == "test":
        if target == root or not inside(target, root):
            raise UsageError("测试反馈日志必须位于测试根下的独立目录",
                             "test_root_required")
    else:
        home = norm(os.path.expanduser("~"))
        if target == home or not inside(target, home):
            raise UsageError("生产反馈日志必须位于用户目录下", "production_root_outside_home")
        if inside(target, root) or inside(root, target):
            raise UsageError("生产反馈日志不得与测试根重叠", "production_test_overlap")
        allowed = config.get("allowed_production_roots")
        if allowed is None:
            allowed = [DEFAULT_PRODUCTION_ROOT]
        if not isinstance(allowed, list) or not allowed:
            raise UsageError("allowed_production_roots 必须是非空列表",
                             "production_allowlist_invalid")
        try:
            allowed_roots = {norm(item) for item in allowed
                             if isinstance(item, str) and item.strip()}
        except (OSError, ValueError):
            raise UsageError("生产反馈允许路径非法", "production_allowlist_invalid")
        if len(allowed_roots) != len(allowed) or target not in allowed_roots:
            raise UsageError("生产反馈日志根不在显式允许列表中",
                             "production_root_not_allowed")
    return target


def validate_session(session_id):
    if not isinstance(session_id, str) or not SESSION_RE.match(session_id):
        raise UsageError("session_id 非法或缺失")
    return session_id


def opaque_key(kind, value):
    digest = hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:20]
    return "{}-{}".format(kind, digest)


def case_info(casebook, case_id):
    if not isinstance(case_id, str) or not model.ID_RE.match(case_id):
        raise UsageError("case_id 非法")
    base = norm(casebook)
    index_path = os.path.join(base, "00_index.md")
    if not os.path.isdir(base) or not os.path.isfile(index_path):
        raise UsageError("案例库或索引不存在")
    try:
        index = model.parse_index_file(index_path)
    except Exception as error:
        raise UsageError("案例索引不可解析：{}".format(type(error).__name__))
    row = next((item for item in index.get("rows") or [] if item.get("id") == case_id), None)
    if not row or not row.get("path"):
        raise UsageError("索引中不存在案例 {}".format(case_id))
    path = os.path.realpath(os.path.join(base, row["path"].replace("/", os.sep)))
    if not inside(path, base) or not os.path.isfile(path):
        raise UsageError("案例路径越界或文件缺失")
    try:
        case = model.parse_case_file(path)
    except Exception as error:
        raise UsageError("案例不可解析：{}".format(type(error).__name__))
    if case.get("id") != case_id:
        raise UsageError("案例标题与索引编号不一致")
    scope = case.get("scope") or row.get("scope") or "global"
    project = case.get("project") or row.get("project")
    key = opaque_key("book", base)
    return {"casebook": base, "casebook_key": key, "case_scope": scope,
            "case_project": project}


def resolve_partition(info, partition=None, project=None, device_key=None, config=None):
    config = config or {}
    selected = partition or config.get("partition")
    if not selected:
        selected = "project" if info["case_scope"] == "project" else "global"
    if selected not in PARTITIONS:
        raise UsageError("partition 非法")
    case_project = info["case_project"]
    if selected == "global":
        if info["case_scope"] == "project" or case_project:
            raise UsageError("项目案例不得写入 global 反馈分区")
        return selected, None, None, "global"
    if selected == "project":
        chosen = project or case_project or config.get("project")
        if not isinstance(chosen, str) or not model.PROJECT_RE.match(chosen):
            raise UsageError("project 反馈分区需要合法 project")
        if case_project and chosen != case_project:
            raise UsageError("project 与案例作用域不匹配")
        return selected, opaque_key("project", chosen), None, os.path.join(
            "project", opaque_key("project", chosen))
    chosen_device = device_key or config.get("device_key")
    if not isinstance(chosen_device, str) or not chosen_device.strip():
        raise UsageError("device-local 反馈分区需要 device_key")
    if project and case_project and project != case_project:
        raise UsageError("project 与案例作用域不匹配")
    project_key = opaque_key("project", case_project) if case_project else None
    device = opaque_key("device", chosen_device)
    return selected, project_key, device, os.path.join("device-local", device)


def bool_value(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text == "true":
        return True
    if text == "false":
        return False
    if text in ("unknown", "null"):
        return None
    raise UsageError("布尔字段只能是 true/false/unknown")


def clean_evidence(value):
    text = re.sub(r"\s+", " ", (value or "").strip())
    if len(text) > MAX_EVIDENCE_CHARS:
        raise UsageError("evidence 超过 {} 字".format(MAX_EVIDENCE_CHARS))
    if not text:
        return ""
    findings = privacy.scan_text(text)
    if findings:
        raise UsageError("evidence 含敏感信息或绝对路径，已拒绝写入")
    return text


def validate_record(record):
    adopted = record.get("adopted")
    changed = record.get("action_changed")
    applicability = record.get("applicability")
    outcome = record.get("outcome")
    if adopted is True and (record.get("detail_read") is not True
                            or applicability != "applicable"):
        raise UsageError("adopted=true 前必须先读详情并判定 applicable")
    if changed is True and adopted is not True:
        raise UsageError("action_changed=true 必须已 adopted")
    if applicability == "not_applicable" and (adopted is not False
                                               or changed not in (False, None)):
        raise UsageError("not_applicable 不得记为采用或改变行动")
    if outcome in ("effective", "partially_effective", "ineffective"):
        if adopted is not True or changed is not True:
            raise UsageError("{} 需要 adopted=true 且 action_changed=true".format(outcome))
        if not record.get("evidence"):
            raise UsageError("{} 需要简短 evidence".format(outcome))
    if outcome == "not_applicable" and (applicability != "not_applicable"
                                        or adopted is not False):
        raise UsageError("not_applicable 结果与适用性/采用字段不一致")
    if outcome not in OUTCOMES:
        raise UsageError("outcome 非法")
    return record


def event_files(log_root):
    patterns = (os.path.join(log_root, "*", "events.jsonl"),
                os.path.join(log_root, "*", "*", "events.jsonl"))
    return sorted({path for pattern in patterns for path in glob.glob(pattern)})


def read_events(log_root):
    records = []
    for path in event_files(log_root):
        if not inside(path, log_root):
            raise UsageError("反馈日志路径越界")
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    item = json.loads(line)
                    if not isinstance(item, dict) or item.get("schema") != SCHEMA:
                        raise ValueError("schema")
                    records.append(item)
        except OSError as error:
            raise UsageError("反馈日志不可读取：{}".format(type(error).__name__),
                             "log_read_failed")
        except (ValueError, UnicodeError) as error:
            raise UsageError("反馈日志不可解析：{}".format(type(error).__name__),
                             "log_corrupt")
    return records


def latest_records(log_root, session_id=None):
    latest = {}
    for item in read_events(log_root):
        if session_id is not None and item.get("session_id") != session_id:
            continue
        latest[item.get("usage_id")] = item
    return sorted(latest.values(), key=lambda item: (item.get("case_id") or "",
                                                      item.get("usage_id") or ""))


def pending_records(log_root, session_id):
    validate_session(session_id)
    return [item for item in latest_records(log_root, session_id)
            if item.get("finalized") is not True]


@contextlib.contextmanager
def event_lock(path, timeout=10):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handle = open(path, "a+b")
    except OSError as error:
        raise UsageError("反馈日志目录或锁不可写：{}".format(type(error).__name__),
                         "log_write_failed")
    acquired = False
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            deadline = time.monotonic() + timeout
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise UsageError("反馈日志正被另一个进程写入", "log_locked")
                    time.sleep(0.05)
        else:
            import fcntl
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise UsageError("反馈日志正被另一个进程写入", "log_locked")
                    time.sleep(0.05)
        yield
    finally:
        try:
            if acquired:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def rollback_append(path, offset):
    if offset is None:
        return False
    try:
        with open(path, "r+b") as handle:
            handle.truncate(offset)
            handle.flush()
            os.fsync(handle.fileno())
        return True
    except OSError:
        return False


def append_record(log_root, record, event_id):
    path = os.path.join(log_root, record["_log_rel"], "events.jsonl")
    if not inside(path, log_root):
        raise UsageError("反馈日志路径越界", "log_path_forbidden")
    with event_lock(path + ".lock"):
        existing = read_events(log_root)
        duplicate = next((item for item in existing if item.get("event_id") == event_id), None)
        if duplicate:
            return duplicate, True
        previous = next((item for item in reversed(existing)
                         if item.get("usage_id") == record["usage_id"]), None)
        merged = {
            "retrieved": None,
            "detail_read": None,
            "applicability": "unknown",
            "adopted": None,
            "action_changed": None,
            "outcome": "unknown",
            "evidence": "",
            "needs_review": False,
            "finalized": False,
        }
        if previous:
            merged.update(previous)
        merged.update(record)
        merged.pop("_log_rel", None)
        merged["event_id"] = event_id
        merged["timestamp"] = now_iso()
        validate_record(merged)
        line = json.dumps(merged, ensure_ascii=False, separators=(",", ":")) + "\n"
        offset = None
        try:
            with open(path, "a+", encoding="utf-8", newline="\n") as handle:
                handle.seek(0, os.SEEK_END)
                offset = handle.tell()
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as error:
            rolled_back = rollback_append(path, offset)
            suffix = "且回滚未确认" if not rolled_back else ""
            raise UsageError("反馈日志写入失败：{}{}".format(type(error).__name__, suffix),
                             "log_write_failed")
        try:
            verified = next((item for item in read_events(log_root)
                             if item.get("event_id") == event_id), None)
        except UsageError:
            rollback_append(path, offset)
            raise
        if verified != merged:
            rollback_append(path, offset)
            raise UsageError("反馈日志写入后复验失败", "log_verify_failed")
        return merged, False


def record(casebook, case_id, session_id, log_root, retrieved=None, detail_read=None,
           applicability=None, adopted=None, action_changed=None, outcome=None,
           evidence=None, needs_review=None, finalized=None, stage="manual", event_id=None,
           retrieval_id=None, partition=None, project=None, device_key=None, config=None,
           environment_key=None, evidence_ref=None):
    config = config or load_config()
    session_id = validate_session(session_id)
    log_root = assert_log_root(log_root, config, casebook=casebook)
    info = case_info(casebook, case_id)
    selected, project_key, device, log_rel = resolve_partition(
        info, partition, project, device_key, config)
    usage_id = opaque_key("usage", json.dumps(
        [info["casebook_key"], session_id, case_id], ensure_ascii=False))
    item = {
        "schema": SCHEMA,
        "usage_id": usage_id,
        "case_id": case_id,
        "casebook_key": info["casebook_key"],
        "session_id": session_id,
        "partition": selected,
        "case_scope": info["case_scope"],
        "project": project_key,
        "device": device,
        "stage": stage or "manual",
        "_log_rel": log_rel,
    }
    if environment_key is not None:
        if not isinstance(environment_key, str) or not environment_key.strip():
            raise UsageError("environment_key 必须是非空字符串")
        if len(environment_key.strip()) > 240:
            raise UsageError("environment_key 超过 240 字")
        item["environment_key"] = opaque_key("environment", environment_key.strip())
    if evidence_ref is not None:
        if not isinstance(evidence_ref, str) or not SHA256_RE.match(evidence_ref):
            raise UsageError("evidence_ref 必须是 64 位小写 SHA-256")
        item["evidence_ref"] = evidence_ref
    provided = {
        "retrieved": retrieved,
        "detail_read": detail_read,
        "applicability": applicability,
        "adopted": adopted,
        "action_changed": action_changed,
        "outcome": outcome,
        "evidence": evidence,
        "needs_review": needs_review,
        "finalized": finalized,
    }
    for key, value in provided.items():
        if value is None:
            continue
        if key in ("retrieved", "detail_read", "adopted", "action_changed"):
            item[key] = bool_value(value)
        elif key in ("needs_review", "finalized"):
            item[key] = bool(value)
        elif key == "evidence":
            item[key] = clean_evidence(value)
        else:
            item[key] = value
    if item.get("applicability") not in (None, *APPLICABILITY):
        raise UsageError("applicability 非法")
    event_id = event_id or "e-" + uuid.uuid4().hex
    saved, duplicate = append_record(log_root, item, event_id)
    return {"ok": True, "action": "record", "event_id": saved["event_id"],
            "usage_id": saved["usage_id"], "case_id": case_id, "duplicate": duplicate,
            "log_path": os.path.join(log_root, log_rel, "events.jsonl"),
            "record": saved}


def record_retrieved(casebook, case_id, session_id, log_root, retrieval_id=None,
                     partition=None, project=None, device_key=None, config=None,
                     environment_key=None):
    config = config or load_config()
    info = case_info(casebook, case_id)
    seed = "|".join([info["casebook_key"], str(retrieval_id or ""), str(case_id),
                     validate_session(session_id)])
    event_id = "r-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return record(casebook, case_id, session_id, log_root, retrieved=True,
                  applicability="unknown", outcome="unknown", finalized=False,
                  stage="retrieved", event_id=event_id, retrieval_id=retrieval_id,
                  partition=partition, project=project, device_key=device_key, config=config,
                  environment_key=environment_key)


def show(log_root, session_id=None, config=None):
    config = config or load_config()
    log_root = assert_log_root(log_root, config)
    if session_id is not None:
        validate_session(session_id)
    return {"ok": True, "action": "show", "records": latest_records(log_root, session_id)}


def build_parser():
    parser = argparse.ArgumentParser(description="ai-experience-library 历史经验使用反馈")
    sub = parser.add_subparsers(dest="command")
    record_p = sub.add_parser("record", help="追加一条使用反馈")
    record_p.add_argument("--casebook", required=True)
    record_p.add_argument("--case-id", required=True)
    record_p.add_argument("--session-id", required=True)
    record_p.add_argument("--log-root")
    record_p.add_argument("--partition", choices=PARTITIONS)
    record_p.add_argument("--project")
    record_p.add_argument("--device-key")
    record_p.add_argument("--environment-key")
    record_p.add_argument("--evidence-ref")
    record_p.add_argument("--retrieved", choices=("true", "false", "unknown"))
    record_p.add_argument("--detail-read", choices=("true", "false", "unknown"))
    record_p.add_argument("--applicability", choices=APPLICABILITY)
    record_p.add_argument("--adopted", choices=("true", "false", "unknown"))
    record_p.add_argument("--action-changed", choices=("true", "false", "unknown"))
    record_p.add_argument("--outcome", choices=OUTCOMES)
    record_p.add_argument("--evidence")
    record_p.add_argument("--needs-review", action="store_true", default=None)
    record_p.add_argument("--finalized", action="store_true", default=None)
    record_p.add_argument("--stage", default="manual")
    record_p.add_argument("--event-id")
    show_p = sub.add_parser("show", help="读取某会话的最新反馈")
    show_p.add_argument("--log-root")
    show_p.add_argument("--session-id")
    return parser


def emit(data, fmt="json"):
    if fmt == "text":
        print("{} {}".format("OK" if data.get("ok") else "FAIL", data.get("action")))
        for item in data.get("records") or []:
            print("{} {} adopted={} outcome={} finalized={}".format(
                item.get("case_id"), item.get("usage_id"), item.get("adopted"),
                item.get("outcome"), item.get("finalized")))
        if data.get("case_id"):
            print("case_id={} usage_id={} log_path={}".format(
                data["case_id"], data["usage_id"], data["log_path"]))
        if data.get("error_code"):
            print("error_code={}".format(data["error_code"]))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0 if data.get("ok") else 1


def main():
    args = build_parser().parse_args()
    if not args.command:
        build_parser().print_help()
        return 2
    try:
        config = load_config()
        if args.command == "record":
            result = record(
                args.casebook, args.case_id, args.session_id, args.log_root,
                args.retrieved, args.detail_read, args.applicability, args.adopted,
                args.action_changed, args.outcome, args.evidence, args.needs_review,
                args.finalized, args.stage, args.event_id, partition=args.partition,
                project=args.project, device_key=args.device_key, config=config,
                environment_key=args.environment_key, evidence_ref=args.evidence_ref)
        else:
            result = show(args.log_root, args.session_id, config)
    except UsageError as error:
        result = {"ok": False, "action": args.command, "error": str(error),
                  "error_code": error.code}
    return emit(result)


if __name__ == "__main__":
    sys.exit(main())
