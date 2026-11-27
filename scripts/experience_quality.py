#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P5：反馈证据、可信度与追加式经验修正。"""
import argparse
import datetime
import functools
import hashlib
import json
import os
import re
import sys
import tempfile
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
import usage_feedback as usage

SCHEMA = "ai-experience-library-quality-v1"
ASSESSMENT_SCHEMA = "ai-experience-library-quality-assessment-v1"
DEFAULT_CONFIG_PATH = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "quality.json")
DEFAULT_PRODUCTION_STORE = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "quality")
DEFAULT_TEST_ROOT = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
CONFIDENCE_LABELS = {
    "verified_effective": "已验证有效",
    "repeatedly_verified_effective": "多次独立验证有效",
    "partially_effective": "部分有效",
    "unverified": "尚未验证",
    "ineffective_evidence": "已出现无效证据",
    "repeatedly_ineffective": "多次独立验证无效",
    "applicability_unclear": "适用条件不明确",
    "possibly_outdated": "可能已经过时",
}
DECISIONS = ("none", "supplement", "mark_superseded", "record_conflict")
VERIFICATION_STATES = ("model_assessed", "execution_verified", "unverified")
TEXT_LIMIT = 600


class QualityError(Exception):
    def __init__(self, message, code="quality_error"):
        super().__init__(message)
        self.code = code


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load_config(path=None):
    path = path or os.environ.get("AI_EXP_LIB_QUALITY_CONFIG") or DEFAULT_CONFIG_PATH
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise QualityError("无法读取 P5 配置：{}".format(type(error).__name__),
                           "config_invalid")
    if not isinstance(data, dict):
        raise QualityError("P5 配置不是对象", "config_invalid")
    return data


def load_usage_config(config):
    path = (config.get("usage_config") or os.environ.get("AI_EXP_LIB_USAGE_CONFIG")
            or usage.DEFAULT_CONFIG_PATH)
    return usage.load_config(path)


def protected_paths(config, casebook=None):
    values = [os.path.join(os.path.expanduser("~"), ".ai-casebook"),
              os.environ.get("AI_EXP_LIB_REAL_CASEBOOK"),
              os.environ.get("AI_EXP_LIB_CASEBOOK"),
              config.get("real_casebook"), casebook]
    return [usage.norm(value) for value in values
            if isinstance(value, str) and value.strip()]


def resolve_store(config, casebook=None):
    if not config or config.get("enabled") is False:
        raise QualityError("P5 未启用", "quality_disabled")
    mode = config.get("mode", "test")
    if mode not in ("test", "production"):
        raise QualityError("mode 只能是 test 或 production", "config_invalid")
    value = config.get("store_root")
    if not isinstance(value, str) or not value.strip():
        raise QualityError("缺少 store_root", "store_root_missing")
    target = usage.norm(value)
    test_root = usage.norm(os.environ.get("AI_EXP_LIB_TEST_ROOT")
                           or config.get("test_root") or DEFAULT_TEST_ROOT)
    for protected in protected_paths(config, casebook):
        if usage.inside(target, protected) or usage.inside(protected, target):
            raise QualityError("P5 存储不得与真实案例库重叠", "protected_casebook")
    if mode == "test":
        if target == test_root or not usage.inside(target, test_root):
            raise QualityError("测试 P5 存储必须位于测试根下的独立目录",
                               "test_root_required")
        if config.get("casebook_writes") is not True:
            raise QualityError("测试 P5 写入必须显式设置 casebook_writes=true",
                               "casebook_writes_disabled")
    else:
        home = usage.norm(os.path.expanduser("~"))
        if target == home or not usage.inside(target, home):
            raise QualityError("生产 P5 存储必须位于用户目录下",
                               "production_store_outside_home")
        if usage.inside(target, test_root) or usage.inside(test_root, target):
            raise QualityError("生产 P5 存储不得与测试根重叠",
                               "production_test_overlap")
        allowed = config.get("allowed_production_stores")
        if allowed is None:
            allowed = [DEFAULT_PRODUCTION_STORE]
        if not isinstance(allowed, list) or not allowed:
            raise QualityError("allowed_production_stores 必须是非空列表",
                               "production_allowlist_invalid")
        try:
            allowed_roots = {usage.norm(item) for item in allowed
                             if isinstance(item, str) and item.strip()}
        except (OSError, ValueError):
            raise QualityError("生产 P5 允许路径非法", "production_allowlist_invalid")
        if len(allowed_roots) != len(allowed) or target not in allowed_roots:
            raise QualityError("生产 P5 存储不在显式允许列表中",
                               "production_store_not_allowed")
        if config.get("casebook_writes") is not False:
            raise QualityError("生产 P5 必须保持 casebook_writes=false",
                               "production_casebook_write_forbidden")
    return target


