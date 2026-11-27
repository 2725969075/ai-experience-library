#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared casebook data model for Phase 1.

Parses and renders both the legacy (CASEBOOK v2-era) and the new v2 case
format without rewriting historical bodies.  All functions are deterministic
and file-system free unless a path is passed explicitly.
"""
import glob
import hashlib
import json
import os
import re
from datetime import datetime, timedelta

STATUSES = ("provisional", "verified", "superseded", "archived")
ACTIVE_STATUSES = ("provisional", "verified")
SOURCES = ("user_correction", "self_detected", "execution_failure",
           "successful_method", "task_retrospective", "knowledge_update")
CONFIDENCES = ("low", "medium", "high")
SCOPES = ("global", "project")

REDLINE_EXCEPTION_SCHEMA = "ai-experience-library-redline-exceptions-v1"
REDLINE_EXCEPTION_SCHEMA_V2 = "ai-experience-library-redline-exceptions-v2"
REDLINE_EXCEPTION_SCHEMAS = (REDLINE_EXCEPTION_SCHEMA, REDLINE_EXCEPTION_SCHEMA_V2)
CURRENT_MIGRATION_BATCH = "phase5-20261126-r1"
SUPPORTED_MIGRATION_BATCHES = ("phase5-20261125", CURRENT_MIGRATION_BATCH)

META_ORDER = (
    "schema", "id", "name", "scope", "project", "status", "confidence",
    "source", "created_at", "updated_at", "hit_count", "tags", "related",
    "playbook", "family", "legacy_redline", "verified_at", "promotion_mode",
)
META_EN = set(META_ORDER)
META_LEGACY = ("家族", "命中次数", "状态", "创建日期", "转正日期", "转正方式")
META_ALIASES = {
    "家族": "family",
    "命中次数": "hit_count",
    "状态": "status",
    "创建日期": "created_at",
    "转正日期": "verified_at",
    "转正方式": "promotion_mode",
}
KNOWN_META = META_EN | set(META_LEGACY)

LABELS = ("信号", "事故", "根因", "红线", "检查", "迁移判据", "操作知识", "参见")
LABEL_RE = re.compile(
    r"^\*\*(信号|事故|根因|红线|检查|迁移判据|操作知识|参见)\*\*"
    r"\s*(?:(（[^）]*）)|(?:\([^)]*\)))?\s*[：:]?\s*(.*)$"
)
META_RE = re.compile(r"^>\s*([^：:\s]+)\s*[：:]\s*(.*)$")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
ID_RE = re.compile(r"^[CD]-\d{3,}$")
RELATED_ID_RE = re.compile(r"^[CD]-\d{3,}$")
PROJECT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ModelError(Exception):
    pass


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def now_iso_us():
    return datetime.now().astimezone().isoformat(timespec="microseconds")


def parse_time(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if DATE_RE.match(text):
            local = datetime.now().astimezone().tzinfo
            return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=local)
        normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return parsed
    except ValueError:
        return None


def next_updated(old_value=None):
    """Return an ISO timestamp strictly newer than old_value."""
    now = datetime.now().astimezone()
    old = parse_time(old_value)
    if old is not None and now <= old:
        now = old + timedelta(microseconds=1)
    return now.isoformat(timespec="microseconds")


def collapse(value):
    return re.sub(r"\s+", " ", (value or "")).strip()


def safe_name(value):
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f()\[\]]', "_", value or "")
    cleaned = re.sub(r"\s+", "_", cleaned).strip(" ._")
    return cleaned[:80] or "unnamed"


def normalize_shape(value):
    return re.sub(r"[\s\-_·:：]+", "", value or "").casefold()


def read_text(path):
    return open(path, encoding="utf-8").read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def parse_meta_line(line):
    match = META_RE.match(line)
    if not match:
        return None
    key, value = match.group(1), match.group(2).strip()
    if key not in KNOWN_META:
        return None
    return key, value


def metadata_block(lines, title_index):
    """Return (start, end, meta) for the first contiguous known > block."""
    start = title_index + 1
    while start < len(lines) and not lines[start].strip():
        start += 1
    if start >= len(lines) or not lines[start].lstrip().startswith(">"):
        return None
    end = start
    meta = {}
    while end < len(lines) and lines[end].lstrip().startswith(">"):
        parsed = parse_meta_line(lines[end])
        if parsed is None:
            break
        key, value = parsed
        meta[key] = value
        end += 1
    if not meta:
        return None
    return start, end, meta


def meta_get(meta, key):
    if key in meta:
        return meta[key]
    for legacy, english in META_ALIASES.items():
        if english == key:
            return meta.get(legacy)
    return None


def is_v2_meta(meta):
    if meta.get("schema") == "2":
        return True
    return any(key in meta for key in (
        "scope", "status", "confidence", "source", "created_at",
        "updated_at", "hit_count", "tags", "related", "playbook"))


def split_list(value):
    if value is None:
        return []
    text = value.strip()
    if text.lower() in ("", "null", "none"):
        return []
    return [item.strip() for item in text.split(",") if item.strip()]


def parse_fields(lines):
    fields = {}
    spans = []
    label_positions = []
    for index, line in enumerate(lines):
        match = LABEL_RE.match(line)
        if match:
            label_positions.append((index, match.group(1), match.group(3)))
    for pos, (index, label, first) in enumerate(label_positions):
        end = label_positions[pos + 1][0] if pos + 1 < len(label_positions) else len(lines)
        for stop in range(index + 1, end):
            stripped = lines[stop].strip()
            if stripped.startswith("---") or stripped.startswith("*变体*"):
                end = stop
                break
        content = [first] if first else []
        content.extend(lines[index + 1:end])
        fields[label] = "\n".join(content).strip()
        spans.append((label, index, end))
    return fields, spans


def field_first(fields, label):
    value = fields.get(label) or ""
    for line in value.splitlines():
        text = collapse(line)
        if text:
            return text
    return ""


def find_variant_index(lines):
    for index, line in enumerate(lines):
        if line.lstrip().startswith("*变体*"):
            return index
    return None


def parse_case_text(text):
    lines = text.splitlines()
    title_index = None
    title_raw = ""
    for index, line in enumerate(lines):
        if line.startswith("# "):
            title_index = index
            title_raw = line[2:].strip()
            break
    if title_index is None:
        raise ModelError("案例缺少一级标题")
    identified = re.match(r"([CD]-\d{3,})\s+(.+)$", title_raw)
    if identified:
        title_id, title_name = identified.group(1), identified.group(2).strip()
    else:
        title_id, title_name = None, title_raw

    meta_info = metadata_block(lines, title_index)
    meta = dict(meta_info[2]) if meta_info else {}
    v2 = is_v2_meta(meta)
    fields, _spans = parse_fields(lines)
    variant_index = find_variant_index(lines)
    variant_text = "\n".join(lines[variant_index:]) if variant_index is not None else ""
    variants = []
    if variant_index is not None:
        for line in lines[variant_index + 1:]:
            match = re.match(r"^-\s+(.+)$", line.strip())
            if match:
                variants.append(match.group(1).strip())

    raw_status = meta_get(meta, "status")
    status = raw_status if raw_status in STATUSES else None
    if status is None:
        legacy_status = meta_get(meta, "状态")
        status = "verified" if legacy_status == "正式" else "provisional"

    scope = meta_get(meta, "scope") or "global"
    raw_project = meta_get(meta, "project")
    project = None if raw_project in (None, "", "null", "None") else raw_project
    raw_hit = meta_get(meta, "hit_count")
    try:
        hit_count = int(raw_hit) if raw_hit not in (None, "", "null", "None") else (0 if v2 else None)
    except ValueError:
        hit_count = raw_hit
    playbook = meta_get(meta, "playbook")
    if playbook in (None, "", "null", "None"):
        playbook = None
        operation = field_first(fields, "操作知识")
        match = re.search(r"(playbooks/[^\s)）」，。；、`]+)", operation)
        if match:
            playbook = match.group(1).rstrip("/")
    case = {
        "text": text,
        "lines": lines,
        "title_index": title_index,
        "title": title_raw,
        "id": meta_get(meta, "id") or title_id,
        "name": meta_get(meta, "name") or title_name,
        "v2": v2,
        "legacy": not v2,
        "meta": meta,
        "meta_start": meta_info[0] if meta_info else None,
        "meta_end": meta_info[1] if meta_info else None,
        "scope": scope,
        "project": project,
        "status": status,
        "confidence": meta_get(meta, "confidence") or "low",
        "source": meta_get(meta, "source"),
        "created_at": meta_get(meta, "created_at"),
        "updated_at": meta_get(meta, "updated_at"),
        "hit_count": hit_count,
        "tags": split_list(meta_get(meta, "tags")),
        "related": split_list(meta_get(meta, "related")),
        "playbook": playbook,
        "family": meta_get(meta, "family"),
        "legacy_redline": meta_get(meta, "legacy_redline"),
        "verified_at": meta_get(meta, "verified_at"),
        "promotion_mode": meta_get(meta, "promotion_mode"),
        "fields": fields,
        "variants": variants,
        "variant_index": variant_index,
        "variant_text": variant_text,
        "signal": field_first(fields, "信号"),
        "redline": field_first(fields, "红线"),
        "accident": fields.get("事故", ""),
        "root_cause": fields.get("根因", ""),
        "inspection": fields.get("检查", ""),
    }
    return case


def parse_case_file(path):
    case = parse_case_text(read_text(path))
    case["path"] = path
    case["file"] = os.path.basename(path)
    return case


def protected_text(case):
    lines = case["lines"]
    exclude = set()
    if case.get("meta_start") is not None:
        exclude.update(range(case["meta_start"], case["meta_end"]))
    if case.get("variant_index") is not None:
        exclude.update(range(case["variant_index"], len(lines)))
    return "\n".join(line for index, line in enumerate(lines) if index not in exclude)


def protected_hash(case):
    return hashlib.sha256(protected_text(case).encode("utf-8")).hexdigest()


def meta_values(case, **overrides):
    values = {
        "schema": "2",
        "id": case.get("id"),
        "name": case.get("name"),
        "scope": case.get("scope"),
        "project": "null" if not case.get("project") else case.get("project"),
        "status": case.get("status"),
        "confidence": case.get("confidence"),
        "source": case.get("source") or "null",
        "created_at": case.get("created_at") or now_iso(),
        "updated_at": case.get("updated_at") or now_iso(),
        "hit_count": str(case.get("hit_count") if case.get("hit_count") is not None else 0),
        "tags": ", ".join(case.get("tags") or []) or "null",
        "related": ", ".join(case.get("related") or []) or "null",
        "playbook": case.get("playbook") or "null",
    }
    if case.get("family"):
        values["family"] = case["family"]
    if str(case.get("legacy_redline") or "").lower() == "true":
        values["legacy_redline"] = "true"
    if case.get("verified_at"):
        values["verified_at"] = case["verified_at"]
    if case.get("promotion_mode"):
        values["promotion_mode"] = case["promotion_mode"]
    values.update(overrides)
    return values


def render_meta(values):
    lines = []
    for key in META_ORDER:
        if key not in values:
            continue
        value = values[key]
        if value is None:
            continue
        lines.append("> {}：{}".format(key, str(value).replace("\n", " ").strip()))
    return lines


def insert_metadata(text, values):
    lines = text.splitlines()
    title_index = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if title_index is None:
        raise ModelError("案例缺少一级标题")
    after = lines[title_index + 1:]
    while after and not after[0].strip():
        after.pop(0)
    new_lines = [lines[title_index], ""] + render_meta(values) + [""] + after
    return "\n".join(new_lines).rstrip() + "\n"


def rewrite_metadata(text, values):
    lines = text.splitlines()
    title_index = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if title_index is None:
        raise ModelError("案例缺少一级标题")
    info = metadata_block(lines, title_index)
    block = render_meta(values)
    if info is None:
        after = lines[title_index + 1:]
        while after and not after[0].strip():
            after.pop(0)
        new_lines = [lines[title_index], ""] + block + [""] + after
        return "\n".join(new_lines).rstrip() + "\n"
    start, end, _meta = info
    new_lines = lines[:start] + block + lines[end:]
    return "\n".join(new_lines).rstrip() + "\n"


def append_variant(text, note, date_text=None):
    note = collapse(note)
    if not note:
        raise ModelError("变体说明不能为空")
    date_text = date_text or datetime.now().astimezone().strftime("%Y-%m-%d")
    entry = "- {}：{}".format(date_text, note)
    lines = text.splitlines()
    index = find_variant_index(lines)
    if index is None:
        return text.rstrip() + "\n\n*变体*：\n{}\n".format(entry)
    stripped = lines[index].strip()
    if re.match(r"^\*变体\*\s*[：:]?\s*(无)?$", stripped):
        lines[index] = "*变体*："
    lines.insert(index + 1, entry)
    return "\n".join(lines).rstrip() + "\n"


def read_text_raw(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_no_meta_hash_text(case):
    meta_start = case.get("meta_start")
    meta_end = case.get("meta_end")
    lines = case.get("text", "").splitlines(keepends=True)
    if meta_start is None or meta_end is None:
        return sha256_text(case.get("text", ""))
    return sha256_text("".join(lines[:meta_start] + lines[meta_end:]))


def sections_hash_text(case):
    title_index = case.get("title_index")
    meta_start = case.get("meta_start")
    meta_end = case.get("meta_end")
    lines = case.get("text", "").splitlines(keepends=True)
    if title_index is None or meta_start is None or meta_end is None:
        return sha256_text(case.get("text", ""))
    return sha256_text("".join(lines[title_index + 1:meta_start] + lines[meta_end:]))


def is_sha256(value):
    return (isinstance(value, str) and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


_is_sha256 = is_sha256


def approved_by_ok(value):
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip().lower()
    if text in ("pending", "todo", "tbd", "null", "none", "placeholder"):
        return False
    return "pending" not in text


def approved_at_ok(value):
    if not isinstance(value, str) or not value.strip():
        return False
    return parse_time(value) is not None


def load_redline_exceptions_data(path):
    """Return (payload, error); payload keeps schema/batch/inheritance."""
    if not path or not os.path.isfile(path):
        return None, "例外台账不存在: {}".format(path)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        return None, "例外台账不可读: {}".format(error)
    if not isinstance(data, dict):
        return None, "例外台账必须是 JSON 对象"
    if data.get("schema") not in REDLINE_EXCEPTION_SCHEMAS:
        return None, "例外台账 schema 非法: {}".format(data.get("schema"))
    return data, None


def load_redline_exceptions(path, expected_batch=None):
    """Return (entries_by_id, error, pending_count)."""
    data, error = load_redline_exceptions_data(path)
    if error:
        return None, error, 0
    batch = data.get("migration_batch")
    if batch not in SUPPORTED_MIGRATION_BATCHES:
        return None, "不支持的迁移批次: {}".format(batch), 0
    if expected_batch and batch != expected_batch:
        return None, "例外台账批次 {} 与期望 {} 不一致".format(batch, expected_batch), 0
    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list) or not raw_entries:
        return None, "例外台账 entries 必须是非空列表", 0
    required = ("id", "class", "migration_batch", "origin_type", "origin_id",
                "origin_file_sha256", "origin_body_sha256", "case_file_sha256",
                "redline_sha256", "approved_by", "approved_at", "reason")
    entries = {}
    pending = 0
    for item in raw_entries:
        if not isinstance(item, dict):
            return None, "例外台账条目必须是对象", 0
        missing = [key for key in required if key not in item]
        if missing:
            return None, "例外台账条目 {} 缺少字段: {}".format(
                item.get("id"), ", ".join(missing)), 0
        case_id = item.get("id")
        if not isinstance(case_id, str) or not ID_RE.match(case_id):
            return None, "例外台账 ID 非法: {}".format(case_id), 0
        if case_id in entries:
            return None, "例外台账 ID 重复: {}".format(case_id), 0
        if item.get("migration_batch") != batch:
            return None, "例外台账条目 {} 批次与顶层不一致".format(case_id), 0
        klass = item.get("class")
        if klass not in ("A", "B"):
            return None, "例外台账条目 {} class 非法: {}".format(case_id, klass), 0
        expected_type = "legacy_c" if klass == "A" else "d_draft"
        if item.get("origin_type") != expected_type:
            return None, "例外台账条目 {} origin_type 应为 {}".format(case_id, expected_type), 0
        if not isinstance(item.get("origin_id"), str) or not item.get("origin_id").strip():
            return None, "例外台账条目 {} origin_id 为空".format(case_id), 0
        if klass == "A" and item.get("origin_id") != case_id:
            return None, "A 类例外台账条目 {} origin_id 应为自身编号".format(case_id), 0
        if klass == "B" and not re.match(r"^D-\d{3,}$", item.get("origin_id", "")):
            return None, "B 类例外台账条目 {} origin_id 必须是 D- 编号".format(case_id), 0
        for key in ("origin_file_sha256", "origin_body_sha256",
                    "case_file_sha256", "redline_sha256"):
            if not _is_sha256(item.get(key)):
                return None, "例外台账条目 {} {} 不是 64 位小写 SHA-256".format(case_id, key), 0
        if not isinstance(item.get("reason"), str) or not item.get("reason").strip():
            return None, "例外台账条目 {} reason 为空".format(case_id), 0
        if not approved_by_ok(item.get("approved_by")) or not approved_at_ok(item.get("approved_at")):
            pending += 1
        entries[case_id] = item
    return entries, None, pending


def validate_redline_exception(case, entry, staging=None, legacy_origin=None,
                                expected_batch=None, require_approved=False):
    errors = []
    warnings = []
    case_id = case.get("id")
    expected_batch = expected_batch or CURRENT_MIGRATION_BATCH
    if not isinstance(entry, dict):
        return ["例外台账条目不是对象"], warnings
    if entry.get("id") != case_id:
        errors.append("例外台账 ID 不匹配: 案例={} 台账={}".format(case_id, entry.get("id")))
    klass = entry.get("class")
    if klass not in ("A", "B"):
        errors.append("例外台账 class 非法: {}".format(klass))
    if entry.get("migration_batch") != expected_batch:
        errors.append("例外台账批次不可用于当前检查: {} != {}".format(
            entry.get("migration_batch"), expected_batch))
    expected_type = "legacy_c" if klass == "A" else "d_draft"
    if entry.get("origin_type") != expected_type:
        errors.append("例外台账 origin_type 不匹配: 期望 {} 实际 {}".format(
            expected_type, entry.get("origin_type")))
    origin_id = entry.get("origin_id")
    if klass == "A" and origin_id != case_id:
        errors.append("A 类例外台账 origin_id 应为 {}，实际 {}".format(case_id, origin_id))
    if klass == "B" and not re.match(r"^D-\d{3,}$", str(origin_id or "")):
        errors.append("B 类例外台账 origin_id 必须是 D- 编号: {}".format(origin_id))
    path = case.get("path")
    if not path or not os.path.isfile(path):
        errors.append("案例文件不存在，无法校验台账: {}".format(path))
    elif entry.get("case_file_sha256") != sha256_file(path):
        errors.append("案例文件哈希与例外台账不匹配: {}".format(case_id))
    redline = (case.get("redline") or "").strip()
    if entry.get("redline_sha256") != sha256_text(redline):
        errors.append("红线哈希与例外台账不匹配: {}".format(case_id))
    if klass == "A" and legacy_origin:
        origin_files = glob.glob(os.path.join(legacy_origin, "cases", case_id + "_*.md"))
        if len(origin_files) != 1:
            errors.append("A 类来源文件无法定位: {}（找到 {} 个）".format(
                case_id, len(origin_files)))
        else:
            origin_path = origin_files[0]
            if entry.get("origin_file_sha256") != sha256_file(origin_path):
                errors.append("A 类来源文件哈希不匹配: {}".format(case_id))
            origin_case = parse_case_text(read_text_raw(origin_path))
            if entry.get("origin_body_sha256") != file_no_meta_hash_text(origin_case):
                errors.append("A 类来源正文哈希不匹配: {}".format(case_id))
    if klass == "B":
        if not staging:
            errors.append("B 类来源校验缺少 staging 上下文: {}".format(case_id))
        else:
            origin_files = glob.glob(os.path.join(
                staging, "archive", "drafts", str(origin_id) + "_*.md"))
            if len(origin_files) != 1:
                errors.append("B 类来源 D 文件无法定位: {}（找到 {} 个）".format(
                    origin_id, len(origin_files)))
            else:
                origin_path = origin_files[0]
                if entry.get("origin_file_sha256") != sha256_file(origin_path):
                    errors.append("B 类来源 D 文件哈希不匹配: {}".format(origin_id))
                origin_case = parse_case_text(read_text_raw(origin_path))
                if entry.get("origin_body_sha256") != sections_hash_text(origin_case):
                    errors.append("B 类来源正文哈希不匹配: {}".format(origin_id))
    if "approved_by" not in entry or "approved_at" not in entry:
        errors.append("例外台账缺少 approved_by/approved_at 字段: {}".format(case_id))
    approved_by = entry.get("approved_by")
    approved_at = entry.get("approved_at")
    if (approved_by is None) != (approved_at is None):
        errors.append("例外台账审批字段不完整（approved_by/approved_at 必须同时为空或同时签署）: {}".format(
            case_id))
    if require_approved:
        if "status" in entry and entry.get("status") != "approved":
            errors.append("例外台账条目 {} 状态不是 approved: {}".format(
                case_id, entry.get("status")))
        if not approved_by_ok(approved_by):
            errors.append("例外台账条目 {} 的 approved_by 缺失或仍是待审批占位".format(case_id))
        if not approved_at_ok(approved_at):
            errors.append("例外台账条目 {} 的 approved_at 缺失或格式非法".format(case_id))
    elif approved_by_ok(approved_by) and not approved_at_ok(approved_at):
        warnings.append("WARN: 例外台账条目 {} 的 approved_at 格式非法".format(case_id))
    if entry.get("redline_length") is not None:
        try:
            recorded_length = int(entry.get("redline_length"))
        except (TypeError, ValueError):
            recorded_length = -1
        if recorded_length != len(redline):
            errors.append("例外台账条目 {} redline_length 不匹配: {} != {}".format(
                case_id, entry.get("redline_length"), len(redline)))
    if entry.get("inherited_case_file_sha256") is not None:
        if entry.get("inherited_case_file_sha256") != entry.get("case_file_sha256"):
            errors.append("例外台账条目 {} 继承了不同的案例文件哈希".format(case_id))
    if entry.get("inherited_redline_sha256") is not None:
        if entry.get("inherited_redline_sha256") != entry.get("redline_sha256"):
            errors.append("例外台账条目 {} 继承了不同的红线哈希".format(case_id))
    if "hash_unchanged" in entry and entry.get("hash_unchanged") is not True:
        errors.append("例外台账条目 {} hash_unchanged 不为 true".format(case_id))
    if "inherited_from" in entry and not str(entry.get("inherited_from") or "").strip():
        errors.append("例外台账条目 {} inherited_from 为空".format(case_id))
    return errors, warnings


def validate_case(case, mode="auto", expected_id=None, expected_status=None,
                  casebook=None, exceptions=None, legacy_origin=None,
                  enforce_exceptions=False, ledger_error=None,
                  expected_batch=None):
    errors = []
    warnings = []
    if mode == "strict" and not case.get("v2"):
        errors.append("strict 模式拒绝 legacy 案例（缺少 v2 元数据）")
    if expected_id and case.get("id") != expected_id:
        errors.append("标题编号应为 {}，实际为 {}".format(expected_id, case.get("id")))
    if expected_status and case.get("status") != expected_status:
        errors.append("状态应为 {}，实际为 {}".format(expected_status, case.get("status")))
    if not case.get("id"):
        errors.append("缺少案例编号")
    elif not ID_RE.match(case["id"]):
        errors.append("案例编号格式非法: {}".format(case["id"]))
    if not case.get("name"):
        errors.append("形状名为空")
    if case.get("v2"):
        title_match = re.match(r"^#\s+([CD]-\d{3,})\s+(.+)$", case["text"].splitlines()[case["title_index"]])
        if not title_match:
            errors.append("v2 标题必须写成「# <编号> <形状名>」")
        else:
            if title_match.group(1) != case["id"] or title_match.group(2).strip() != case["name"]:
                errors.append("v2 标题与元数据 id/name 不一致")
        for key in ("id", "name", "scope", "project", "status", "confidence",
                    "source", "created_at", "updated_at"):
            if key not in case["meta"]:
                errors.append("v2 缺少必填元数据: {}".format(key))
    if case.get("scope") not in SCOPES:
        errors.append("scope 非法: {}".format(case.get("scope")))
    if case.get("scope") == "project":
        if not case.get("project"):
            errors.append("scope=project 时必须提供 project")
        elif not PROJECT_RE.match(str(case["project"])):
            errors.append("project 名称非法: {}".format(case["project"]))
    elif case.get("project"):
        errors.append("scope=global 时 project 必须为 null")
    if case.get("status") not in STATUSES:
        errors.append("status 非法: {}".format(case.get("status")))
    if case.get("confidence") not in CONFIDENCES:
        errors.append("confidence 非法: {}".format(case.get("confidence")))
    if case.get("v2") and case.get("source") not in SOURCES:
        errors.append("source 非法: {}".format(case.get("source")))
    if case.get("v2") and case.get("source") is None:
        errors.append("v2 缺少 source")
    created = parse_time(case.get("created_at"))
    updated = parse_time(case.get("updated_at"))
    if case.get("created_at") and created is None:
        errors.append("created_at 不是合法日期: {}".format(case.get("created_at")))
    if case.get("updated_at") and updated is None:
        errors.append("updated_at 不是合法日期: {}".format(case.get("updated_at")))
    if created and updated and updated < created:
        errors.append("updated_at 早于 created_at")
    if case.get("v2") and created is None:
        errors.append("v2 缺少合法 created_at")
    if case.get("v2") and updated is None:
        errors.append("v2 缺少合法 updated_at")
    if case.get("hit_count") is not None:
        if not isinstance(case["hit_count"], int) or case["hit_count"] < 0:
            errors.append("hit_count 必须是非负整数")
    for label in ("信号", "事故", "根因", "红线"):
        if not (case["fields"].get(label) or "").strip():
            errors.append("案例缺少非空字段: {}".format(label))
    if case.get("variant_index") is None:
        errors.append("案例缺少 *变体* 小节")
    redline = case.get("redline") or ""
    redline_len = len(redline.strip())
    if case.get("v2") and redline_len > 30:
        if str(case.get("legacy_redline") or "").lower() == "true":
            if enforce_exceptions:
                if ledger_error:
                    errors.append("legacy_redline 例外台账不可用: " + ledger_error)
                elif exceptions is None:
                    errors.append("legacy_redline 缺少外部例外台账")
                else:
                    entry = exceptions.get(case.get("id"))
                    if not entry:
                        errors.append("legacy_redline 未绑定外部例外台账: {}".format(
                            case.get("id")))
                    else:
                        exception_errors, exception_warnings = validate_redline_exception(
                            case, entry, staging=casebook, legacy_origin=legacy_origin,
                            expected_batch=expected_batch)
                        errors.extend(exception_errors)
                        warnings.extend(exception_warnings)
                        if not exception_errors:
                            warnings.append(
                                "WARN: {} redline length={} (>30, legacy_redline, ledger matched)".format(
                                    case.get("id"), redline_len))
            else:
                warnings.append("WARN: {} redline length={} (>30, legacy_redline)".format(
                    case.get("id"), redline_len))
        else:
            errors.append("红线实际长度={}（要求≤30，去首尾空白后含空格标点）".format(redline_len))
    elif case.get("legacy") and redline_len > 30:
        warnings.append("WARN: {} redline length={} (>30)".format(case.get("id"), redline_len))
    if case.get("related"):
        for target in case["related"]:
            if not RELATED_ID_RE.match(target):
                errors.append("related 引用格式非法: {}".format(target))
    if case.get("playbook"):
        playbook = str(case["playbook"])
        if not playbook.startswith("playbooks/") or ".." in playbook.split("/"):
            errors.append("playbook 必须是 playbooks/ 下的相对路径: {}".format(playbook))
        elif casebook and not os.path.exists(os.path.join(casebook, playbook)):
            message = "{} playbook -> {} not found".format(case.get("id"), playbook)
            if case.get("v2"):
                errors.append(message)
            else:
                warnings.append("WARN: " + message)
    try:
        from check_skill import find_abs_paths
        if find_abs_paths(case["text"]):
            errors.append("案例含机器绝对路径，拒绝写入")
    except ImportError:
        pass
    return errors, warnings


def parse_index_text(text):
    lines = text.splitlines()
    header_index = None
    header = ""
    for index, line in enumerate(lines):
        if line.lstrip().startswith("|") and "编号" in line and "详情" in line:
            header_index = index
            header = line
            break
    is_v2 = bool(re.search(r"\|\s*scope\s*\|", header) and re.search(r"\|\s*status\s*\|", header))
    rows = []
    if header_index is not None:
        for line in lines[header_index + 1:]:
            stripped = line.strip()
            if stripped.startswith("**对账行**"):
                break
            if not stripped.startswith("|"):
                continue
            if re.match(r"^\s*\|[\s:|-]+\|\s*$", stripped):
                continue
            cells = [cell.replace("\\|", "|").strip()
                     for cell in re.split(r"(?<!\\)\|", stripped)[1:-1]]
            if not cells or not re.match(r"^[CD]-\d+$", cells[0]):
                continue
            if is_v2:
                if len(cells) < 7:
                    continue
                cid, name, signal, redline, scope, status, detail = cells[:7]
            else:
                if len(cells) < 5:
                    continue
                cid, name, signal, redline, detail = cells[:5]
                scope, status = "global", "provisional"
            link = LINK_RE.search(detail)
            path = link.group(2).strip() if link else ""
            rows.append({
                "id": cid.strip(), "name": name.strip(), "signal": signal.strip(),
                "redline": redline.strip(), "scope": scope.strip(),
                "status": status.strip(), "path": path.replace("\\", "/"),
                "project": None, "tags": [],
            })
    ledger = next((line for line in lines if line.startswith("**对账行**")), "")
    health = next((line for line in lines if line.startswith("**健康行**")), "")
    chain = next((line for line in lines if line.startswith("**转正链**")), "")
    return {
        "text": text, "is_v2": is_v2, "header": header, "rows": rows,
        "ledger": ledger, "health": health, "chain": chain,
    }


def parse_index_file(path):
    return parse_index_text(read_text(path))


def index_row_from_case(case):
    path = case.get("file") or os.path.basename(case.get("path", ""))
    return {
        "id": case.get("id") or "",
        "name": collapse(case.get("name")),
        "signal": collapse(case.get("signal")),
        "redline": collapse(case.get("redline")),
        "scope": case.get("scope") or "global",
        "status": case.get("status") or "provisional",
        "path": "cases/" + path,
    }


def sort_rows(rows):
    def key(row):
        match = re.search(r"(\d+)$", row.get("id", ""))
        return (int(match.group(1)) if match else 10 ** 9, row.get("id", ""))
    return sorted(rows, key=key)


def render_index(rows, ledger_note="rebuild", chain="无", when=None):
    when = when or now_iso()
    lines = [
        "# CASEBOOK v2 · 00_index",
        "",
        "> 索引 v2：单一扁平表；provisional 同表可检索；历史链在 archive/ledger-history.md。",
        "",
        "| 编号 | 形状名 | 信号（什么现象=踩了这个坑） | 红线（新案≤30字） | scope | status | 详情 |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in sort_rows(rows):
        cells = [
            row.get("id", ""), collapse(row.get("name")),
            collapse(row.get("signal")), collapse(row.get("redline")),
            row.get("scope", "global"), row.get("status", "provisional"),
            "[{}]({})".format(row.get("id", ""), row.get("path", "")),
        ]
        cells = [cell.replace("|", "\\|") for cell in cells]
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend([
        "",
        "**对账行**：索引条目数 = {0} = 详情文件数（不含 _drafts/）= {0}。"
        "最后核对：{1}（{2}）".format(len(rows), when, ledger_note),
        "**转正链**：{}".format(chain or "无"),
        "",
    ])
    return "\n".join(lines)


def compare_rows(existing_rows, generated_rows):
    diffs = []
    if len(existing_rows) != len(generated_rows):
        diffs.append("row count {} != {}".format(len(existing_rows), len(generated_rows)))
    existing = {row.get("id"): row for row in existing_rows}
    generated = {row.get("id"): row for row in generated_rows}
    for cid in sorted(set(existing) | set(generated)):
        if cid not in existing:
            diffs.append("missing row: {}".format(cid))
            continue
        if cid not in generated:
            diffs.append("extra row: {}".format(cid))
            continue
        for key in ("name", "signal", "redline", "scope", "status", "path"):
            if existing[cid].get(key) != generated[cid].get(key):
                diffs.append("{} {}: {!r} != {!r}".format(
                    cid, key, existing[cid].get(key), generated[cid].get(key)))
    return diffs


def ledger_history_text(index_text):
    index = parse_index_text(index_text)
    ledger = index["ledger"]
    history = []
    if "此前" in ledger:
        after = ledger.split("此前", 1)[1]
        for part in after.split("此前"):
            text = part.strip()
            if text:
                history.append("- " + text)
    if index["health"]:
        history.append("")
        history.append("## 旧健康行")
        history.append("")
        history.append(index["health"].strip())
    if not history:
        return ""
    return "\n".join([
        "# Ledger History",
        "",
        "> 由 rebuild-index --migrate-history 生成；原文按顺序保存，不编辑。",
        "> 生成时间：{}".format(now_iso()),
        "",
        "## 旧对账历史",
        "",
    ] + history) + "\n"


def active_rows(rows):
    return [row for row in rows if row.get("status") in ACTIVE_STATUSES]


def split_query(query):
    text = (query or "").strip().lower()
    ascii_words = re.findall(r"[a-z0-9_]+", text)
    cjk_runs = re.findall(r"[\u3400-\u9fff]+", text)
    grams = set()
    for run in cjk_runs:
        for size in (2, 3):
            for index in range(0, len(run) - size + 1):
                grams.add(run[index:index + size])
    return text, ascii_words, grams


def score_row(row, query):
    text, words, grams = split_query(query)
    if not text:
        return 0, []
    matched = []
    score = 0
    fields = {
        "name": row.get("name", "").lower(),
        "signal": row.get("signal", "").lower(),
        "redline": row.get("redline", "").lower(),
        "tags": " ".join(row.get("tags") or []).lower(),
    }
    weights = {"signal": 10, "name": 8, "tags": 6, "redline": 4}
    hits_2 = set()
    hits_3 = set()
    for field, value in fields.items():
        field_score = 0
        if text and text in value:
            field_score = weights[field]
        else:
            for gram in grams:
                if gram in value:
                    if len(gram) == 3:
                        hits_3.add(gram)
                        field_score += 2
                    else:
                        hits_2.add(gram)
                        field_score += 1
            field_score = min(field_score, weights[field])
        if field_score:
            score += field_score
            matched.append(field)
    exact_id = text == row.get("id", "").lower()
    if exact_id:
        score += 5
        matched.append("id")
    qualified = exact_id
    if text and any(text in value for value in fields.values()):
        qualified = True
    elif hits_3:
        qualified = True
    elif len(hits_2) >= 2:
        qualified = True
    if not qualified:
        return 0, []
    return score, matched


def rank_rows(rows, query, limit=5, include_inactive=False, project=None,
              scope="all", casebook=None):
    candidates = []
    for row in rows:
        if not include_inactive and row.get("status") not in ACTIVE_STATUSES:
            continue
        row_scope = row.get("scope", "global")
        row_project = row.get("project")
        if scope == "global" and row_scope != "global":
            continue
        if scope == "project":
            if not project or row_scope != "project" or row_project != project:
                continue
        elif project:
            if row_scope == "project" and row_project != project:
                continue
        else:
            if row_scope != "global":
                continue
        score, matched = score_row(row, query)
        if score <= 0:
            continue
        if row.get("status") == "verified":
            score += 2
        if row_scope == "project" and project and row_project == project:
            score += 3
        if row.get("status") in ("superseded", "archived"):
            score -= 5
        path = os.path.join(casebook or "", row.get("path", "").replace("/", os.sep))
        try:
            mtime = os.path.getmtime(path) if path and os.path.exists(path) else 0
        except OSError:
            mtime = 0
        candidates.append({
            "id": row.get("id"), "name": row.get("name"),
            "scope": row_scope, "project": row_project,
            "status": row.get("status"), "path": row.get("path"),
            "score": score, "matched": matched, "_mtime": mtime,
        })
    candidates.sort(key=lambda item: (
        -item["score"],
        0 if item["status"] == "verified" else 1,
        0 if item.get("scope") == "project" and project and item.get("project") == project else 1,
        -item["_mtime"],
        item["id"] or "",
    ))
    for item in candidates:
        item.pop("_mtime", None)
    return candidates[:max(1, int(limit))]
