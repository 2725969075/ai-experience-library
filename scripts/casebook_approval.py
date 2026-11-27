#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Approval schema and gates for the Phase 5 r1 migration.

The module keeps three concepts separate:

* content review   — an informal content opinion (ACCEPT/REJECT/DEFER)
* formal approval  — the signed product-owner decision (PENDING/ACCEPTED/
                     REJECTED/DEFERRED) bound to one case-file hash and batch
* legacy inheritance — the 23 frozen long-redline exceptions, each bound to
                     its case hash, redline hash, batch and approval record

A content review never becomes a formal approval on its own.  A formal
approval stops being usable as soon as the case file or redline hash changes.
"""
import glob
import json
import os
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

import casebook_model as model
import casebook_manifest as manifest

CASE_ACCEPTANCE_SCHEMA = "ai-experience-library-case-acceptance-v1"
CASE_ACCEPTANCE_SCHEMA_VERSION = 2
FORMAL_DECISIONS = ("PENDING", "ACCEPTED", "REJECTED", "DEFERRED")
CONTENT_REVIEW_DECISIONS = ("PENDING", "ACCEPT", "REJECT", "DEFER")
CONTENT_REVIEW_STATUSES = ("ACTIVE", "STALE_PENDING_REREVIEW")
ACCEPTANCE_STATUSES = ("PENDING_SIGNATURES", "PARTIAL", "APPROVED", "REJECTED")

R1_ACCEPTANCE_IDS = ("C-003", "C-020", "C-023", "C-029",
                     "C-043", "C-044", "C-045")
INHERIT_DECISIONS = ("INHERIT_PENDING_PRODUCT_OWNER_SIGNATURE",
                     "INHERIT_APPROVED")


def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def sha_file(path):
    return model.sha256_file(path)


def norm_path(path):
    return os.path.normcase(os.path.abspath(path))


def load_case_catalog(casebook):
    cases = {}
    for path in sorted(glob.glob(os.path.join(casebook, "cases", "C-*.md"))):
        case = model.parse_case_file(path)
        if case.get("id"):
            cases[case["id"]] = case
    return cases


def _require_sha(errors, label, value):
    if not model.is_sha256(value):
        errors.append("{} 不是 64 位小写 SHA-256".format(label))


def _validate_change_metadata(record, case_id, cases, errors):
    change_type = record.get("change_type")
    if change_type not in ("rewritten", "derived"):
        errors.append("{} change_type 非法: {}".format(case_id, change_type))
        return
    derived_from = record.get("derived_from")
    origin_file = record.get("origin_v2_file_sha256")
    origin_redline = record.get("origin_v2_redline_sha256")
    if change_type == "rewritten":
        if derived_from is not None:
            errors.append("{} rewritten 案例 derived_from 必须为 null".format(case_id))
        _require_sha(errors, "{} origin_v2_file_sha256".format(case_id), origin_file)
        _require_sha(errors, "{} origin_v2_redline_sha256".format(case_id), origin_redline)
    else:
        if not isinstance(derived_from, list) or not derived_from:
            errors.append("{} derived 案例必须提供非空 derived_from".format(case_id))
        else:
            missing = sorted(set(derived_from) - set(cases))
            if missing:
                errors.append("{} derived_from 引用了不存在的案例: {}".format(
                    case_id, ", ".join(missing)))
        if origin_file is not None or origin_redline is not None:
            errors.append("{} derived 案例 origin_v2_* 必须为 null".format(case_id))


def _validate_content_review(record, case, case_id, errors, warnings):
    review = record.get("content_review")
    if not isinstance(review, dict):
        errors.append("{} 缺少 content_review 对象".format(case_id))
        return
    decision = review.get("decision")
    if decision not in CONTENT_REVIEW_DECISIONS:
        errors.append("{} content_review.decision 非法: {}".format(case_id, decision))
    if review.get("is_formal_approval") is not False:
        errors.append("{} content_review 必须明确 is_formal_approval=false".format(case_id))
    status = review.get("status")
    if status not in CONTENT_REVIEW_STATUSES:
        errors.append("{} content_review.status 非法: {}".format(case_id, status))
    reviewed_hash = review.get("case_file_sha256")
    _require_sha(errors, "{} content_review.case_file_sha256".format(case_id), reviewed_hash)
    current_hash = sha_file(case["path"])
    if reviewed_hash != current_hash:
        if status != "STALE_PENDING_REREVIEW":
            errors.append(
                "{} 内容审查绑定的文件哈希已过期，必须标记 STALE_PENDING_REREVIEW".format(case_id))
        else:
            warnings.append(
                "WARN: {} 内容审查绑定旧文件哈希，等待局部复核".format(case_id))
    elif status != "ACTIVE":
        errors.append("{} 内容审查哈希与当前文件一致，status 应为 ACTIVE".format(case_id))
    redline_hash = review.get("redline_sha256")
    if redline_hash is not None:
        _require_sha(errors, "{} content_review.redline_sha256".format(case_id), redline_hash)
        if redline_hash != model.sha256_text((case.get("redline") or "").strip()):
            errors.append("{} 内容审查绑定的红线哈希与当前案例不一致".format(case_id))
    if decision != "PENDING":
        if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
            errors.append("{} content_review.reviewer 为空".format(case_id))
        if not model.parse_time(review.get("reviewed_at")):
            errors.append("{} content_review.reviewed_at 缺失或格式非法".format(case_id))


def _validate_binding(record, case, case_id, expected_batch, errors):
    binding = record.get("binding")
    if not isinstance(binding, dict):
        errors.append("{} 缺少 binding 对象".format(case_id))
        return
    if binding.get("migration_batch") != expected_batch:
        errors.append("{} binding.migration_batch 不匹配: {} != {}".format(
            case_id, binding.get("migration_batch"), expected_batch))
    recorded_path = binding.get("case_path")
    actual_path = case.get("path")
    if not isinstance(recorded_path, str) or not recorded_path.strip():
        errors.append("{} binding.case_path 为空".format(case_id))
    else:
        resolved = os.path.join(os.path.dirname(os.path.dirname(actual_path)),
                                recorded_path.replace("/", os.sep))
        if norm_path(resolved) != norm_path(actual_path):
            errors.append("{} binding.case_path 与案例文件位置不一致".format(case_id))
    current_file_hash = sha_file(actual_path)
    if binding.get("case_file_sha256") != current_file_hash:
        errors.append("{} 案例文件哈希与 binding 不匹配（文件已变化）".format(case_id))
    redline = (case.get("redline") or "").strip()
    if binding.get("redline") != redline:
        errors.append("{} binding.redline 与当前红线不一致".format(case_id))
    if binding.get("redline_length") != len(redline):
        errors.append("{} binding.redline_length 不匹配: {} != {}".format(
            case_id, binding.get("redline_length"), len(redline)))
    if binding.get("redline_sha256") != model.sha256_text(redline):
        errors.append("{} binding.redline_sha256 与当前红线不一致".format(case_id))
    if binding.get("source") != case.get("source"):
        errors.append("{} binding.source 与当前案例不一致".format(case_id))
    expected_related = list(case.get("related") or [])
    if sorted(binding.get("related") or []) != sorted(expected_related):
        errors.append("{} binding.related 与当前案例不一致".format(case_id))
    if record.get("name") != case.get("name"):
        errors.append("{} name 与当前案例不一致".format(case_id))


def _validate_formal_approval(record, case_id, require_accepted, errors):
    approval = record.get("formal_approval")
    if not isinstance(approval, dict):
        errors.append("{} 缺少 formal_approval 对象".format(case_id))
        return
    decision = approval.get("decision")
    if decision not in FORMAL_DECISIONS:
        errors.append("{} formal_approval.decision 非法: {}".format(case_id, decision))
        return
    binding = record.get("binding") or {}
    if approval.get("batch_id") != binding.get("migration_batch"):
        errors.append("{} formal_approval.batch_id 与 binding.migration_batch 不一致".format(
            case_id))
    if approval.get("bound_case_file_sha256") != binding.get("case_file_sha256"):
        errors.append("{} formal_approval 绑定的案例文件哈希与 binding 不一致".format(case_id))
    if approval.get("bound_redline_sha256") != binding.get("redline_sha256"):
        errors.append("{} formal_approval 绑定的红线哈希与 binding 不一致".format(case_id))
    approved_by = approval.get("approved_by")
    approved_at = approval.get("approved_at")
    if decision == "PENDING":
        if approved_by is not None or approved_at is not None:
            errors.append("{} PENDING 记录不得带 approved_by/approved_at".format(case_id))
    else:
        if not model.approved_by_ok(approved_by):
            errors.append("{} 正式决定 {} 缺少有效 approved_by".format(case_id, decision))
        if not model.approved_at_ok(approved_at):
            errors.append("{} 正式决定 {} 缺少有效 approved_at".format(case_id, decision))
    if require_accepted and decision != "ACCEPTED":
        errors.append("{} 正式审批未通过（当前 {}）".format(case_id, decision))
    if decision == "ACCEPTED":
        review = record.get("content_review") or {}
        if review.get("decision") != "ACCEPT":
            errors.append("{} 内容审查不是 ACCEPT，不能正式标记 ACCEPTED".format(case_id))
        if review.get("status") != "ACTIVE":
            errors.append("{} 内容审查哈希已过期，不能正式标记 ACCEPTED".format(case_id))


def _expected_status(counts):
    if counts["accepted"] == counts["total"]:
        return "APPROVED"
    if counts["rejected"]:
        return "REJECTED"
    if counts["accepted"] or counts["rejected"] or counts["deferred"]:
        return "PARTIAL"
    return "PENDING_SIGNATURES"


def _validate_summary(data, records, errors):
    summary = data.get("summary")
    if not isinstance(summary, dict):
        errors.append("缺少 summary 对象")
        return
    formal = summary.get("formal") or {}
    content = summary.get("content_review") or {}
    counts = {
        "total": len(records),
        "accepted": sum(1 for r in records
                        if (r.get("formal_approval") or {}).get("decision") == "ACCEPTED"),
        "rejected": sum(1 for r in records
                        if (r.get("formal_approval") or {}).get("decision") == "REJECTED"),
        "deferred": sum(1 for r in records
                        if (r.get("formal_approval") or {}).get("decision") == "DEFERRED"),
        "pending": sum(1 for r in records
                       if (r.get("formal_approval") or {}).get("decision") == "PENDING"),
    }
    content_counts = {
        "accept": sum(1 for r in records
                      if (r.get("content_review") or {}).get("decision") == "ACCEPT"),
        "reject": sum(1 for r in records
                      if (r.get("content_review") or {}).get("decision") == "REJECT"),
        "defer": sum(1 for r in records
                     if (r.get("content_review") or {}).get("decision") == "DEFER"),
        "pending": sum(1 for r in records
                       if (r.get("content_review") or {}).get("decision") == "PENDING"),
        "stale": sum(1 for r in records
                     if (r.get("content_review") or {}).get("status") == "STALE_PENDING_REREVIEW"),
    }
    if summary.get("total") != counts["total"]:
        errors.append("summary.total 与实际记录数不一致")
    for key in ("accepted", "rejected", "deferred", "pending"):
        if formal.get(key) != counts[key]:
            errors.append("summary.formal.{} 与实际不一致".format(key))
    for key in ("accept", "reject", "defer", "pending", "stale"):
        if content.get(key) != content_counts[key]:
            errors.append("summary.content_review.{} 与实际不一致".format(key))
    expected = _expected_status(counts)
    if data.get("status") != expected:
        errors.append("顶层 status {} 与正式决定汇总 {} 不一致".format(
            data.get("status"), expected))
    return counts, content_counts


def validate_acceptance_payload(data, casebook, expected_batch=None,
                                require_accepted=False):
    """Return (errors, warnings, stats)."""
    errors = []
    warnings = []
    expected_batch = expected_batch or model.CURRENT_MIGRATION_BATCH
    if not isinstance(data, dict):
        return ["验收数据必须是 JSON 对象"], warnings, {}
    if data.get("schema") != CASE_ACCEPTANCE_SCHEMA:
        errors.append("验收 schema 非法: {}".format(data.get("schema")))
    if data.get("schema_version") != CASE_ACCEPTANCE_SCHEMA_VERSION:
        errors.append("验收 schema_version 必须为 {}".format(CASE_ACCEPTANCE_SCHEMA_VERSION))
    if data.get("migration_batch") != expected_batch:
        errors.append("验收批次不匹配: {} != {}".format(
            data.get("migration_batch"), expected_batch))
    if data.get("status") not in ACCEPTANCE_STATUSES:
        errors.append("验收顶层 status 非法: {}".format(data.get("status")))
    if not model.parse_time(data.get("generated_at")):
        errors.append("验收 generated_at 缺失或格式非法")
    records = data.get("records")
    if not isinstance(records, list) or not records:
        return errors + ["验收 records 必须是非空列表"], warnings, {}
    cases = load_case_catalog(casebook)
    seen = set()
    for record in records:
        if not isinstance(record, dict):
            errors.append("验收记录必须是对象")
            continue
        case_id = record.get("case_id")
        if not isinstance(case_id, str) or not model.ID_RE.match(case_id):
            errors.append("验收记录 case_id 非法: {}".format(case_id))
            continue
        if case_id in seen:
            errors.append("验收记录重复: {}".format(case_id))
            continue
        seen.add(case_id)
        if record.get("migration_batch") != expected_batch:
            errors.append("{} 记录批次不匹配: {} != {}".format(
                case_id, record.get("migration_batch"), expected_batch))
        case = cases.get(case_id)
        if not case:
            errors.append("验收记录指向不存在的案例: {}".format(case_id))
            continue
        _validate_change_metadata(record, case_id, cases, errors)
        _validate_binding(record, case, case_id, expected_batch, errors)
        _validate_content_review(record, case, case_id, errors, warnings)
        _validate_formal_approval(record, case_id, require_accepted, errors)
    if expected_batch == model.CURRENT_MIGRATION_BATCH:
        missing = sorted(set(R1_ACCEPTANCE_IDS) - seen)
        extra = sorted(seen - set(R1_ACCEPTANCE_IDS))
        if missing:
            errors.append("r1 验收缺少案例: {}".format(", ".join(missing)))
        if extra:
            errors.append("r1 验收包含集合外案例: {}".format(", ".join(extra)))
    counts, content_counts = _validate_summary(data, records, errors)
    return errors, warnings, {"formal": counts, "content_review": content_counts}


def _validate_inheritance_section(data, entries, expected_batch, require_signed,
                                  errors, warnings):
    inheritance = data.get("inheritance")
    if not isinstance(inheritance, dict):
        errors.append("v2 例外台账缺少 inheritance 对象")
        return {"total": 0, "signed": 0}
    old_ledger_sha = inheritance.get("old_ledger_sha256")
    _require_sha(errors, "inheritance.old_ledger_sha256", old_ledger_sha)
    if not isinstance(inheritance.get("old_ledger_path"), str) or not inheritance["old_ledger_path"].strip():
        errors.append("inheritance.old_ledger_path 为空")
    records = inheritance.get("records")
    if not isinstance(records, list) or not records:
        errors.append("inheritance.records 必须是非空列表")
        return {"total": 0, "signed": 0}
    seen = set()
    signed = 0
    for record in records:
        if not isinstance(record, dict):
            errors.append("inheritance 记录必须是对象")
            continue
        case_id = record.get("case_id")
        if case_id not in entries:
            errors.append("inheritance 记录不在例外集合: {}".format(case_id))
            continue
        if case_id in seen:
            errors.append("inheritance 记录重复: {}".format(case_id))
            continue
        seen.add(case_id)
        entry = entries[case_id]
        if record.get("migration_batch") != expected_batch:
            errors.append("inheritance {} 批次不匹配".format(case_id))
        if record.get("inherited_from") != "phase5-20261125":
            errors.append("inheritance {} inherited_from 不是 phase5-20261125".format(case_id))
        if record.get("old_case_file_sha256") != entry.get("case_file_sha256"):
            errors.append("inheritance {} 旧案例文件哈希与台账不一致".format(case_id))
        if record.get("new_case_file_sha256") != entry.get("case_file_sha256"):
            errors.append("inheritance {} 新案例文件哈希与台账不一致".format(case_id))
        if record.get("old_redline_sha256") != entry.get("redline_sha256"):
            errors.append("inheritance {} 旧红线哈希与台账不一致".format(case_id))
        if record.get("new_redline_sha256") != entry.get("redline_sha256"):
            errors.append("inheritance {} 新红线哈希与台账不一致".format(case_id))
        if record.get("hash_unchanged") is not True:
            errors.append("inheritance {} hash_unchanged 不为 true".format(case_id))
        decision = record.get("decision")
        if decision not in INHERIT_DECISIONS:
            errors.append("inheritance {} decision 非法: {}".format(case_id, decision))
        if require_signed:
            if decision != "INHERIT_APPROVED":
                errors.append("inheritance {} 未标记 INHERIT_APPROVED".format(case_id))
            if not model.approved_by_ok(record.get("approved_by")):
                errors.append("inheritance {} 缺少有效 approved_by".format(case_id))
            if not model.approved_at_ok(record.get("approved_at")):
                errors.append("inheritance {} 缺少有效 approved_at".format(case_id))
            signed += 1
        elif decision == "INHERIT_APPROVED":
            signed += 1
    if set(entries) - seen:
        errors.append("inheritance 缺少案例: {}".format(
            ", ".join(sorted(set(entries) - seen))))
    return {"total": len(records), "signed": signed}


def validate_ledger_payload(data, casebook, expected_batch=None,
                            require_signed=False, manifest_binding=None,
                            legacy_origin=None, old_ledger_path=None):
    """Validate a v1/v2 redline exception ledger against the casebook."""
    errors = []
    warnings = []
    expected_batch = expected_batch or model.CURRENT_MIGRATION_BATCH
    cases = load_case_catalog(casebook)
    long_cases = {}
    for case_id, case in cases.items():
        redline_len = len((case.get("redline") or "").strip())
        if (case.get("v2") and redline_len > 30
                and str(case.get("legacy_redline") or "").lower() == "true"):
            long_cases[case_id] = case
    schema = data.get("schema")
    if schema not in model.REDLINE_EXCEPTION_SCHEMAS:
        errors.append("例外台账 schema 非法: {}".format(schema))
    if schema == model.REDLINE_EXCEPTION_SCHEMA_V2 and data.get("schema_version") != 2:
        errors.append("v2 例外台账 schema_version 必须为 2")
    if data.get("migration_batch") != expected_batch:
        errors.append("例外台账批次不匹配: {} != {}".format(
            data.get("migration_batch"), expected_batch))
    current_batch = expected_batch == model.CURRENT_MIGRATION_BATCH
    if require_signed and current_batch and schema != model.REDLINE_EXCEPTION_SCHEMA_V2:
        errors.append("正式 r1 台账必须使用 schema {}".format(
            model.REDLINE_EXCEPTION_SCHEMA_V2))
    if require_signed:
        if data.get("status") != "approved":
            errors.append("例外台账未标记 approved")
        if current_batch:
            if not model.parse_time(data.get("created_at")):
                errors.append("例外台账 created_at 缺失或格式非法")
            staging_manifest = data.get("staging_manifest")
            if not isinstance(staging_manifest, dict):
                errors.append("例外台账缺少 staging_manifest 绑定")
            else:
                for key in ("full_digest", "active_digest", "archive_digest"):
                    _require_sha(errors, "staging_manifest." + key, staging_manifest.get(key))
    else:
        if data.get("status") not in ("pending_product_owner_approval", "approved"):
            errors.append("例外台账 status 非法: {}".format(data.get("status")))
    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list) or not raw_entries:
        return errors + ["例外台账 entries 必须是非空列表"], warnings, {}
    entries = {}
    pending = 0
    for item in raw_entries:
        if not isinstance(item, dict):
            errors.append("例外台账条目必须是对象")
            continue
        case_id = item.get("id")
        required = ("id", "class", "migration_batch", "origin_type", "origin_id",
                    "origin_file_sha256", "origin_body_sha256", "case_file_sha256",
                    "redline_sha256", "approved_by", "approved_at", "reason")
        missing = [key for key in required if key not in item]
        if missing:
            errors.append("例外台账条目 {} 缺少字段: {}".format(
                case_id, ", ".join(missing)))
            continue
        if case_id in entries:
            errors.append("例外台账 ID 重复: {}".format(case_id))
            continue
        entries[case_id] = item
        case = long_cases.get(case_id)
        if not case:
            errors.append("例外台账条目不是当前长红线案例: {}".format(case_id))
            continue
        if not isinstance(item.get("reason"), str) or not item["reason"].strip():
            errors.append("{} reason 为空".format(case_id))
        for key in ("origin_file_sha256", "origin_body_sha256",
                    "case_file_sha256", "redline_sha256"):
            _require_sha(errors, "{} {}".format(case_id, key), item.get(key))
        if current_batch and schema == model.REDLINE_EXCEPTION_SCHEMA_V2 and require_signed:
            if item.get("redline_length") is None:
                errors.append("{} 缺少 redline_length".format(case_id))
            recorded_path = item.get("case_path")
            if not isinstance(recorded_path, str) or not recorded_path.strip():
                errors.append("{} 缺少 case_path".format(case_id))
            else:
                resolved = os.path.join(casebook, recorded_path.replace("/", os.sep))
                if norm_path(resolved) != norm_path(case["path"]):
                    errors.append("{} case_path 与案例文件位置不一致".format(case_id))
        if (require_signed and schema == model.REDLINE_EXCEPTION_SCHEMA_V2
                and item.get("status") != "approved"):
            errors.append("{} 例外条目状态不是 approved: {}".format(
                case_id, item.get("status")))
        entry_errors, entry_warnings = model.validate_redline_exception(
            case, item, staging=casebook, legacy_origin=legacy_origin,
            expected_batch=expected_batch, require_approved=require_signed)
        errors.extend("{}: {}".format(case_id, text) for text in entry_errors)
        warnings.extend(entry_warnings)
        if (not model.approved_by_ok(item.get("approved_by"))
                or not model.approved_at_ok(item.get("approved_at"))):
            pending += 1
    if any(item.get("class") == "A" for item in entries.values()) and not legacy_origin:
        warnings.append("WARN: 未提供 legacy_origin，A 类历史来源文件未逐一验证")
    missing = sorted(set(long_cases) - set(entries))
    extra = sorted(set(entries) - set(long_cases))
    if missing:
        errors.append("例外台账缺少长红线案例: {}".format(", ".join(missing)))
    if extra:
        errors.append("例外台账包含集合外条目: {}".format(", ".join(extra)))
    inheritance_stats = {"total": 0, "signed": 0}
    if schema == model.REDLINE_EXCEPTION_SCHEMA_V2:
        recorded_old_sha = (data.get("inheritance") or {}).get("old_ledger_sha256")
        if old_ledger_path:
            if not os.path.isfile(old_ledger_path):
                errors.append("旧台账文件不存在: {}".format(old_ledger_path))
            elif sha_file(old_ledger_path) != recorded_old_sha:
                errors.append("旧台账 SHA-256 与 inheritance.old_ledger_sha256 不一致")
        elif current_batch and schema == model.REDLINE_EXCEPTION_SCHEMA_V2:
            errors.append("未提供旧台账文件，无法核对 inheritance.old_ledger_sha256")
        inheritance_stats = _validate_inheritance_section(
            data, entries, expected_batch, require_signed, errors, warnings)
    elif require_signed and current_batch:
        errors.append("v1 例外台账没有 inheritance 记录，不能用于 r1 正式审批")
    if manifest_binding:
        manifest_errors = validate_manifest_binding(manifest_binding, casebook)
        errors.extend(manifest_errors)
        staging_manifest = data.get("staging_manifest")
        if isinstance(staging_manifest, dict):
            for scope in ("full", "active", "archive"):
                key = scope + "_digest"
                expected = (manifest_binding.get(scope) or {}).get("digest")
                if expected and staging_manifest.get(key) != expected:
                    errors.append("例外台账 staging_manifest.{} 与当前 {} manifest 不一致".format(
                        key, scope))
    stats = {
        "entries": len(entries),
        "pending": pending,
        "signed": len(entries) - pending,
        "inheritance": inheritance_stats,
    }
    return errors, warnings, stats


def validate_manifest_binding(binding, casebook):
    errors = []
    if not isinstance(binding, dict):
        return ["manifest 绑定必须是对象"]
    for scope in ("full", "active", "archive"):
        expected = binding.get(scope)
        if not isinstance(expected, dict):
            errors.append("manifest 绑定缺少 {}".format(scope))
            continue
        actual = manifest.build(casebook, scope)
        for key in ("files", "bytes", "digest"):
            if key in expected and expected.get(key) != actual.get(key):
                errors.append("{} manifest {} 不一致: {} != {}".format(
                    scope, key, expected.get(key), actual.get(key)))
        if "digest" not in expected:
            errors.append("manifest 绑定缺少 {}.digest".format(scope))
    return errors