def case_context(casebook, case_id):
    if not isinstance(case_id, str) or not model.ID_RE.match(case_id):
        raise QualityError("case_id 非法")
    info = usage.case_info(casebook, case_id)
    index = model.parse_index_file(os.path.join(casebook, "00_index.md"))
    row = next(item for item in index.get("rows") or [] if item.get("id") == case_id)
    path = os.path.realpath(os.path.join(casebook, row["path"].replace("/", os.sep)))
    case = model.parse_case_file(path)
    return {
        "casebook": usage.norm(casebook), "casebook_key": info["casebook_key"],
        "case_id": case_id, "scope": case.get("scope") or row.get("scope") or "global",
        "project": case.get("project") or row.get("project"), "path": path,
        "case": case, "index": index, "index_path": os.path.join(casebook, "00_index.md"),
        "case_sha256": model.sha256_file(path),
    }


def select_partition(context, partition=None, project=None, device_key=None, config=None):
    config = config or {}
    selected, project_key, device, rel = usage.resolve_partition(
        {"case_scope": context["scope"], "case_project": context["project"]},
        partition, project, device_key, config)
    return selected, project_key, device, rel


def records_path(store, context, partition, project_key, device):
    if partition == "global":
        rel = os.path.join("global", context["casebook_key"])
    elif partition == "project":
        rel = os.path.join("project", project_key, context["casebook_key"])
    else:
        rel = os.path.join("device-local", device, context["casebook_key"])
    return os.path.join(store, rel, context["case_id"] + ".jsonl")


def read_records(path):
    if not os.path.isfile(path):
        return []
    records = []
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
        raise QualityError("P5 记录不可读取：{}".format(type(error).__name__),
                           "quality_read_failed")
    except (ValueError, UnicodeError) as error:
        raise QualityError("P5 记录不可解析：{}".format(type(error).__name__),
                           "quality_corrupt")
    return records


def _append_jsonl(path, record):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
    offset = None
    with usage.event_lock(path + ".lock"):
        try:
            with open(path, "a+", encoding="utf-8", newline="\n") as handle:
                handle.seek(0, os.SEEK_END)
                offset = handle.tell()
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as error:
            rolled_back = usage.rollback_append(path, offset)
            suffix = "且回滚未确认" if not rolled_back else ""
            raise QualityError("P5 追加失败：{}{}".format(type(error).__name__, suffix),
                               "quality_write_failed")
        try:
            verified = read_records(path)[-1]
        except QualityError:
            usage.rollback_append(path, offset)
            raise
        if verified != record:
            usage.rollback_append(path, offset)
            raise QualityError("P5 写入后复验失败", "quality_verify_failed")
    return offset


def _atomic_write(path, data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".p5-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
        with open(path, "rb") as handle:
            if handle.read() != data:
                raise OSError("written bytes mismatch")
    except Exception:
        try:
            if os.path.exists(temp):
                os.remove(temp)
        except OSError:
            pass
        raise


def _write_transaction(files):
    backups = {}
    written = []
    try:
        for path, data in files.items():
            backups[path] = open(path, "rb").read() if os.path.isfile(path) else None
        for path, data in files.items():
            written.append(path)
            _atomic_write(path, data)
    except Exception as error:
        rollback_ok = True
        for path in reversed(written):
            try:
                if backups[path] is None:
                    if os.path.exists(path):
                        os.remove(path)
                else:
                    _atomic_write(path, backups[path])
            except OSError:
                rollback_ok = False
        if not rollback_ok:
            raise QualityError("P5 事务失败且回滚未确认：{}".format(type(error).__name__),
                               "transaction_rollback_failed")
        raise QualityError("P5 事务失败，已回滚：{}".format(type(error).__name__),
                           "quality_write_failed")


def selected_events(context, log_root, partition, project_key, device):
    records = usage.latest_records(log_root)
    selected = []
    for item in records:
        if item.get("casebook_key") != context["casebook_key"]:
            continue
        if item.get("case_id") != context["case_id"]:
            continue
        if item.get("partition") != partition:
            continue
        if partition == "project" and item.get("project") != project_key:
            continue
        if partition == "device-local" and item.get("device") != device:
            continue
        if item.get("finalized") is not True:
            continue
        usage.validate_record(item)
        selected.append(item)
    return selected


def evidence_summary(events):
    by_session = {}
    for item in sorted(events, key=lambda value: value.get("timestamp") or ""):
        by_session[item.get("session_id")] = item
    records = list(by_session.values())
    outcomes = {}
    for name in usage.OUTCOMES:
        outcomes[name] = [item for item in records if item.get("outcome") == name]

    def evidenced(items):
        return [item for item in items if usage.SHA256_RE.match(item.get("evidence_ref") or "")]

    def independent(items):
        sessions = {item.get("session_id") for item in items}
        environments = {item.get("environment_key") for item in items
                        if item.get("environment_key")}
        return min(len(sessions), len(environments))

    effective = outcomes["effective"]
    partial = outcomes["partially_effective"]
    ineffective = outcomes["ineffective"]
    effective_evidence = evidenced(effective)
    partial_evidence = evidenced(partial)
    ineffective_evidence = evidenced(ineffective)
    independent_effective = independent(effective_evidence)
    independent_ineffective = independent(ineffective_evidence)
    if independent_ineffective >= 2:
        confidence = "repeatedly_ineffective"
    elif ineffective_evidence:
        confidence = "ineffective_evidence"
    elif partial_evidence:
        confidence = "partially_effective"
    elif independent_effective >= 2:
        confidence = "repeatedly_verified_effective"
    elif effective_evidence:
        confidence = "verified_effective"
    else:
        confidence = "unverified"
    environment_groups = {}
    for item in effective + ineffective:
        environment = item.get("environment_key")
        if environment:
            environment_groups.setdefault(environment, set()).add(item.get("session_id"))
    return {
        "finalized_sessions": len(records),
        "outcomes": {name: len(items) for name, items in outcomes.items()},
        "effective_sessions": len(effective),
        "verified_effective_sessions": len(effective_evidence),
        "reported_effective_sessions": len(effective) - len(effective_evidence),
        "partial_sessions": len(partial),
        "evidenced_partial_sessions": len(partial_evidence),
        "ineffective_sessions": len(ineffective),
        "evidenced_ineffective_sessions": len(ineffective_evidence),
        "independent_effective": independent_effective,
        "independent_ineffective": independent_ineffective,
        "environment_attributed_sessions": sum(bool(item.get("environment_key"))
                                               for item in effective + ineffective),
        "same_environment_repeats": sum(max(0, len(sessions) - 1)
                                         for sessions in environment_groups.values()),
        "confidence_state": confidence,
        "confidence_label": CONFIDENCE_LABELS[confidence],
        "contradictory_evidence": bool(effective and ineffective),
        "review_required": bool(partial or ineffective
                                or any(item.get("needs_review") is True for item in records)),
        "finalized_usage_ids": sorted(item.get("usage_id") for item in records),
        "review_usage_ids": sorted(item.get("usage_id") for item in
                                   partial + ineffective
                                   if item.get("usage_id")),
        "evidence": [{"usage_id": item.get("usage_id"),
                      "outcome": item.get("outcome"),
                      "evidence": item.get("evidence") or "",
                      "evidence_ref": item.get("evidence_ref"),
                      "environment_key": item.get("environment_key"),
                      "needs_review": item.get("needs_review") is True}
                     for item in records if item.get("outcome") in
                     ("effective", "partially_effective", "ineffective")],
    }


def _base_record(context, partition, project_key, device, record_type):
    return {
        "schema": SCHEMA, "record_type": record_type,
        "record_id": uuid.uuid4().hex, "created_at": now_iso(),
        "casebook_key": context["casebook_key"], "case_id": context["case_id"],
        "partition": partition, "project": project_key, "device": device,
        "case_sha256": context["case_sha256"],
    }


def observe(context, config, partition=None, project=None, device_key=None):
    store = resolve_store(config, context["casebook"])
    selected, project_key, device, _rel = select_partition(
        context, partition, project, device_key, config)
    path = records_path(store, context, selected, project_key, device)
    usage_config = load_usage_config(config)
    log_root = usage.assert_log_root(usage_config.get("log_root"), usage_config,
                                     casebook=context["casebook"])
    summary = evidence_summary(selected_events(context, log_root, selected,
                                                project_key, device))
    existing = read_records(path)
    handled = set()
    for item in existing:
        if item.get("record_type") == "observation":
            handled.update(item.get("handled_usage_ids") or [])
        elif item.get("record_type") == "revision":
            handled.update(item.get("evidence_usage_ids") or [])
    new_ids = sorted(set(summary["finalized_usage_ids"]) - handled)
    observation = None
    if new_ids:
        observation = _base_record(context, selected, project_key, device, "observation")
        observation.update({
            "handled_usage_ids": summary["finalized_usage_ids"],
            "new_usage_ids": new_ids, "evidence_summary": summary,
        })
        _append_jsonl(path, observation)
    return {"ok": True, "action": "observe", "case_id": context["case_id"],
            "observation_written": bool(observation),
            "summary": summary, "record_path": path}


def current_revision(records):
    actions = [item for item in records if item.get("record_type") in ("revision", "rollback")]
    if not actions:
        return None, None
    latest = actions[-1]
    if latest.get("record_type") == "rollback":
        target = latest.get("after_revision_id")
        return target, latest
    return latest.get("revision_id"), latest


def _find_revision(records, revision_id):
    return next((item for item in records if item.get("record_type") == "revision"
                 and item.get("revision_id") == revision_id), None)


def active_revision_chain(records):
    revision_id, _action = current_revision(records)
    chain = []
    seen = set()
    while revision_id and revision_id not in seen:
        seen.add(revision_id)
        revision = _find_revision(records, revision_id)
        if not revision:
            break
        chain.append(revision)
        revision_id = revision.get("previous_revision_id")
    return list(reversed(chain))


def summarize(context, config, partition=None, project=None, device_key=None):
    store = resolve_store(config, context["casebook"])
    selected, project_key, device, _rel = select_partition(
        context, partition, project, device_key, config)
    path = records_path(store, context, selected, project_key, device)
    records = read_records(path)
    revision_id, action = current_revision(records)
    chain = active_revision_chain(records)
    revision = chain[-1] if chain else None
    usage_config = load_usage_config(config)
    log_root = usage.assert_log_root(usage_config.get("log_root"), usage_config,
                                     casebook=context["casebook"])
    evidence = evidence_summary(selected_events(context, log_root, selected,
                                                project_key, device))
    handled_review = set()
    for item in chain:
        handled_review.update(item.get("evidence_usage_ids") or [])
    pending_review = sorted(set(evidence["review_usage_ids"]) - handled_review)
    result = {
        "case_id": context["case_id"], "casebook_key": context["casebook_key"],
        "partition": selected, "case_status": context["case"].get("status"),
        "case_sha256": context["case_sha256"], "confidence": evidence,
        "current_revision_id": revision_id, "pending_review_usage_ids": pending_review,
        "conditions": [], "validated_steps": [], "unresolved": [], "missing_checks": [],
        "contradictions": [], "evaluation_only": config.get("mode") == "production",
    }
    if revision:
        result.update({
            "decision": revision.get("decision"), "reason": revision.get("reason"),
            "applicability": revision.get("applicability"),
            "verification_status": revision.get("verification_status"),
        })
        for item in chain:
            for key in ("conditions", "validated_steps", "unresolved", "missing_checks"):
                for value in item.get(key) or []:
                    if value not in result[key]:
                        result[key].append(value)
            if item.get("conflict"):
                result["contradictions"].append(item["conflict"])
        for key in ("suggested_status", "environment_change", "related_case_id",
                    "related_case_sha256"):
            result[key] = next((item.get(key) for item in reversed(chain)
                                if item.get(key) is not None), None)
        superseded = next((item for item in reversed(chain)
                           if item.get("decision") == "mark_superseded"), None)
        if superseded:
            state = "possibly_outdated" if superseded.get("environment_change") else "repeatedly_ineffective"
            result["confidence"]["confidence_state"] = state
            result["confidence"]["confidence_label"] = CONFIDENCE_LABELS[state]
        elif any(item.get("applicability") == "unclear" for item in chain):
            result["confidence"]["confidence_state"] = "applicability_unclear"
            result["confidence"]["confidence_label"] = CONFIDENCE_LABELS["applicability_unclear"]
        elif any(item.get("decision") == "supplement" for item in chain):
            result["confidence"]["confidence_state"] = "partially_effective"
            result["confidence"]["confidence_label"] = CONFIDENCE_LABELS["partially_effective"]
    if evidence["contradictory_evidence"] and not result["contradictions"]:
        result["contradictions"].append({
            "status": "unresolved", "comparison": "同一案例同时存在有效与无效反馈，尚待语义评估。",
        })
    return result


def render_notice(summary):
    confidence = summary.get("confidence") or {}
    lines = ["P5 可信度：{}（有效会话 {}，独立有效 {}，无效会话 {}，独立无效 {}）".format(
        confidence.get("confidence_label", "尚未验证"),
        confidence.get("effective_sessions", 0), confidence.get("independent_effective", 0),
        confidence.get("ineffective_sessions", 0), confidence.get("independent_ineffective", 0))]
    if confidence.get("reported_effective_sessions", 0):
        lines.append("证据限制：另有有效声明未附 evidence_ref，不计入已验证有效。")
    if confidence.get("environment_attributed_sessions", 0) < (
            confidence.get("effective_sessions", 0) + confidence.get("ineffective_sessions", 0)):
        lines.append("独立性限制：部分反馈未记录环境键，不把它们算作多次独立验证。")
    for key, label in (("conditions", "适用条件"), ("validated_steps", "已验证步骤"),
                       ("unresolved", "未解决"), ("missing_checks", "缺失检查")):
        values = summary.get(key) or []
        if values:
            lines.append("{}：{}".format(label, "；".join(values)))
    for conflict in summary.get("contradictions") or []:
        lines.append("矛盾：{}（{}）".format(conflict.get("status"), conflict.get("comparison")))
    if summary.get("evaluation_only"):
        lines.append("生产 Legacy 只读：以上为独立评估，不改写真实案例正文。")
    if summary.get("pending_review_usage_ids"):
        lines.append("尚有已结束反馈等待语义评估。")
    return "\n".join(lines)


def review_packet(context, config, partition=None, project=None, device_key=None):
    summary = summarize(context, config, partition, project, device_key)
    case = context["case"]
    return {
        "ok": True, "action": "review", "case_id": context["case_id"],
        "case_name": case.get("name"), "case_sha256": context["case_sha256"],
        "signal": case.get("signal"), "root_cause": case.get("root_cause"),
        "redline": case.get("redline"), "inspection": case.get("inspection"),
        "quality": summary,
        "assessment_template": {
            "schema": ASSESSMENT_SCHEMA, "case_id": context["case_id"],
            "base_case_sha256": context["case_sha256"],
            "decision": "none", "reason": "", "applicability": "clear",
            "verification_status": "model_assessed", "adds_value": False,
            "conditions": [], "validated_steps": [], "unresolved": [],
            "missing_checks": [], "evidence_usage_ids": [],
            "related_case_id": None, "conflict": None, "environment_change": None,
        },
        "model_responsibilities": [
            "比较根因、环境、版本和适用条件，不得用关键词计数代替语义判断。",
            "部分有效时区分已验证步骤、未解决问题、新条件和缺失检查。",
            "矛盾无法区分范围时保留 unresolved；不得覆盖任一原始经验。",
        ],
    }


def _clean_text(value, field, required=False, limit=TEXT_LIMIT):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise QualityError("{} 必须是字符串".format(field), "assessment_invalid")
    text = re.sub(r"\s+", " ", value).strip()
    if required and not text:
        raise QualityError("{} 不能为空".format(field), "assessment_invalid")
    if len(text) > limit:
        raise QualityError("{} 超过 {} 字".format(field, limit), "assessment_invalid")
    if text:
        findings = privacy.scan_text(text)
        if findings:
            raise QualityError("{} 含敏感信息或绝对路径，已拒绝".format(field),
                               "privacy_blocked")
    return text


def _clean_list(value, field):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 8:
        raise QualityError("{} 必须是最多 8 项的列表".format(field), "assessment_invalid")
    return [_clean_text(item, field, required=True) for item in value]


def validate_assessment(data, context, summary):
    if not isinstance(data, dict) or data.get("schema") != ASSESSMENT_SCHEMA:
        raise QualityError("评估 schema 非法", "assessment_invalid")
    if data.get("case_id") != context["case_id"]:
        raise QualityError("评估 case_id 不匹配", "assessment_invalid")
    if data.get("base_case_sha256") != context["case_sha256"]:
        raise QualityError("案例已在评估后变化，请重新 review", "assessment_stale")
    decision = data.get("decision")
    if decision not in DECISIONS:
        raise QualityError("decision 非法", "assessment_invalid")
    applicability = data.get("applicability")
    if applicability not in ("clear", "unclear", "changed"):
        raise QualityError("applicability 非法", "assessment_invalid")
    verification = data.get("verification_status")
    if verification not in VERIFICATION_STATES:
        raise QualityError("verification_status 非法", "assessment_invalid")
    if not isinstance(data.get("adds_value"), bool):
        raise QualityError("adds_value 必须是布尔值", "assessment_invalid")
    evidence_ids = data.get("evidence_usage_ids")
    if not isinstance(evidence_ids, list) or not evidence_ids:
        raise QualityError("评估必须关联真实反馈 usage_id", "assessment_invalid")
    if len(set(evidence_ids)) != len(evidence_ids) or not all(
            isinstance(item, str) and item for item in evidence_ids):
        raise QualityError("evidence_usage_ids 含重复或非法值", "assessment_invalid")
    known = set(summary["confidence"]["finalized_usage_ids"])
    if not set(evidence_ids).issubset(known):
        raise QualityError("评估关联了非本案例或未结束的反馈", "evidence_mismatch")
    cleaned = {
        "decision": decision, "applicability": applicability,
        "verification_status": verification, "adds_value": data["adds_value"],
        "reason": _clean_text(data.get("reason"), "reason", required=True),
        "conditions": _clean_list(data.get("conditions"), "conditions"),
        "validated_steps": _clean_list(data.get("validated_steps"), "validated_steps"),
        "unresolved": _clean_list(data.get("unresolved"), "unresolved"),
        "missing_checks": _clean_list(data.get("missing_checks"), "missing_checks"),
        "evidence_usage_ids": evidence_ids,
    }
    related = data.get("related_case_id")
    conflict = data.get("conflict")
    environment_change = data.get("environment_change")
    if decision == "supplement":
        linked = [item for item in summary["confidence"]["evidence"]
                  if item.get("usage_id") in evidence_ids
                  and item.get("outcome") == "partially_effective"
                  and usage.SHA256_RE.match(item.get("evidence_ref") or "")]
        if not linked or not cleaned["adds_value"]:
            raise QualityError("补充必须由部分有效反馈驱动且确实增加价值",
                               "supplement_requires_partial_evidence")
        if not cleaned["conditions"]:
            raise QualityError("部分有效补充必须保留具体适用条件", "supplement_conditions_missing")
        if not any(cleaned[key] for key in ("conditions", "validated_steps",
                                            "unresolved", "missing_checks")):
            raise QualityError("补充没有可保留的新信息", "supplement_empty")
    if decision == "mark_superseded":
        confidence = summary["confidence"]
        if confidence["independent_ineffective"] < 2:
            raise QualityError("单次或同环境重复无效不能自动废弃经验",
                               "insufficient_independent_failure")
        if confidence["effective_sessions"]:
            raise QualityError("有效与无效证据并存，先记录矛盾并区分范围",
                               "contradictory_evidence")
    if decision == "record_conflict":
        if not isinstance(related, str) or not model.ID_RE.match(related) or related == context["case_id"]:
            raise QualityError("矛盾评估需要不同的 related_case_id", "assessment_invalid")
        if not isinstance(conflict, dict) or conflict.get("status") not in (
                "scope_distinguished", "unresolved"):
            raise QualityError("矛盾状态非法", "assessment_invalid")
        comparison = _clean_text(conflict.get("comparison"), "conflict.comparison", required=True)
        conditions = _clean_list(conflict.get("conditions"), "conflict.conditions")
        if conflict["status"] == "scope_distinguished" and not conditions:
            raise QualityError("已区分范围的矛盾必须保留具体条件", "assessment_invalid")
        related_context = case_context(context["casebook"], related)
        if (related_context["scope"] != context["scope"]
                or related_context["project"] != context["project"]):
            raise QualityError("矛盾关联不得跨 Global/Project 作用域", "scope_mismatch")
        cleaned["related_case_id"] = related
        cleaned["related_case_sha256"] = related_context["case_sha256"]
        cleaned["conflict"] = {"status": conflict["status"],
                               "comparison": comparison, "conditions": conditions}
    else:
        cleaned["related_case_id"] = None
        cleaned["conflict"] = None
    if environment_change is not None:
        if not isinstance(environment_change, dict):
            raise QualityError("environment_change 必须是对象", "assessment_invalid")
        cleaned["environment_change"] = {
            "from": _clean_text(environment_change.get("from"), "environment_change.from"),
            "to": _clean_text(environment_change.get("to"), "environment_change.to"),
            "impact": _clean_text(environment_change.get("impact"),
                                  "environment_change.impact", required=True),
        }
    else:
        cleaned["environment_change"] = None
    return cleaned


def _superseded_case_text(text, case_id):
    case = model.parse_case_text(text)
    values = model.meta_values(case, status="superseded", updated_at=model.now_iso_us())
    return model.rewrite_metadata(text, values)


def _superseded_index_text(text, case_id):
    lines = text.splitlines()
    found = False
    for index, line in enumerate(lines):
        if not re.match(r"^\|\s*{}\s*\|".format(re.escape(case_id)), line):
            continue
        cells = re.split(r"(?<!\\)\|", line)
        if len(cells) != 9:
            raise QualityError("v2 索引案例行列数非法", "index_invalid")
        cells[6] = " superseded "
        lines[index] = "|".join(cells)
        found = True
        break
    if not found:
        raise QualityError("索引中找不到案例 {}".format(case_id), "index_invalid")
    return "\n".join(lines).rstrip() + "\n"


def assert_test_casebook_writable(context, config):
    store = resolve_store(config, context["casebook"])
    if config.get("mode") != "test":
        raise QualityError("生产模式禁止改写案例库", "production_evaluation_only")
    if not context["index"].get("is_v2"):
        raise QualityError("P5 案例修正只接受 v2 测试库", "legacy_readonly")
    test_root = usage.norm(os.environ.get("AI_EXP_LIB_TEST_ROOT")
                           or config.get("test_root") or DEFAULT_TEST_ROOT)
    if not usage.inside(context["casebook"], test_root):
        raise QualityError("案例库不在测试根内", "test_root_required")
    for protected in protected_paths(config):
        if usage.inside(context["casebook"], protected) or usage.inside(protected, context["casebook"]):
            raise QualityError("拒绝改写真实案例库", "protected_casebook")
    if usage.inside(store, context["casebook"]) or usage.inside(context["casebook"], store):
        raise QualityError("P5 存储与案例库必须分离", "store_casebook_overlap")
    return store


def casebook_transaction_lock(function):
    @functools.wraps(function)
    def locked(context, assessment_or_revision, config, *args, **kwargs):
        store = resolve_store(config, context["casebook"])
        with usage.event_lock(os.path.join(store, ".casebook.lock")):
            return function(context, assessment_or_revision, config, *args, **kwargs)
    return locked


@casebook_transaction_lock
def apply_assessment(context, data, config, partition=None, project=None, device_key=None):
    store = resolve_store(config, context["casebook"])
    selected, project_key, device, _rel = select_partition(
        context, partition, project, device_key, config)
    path = records_path(store, context, selected, project_key, device)
    usage_config = load_usage_config(config)
    log_root = usage.assert_log_root(usage_config.get("log_root"), usage_config,
                                     casebook=context["casebook"])
    summary = evidence_summary(selected_events(context, log_root, selected,
                                                project_key, device))
    cleaned = validate_assessment(data, context, {"confidence": summary})
    records = read_records(path)
    previous_revision_id, _action = current_revision(records)
    revision_number = sum(item.get("record_type") == "revision" for item in records) + 1
    case_before = model.read_text_raw(context["path"])
    index_before = model.read_text_raw(context["index_path"])
    case_after = case_before
    index_after = index_before
    snapshot = None
    suggested_status = None
    if cleaned["decision"] == "mark_superseded":
        suggested_status = "superseded"
        if config.get("mode") == "test":
            assert_test_casebook_writable(context, config)
            case_after = _superseded_case_text(case_before, context["case_id"])
            index_after = _superseded_index_text(index_before, context["case_id"])
            snapshot = {"case_before": case_before, "index_before": index_before}
    revision = _base_record(context, selected, project_key, device, "revision")
    revision_id = "rev-{:04d}-{}".format(revision_number, uuid.uuid4().hex[:12])
    revision.update(cleaned)
    revision.update({
        "revision_id": revision_id,
        "previous_revision_id": previous_revision_id,
        "before_version": {"case_sha256": context["case_sha256"],
                           "revision_id": previous_revision_id},
        "after_version": {"case_sha256": model.sha256_text(case_after),
                          "revision_id": revision_id},
        "index_sha256": model.sha256_text(index_after),
        "suggested_status": suggested_status,
        "application": "test_casebook" if snapshot else "evaluation_only",
        "rollback_supported": True, "snapshot": snapshot,
    })
    offset = _append_jsonl(path, revision)
    if snapshot:
        try:
            _write_transaction({context["path"]: case_after,
                                context["index_path"]: index_after})
            updated = case_context(context["casebook"], context["case_id"])
            index_row = next(item for item in updated["index"]["rows"]
                             if item.get("id") == context["case_id"])
            if updated["case"].get("status") != "superseded" or index_row.get("status") != "superseded":
                raise QualityError("案例与索引状态不一致", "index_verify_failed")
            if updated["case_sha256"] != revision["after_version"]["case_sha256"]:
                raise QualityError("案例写后哈希不一致", "case_verify_failed")
        except Exception as error:
            usage.rollback_append(path, offset)
            try:
                _write_transaction({context["path"]: case_before,
                                    context["index_path"]: index_before})
            except Exception:
                raise QualityError("P5 修正复验失败且回滚未确认：{}".format(type(error).__name__),
                                   "transaction_rollback_failed")
            raise
    return {"ok": True, "action": "apply", "revision_id": revision["revision_id"],
            "application": revision["application"], "suggested_status": suggested_status,
            "summary": summarize(context, config, selected, project, device_key)}


@casebook_transaction_lock
def rollback_revision(context, revision_id, config, partition=None, project=None,
                      device_key=None, reason=None):
    store = resolve_store(config, context["casebook"])
    selected, project_key, device, _rel = select_partition(
        context, partition, project, device_key, config)
    path = records_path(store, context, selected, project_key, device)
    records = read_records(path)
    current_id, _action = current_revision(records)
    if not revision_id or revision_id != current_id:
        raise QualityError("只能回滚当前生效修正", "revision_not_current")
    revision = _find_revision(records, revision_id)
    if not revision:
        raise QualityError("修正记录不存在", "revision_not_found")
    target = revision.get("previous_revision_id")
    snapshot = revision.get("snapshot")
    if snapshot and config.get("mode") != "test":
        raise QualityError("生产模式禁止回滚真实案例库", "production_evaluation_only")
    case_current = model.read_text_raw(context["path"])
    index_current = model.read_text_raw(context["index_path"])
    case_after = snapshot.get("case_before") if snapshot else case_current
    index_after = snapshot.get("index_before") if snapshot else index_current
    record = _base_record(context, selected, project_key, device, "rollback")
    record.update({
        "rollback_of": revision_id, "after_revision_id": target,
        "reason": _clean_text(reason, "reason", required=True),
        "before_version": revision.get("after_version"),
        "after_version": {"case_sha256": model.sha256_text(case_after),
                          "revision_id": target},
        "rollback_supported": True,
    })
    offset = _append_jsonl(path, record)
    if snapshot:
        try:
            _write_transaction({context["path"]: case_after,
                                context["index_path"]: index_after})
            restored = case_context(context["casebook"], context["case_id"])
            if restored["case_sha256"] != record["after_version"]["case_sha256"]:
                raise QualityError("回滚后案例哈希不一致", "rollback_verify_failed")
        except Exception as error:
            usage.rollback_append(path, offset)
            try:
                _write_transaction({context["path"]: case_current,
                                    context["index_path"]: index_current})
            except Exception:
                raise QualityError("P5 回滚复验失败且恢复未确认：{}".format(type(error).__name__),
                                   "transaction_rollback_failed")
            raise
    return {"ok": True, "action": "rollback", "rollback_of": revision_id,
            "after_revision_id": target,
            "summary": summarize(context, config, selected, project, device_key)}


def observe_all(casebook, config):
    usage_config = load_usage_config(config)
    log_root = usage.assert_log_root(usage_config.get("log_root"), usage_config,
                                     casebook=casebook)
    book_key = usage.opaque_key("book", usage.norm(casebook))
    case_ids = sorted({item.get("case_id") for item in usage.latest_records(log_root)
                       if item.get("casebook_key") == book_key
                       and item.get("finalized") is True})
    observations = []
    for case_id in case_ids:
        try:
            context = case_context(casebook, case_id)
            observations.append(observe(context, config))
        except QualityError as error:
            observations.append({"ok": False, "case_id": case_id,
                                 "error": str(error), "error_code": error.code})
    return observations


def pending_cases(casebook, config):
    observations = observe_all(casebook, config)
    pending = []
    for item in observations:
        if not item.get("ok"):
            continue
        case_id = item.get("case_id")
        if not case_id:
            continue
        context = case_context(casebook, case_id)
        summary = summarize(context, config)
        if summary["pending_review_usage_ids"]:
            pending.append({"case_id": case_id, "case_name": context["case"].get("name"),
                            "pending_review_usage_ids": summary["pending_review_usage_ids"],
                            "confidence": summary["confidence"]})
    return pending


def load_assessment(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as error:
        raise QualityError("评估文件不可读：{}".format(type(error).__name__),
                           "assessment_invalid")


def build_parser():
    parser = argparse.ArgumentParser(description="ai-experience-library P5 经验质量闭环")
    parser.add_argument("--config")
    sub = parser.add_subparsers(dest="command")
    for name in ("review", "observe", "show"):
        command = sub.add_parser(name)
        command.add_argument("--casebook", required=True)
        command.add_argument("--case-id", required=True)
        command.add_argument("--partition", choices=usage.PARTITIONS)
        command.add_argument("--project")
        command.add_argument("--device-key")
    apply_p = sub.add_parser("apply")
    apply_p.add_argument("--casebook", required=True)
    apply_p.add_argument("--input", required=True)
    apply_p.add_argument("--partition", choices=usage.PARTITIONS)
    apply_p.add_argument("--project")
    apply_p.add_argument("--device-key")
    rollback_p = sub.add_parser("rollback")
    rollback_p.add_argument("--casebook", required=True)
    rollback_p.add_argument("--case-id", required=True)
    rollback_p.add_argument("--revision-id", required=True)
    rollback_p.add_argument("--reason", required=True)
    rollback_p.add_argument("--partition", choices=usage.PARTITIONS)
    rollback_p.add_argument("--project")
    rollback_p.add_argument("--device-key")
    pending_p = sub.add_parser("pending")
    pending_p.add_argument("--casebook", required=True)
    return parser


def main():
    args = build_parser().parse_args()
    if not args.command:
        build_parser().print_help()
        return 2
    try:
        config = load_config(args.config)
        if args.command == "pending":
            result = {"ok": True, "action": "pending",
                      "pending": pending_cases(args.casebook, config)}
        else:
            context = case_context(args.casebook, args.case_id)
            partition = getattr(args, "partition", None)
            project = getattr(args, "project", None)
            device_key = getattr(args, "device_key", None)
            if args.command == "review":
                result = review_packet(context, config, partition, project, device_key)
            elif args.command == "observe":
                result = observe(context, config, partition, project, device_key)
            elif args.command == "show":
                result = {"ok": True, "action": "show",
                          "summary": summarize(context, config, partition, project, device_key)}
            elif args.command == "apply":
                result = apply_assessment(context, load_assessment(args.input), config,
                                          partition, project, device_key)
            else:
                result = rollback_revision(context, args.revision_id, config,
                                           partition, project, device_key, args.reason)
    except (QualityError, usage.UsageError, model.ModelError, OSError) as error:
        result = {"ok": False, "action": args.command, "error": str(error),
                  "error_code": getattr(error, "code", "quality_error")}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
