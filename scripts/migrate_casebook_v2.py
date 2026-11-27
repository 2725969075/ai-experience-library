#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""migrate_casebook_v2.py — Phase 5 staging migration (never writes the source).

Plan:
  python scripts/migrate_casebook_v2.py --plan-c --source <real> \
    --output <c-decisions.json> --migration-time <ISO>

Apply:
  python scripts/migrate_casebook_v2.py --apply --source <real> --target <staging> \
    --c-decisions <json> --d-decisions <json> --migration-time <ISO> \
    --artifacts <dir> --worksheet-c <md> --worksheet-d <md>
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import casebook_model as model

PY = sys.executable
MANAGE = os.path.join(HERE, "manage_casebook.py")
CHECK = os.path.join(HERE, "check_casebook.py")
MANIFEST = os.path.join(HERE, "casebook_manifest.py")
SEED_RULES = os.path.join(ROOT, "assets", "casebook_seed", "Rules_Structure.md")
SCOPES = ("global", "project")
STATUSES = ("provisional", "verified", "superseded", "archived")
CONFIDENCES = ("low", "medium", "high")
SOURCES = ("user_correction", "self_detected", "execution_failure",
           "successful_method", "task_retrospective", "knowledge_update")
ACTIONS = ("new_case", "link_archive", "archive_only", "blocked")


class MigrationError(Exception):
    pass


def read_raw(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def write_raw(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def split_case(text):
    lines = text.splitlines(keepends=True)
    title_index = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if title_index is None:
        raise MigrationError("缺少一级标题")
    meta_start = None
    for index in range(title_index + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith(">"):
            meta_start = index
            break
        if stripped:
            break
    if meta_start is None:
        raise MigrationError("缺少 legacy 元数据块")
    meta_end = meta_start
    while meta_end < len(lines) and lines[meta_end].strip().startswith(">"):
        meta_end += 1
    return {
        "lines": lines,
        "title_index": title_index,
        "meta_start": meta_start,
        "meta_end": meta_end,
        "prefix": lines[:meta_start],
        "meta": lines[meta_start:meta_end],
        "suffix": lines[meta_end:],
    }


def meta_map(meta_lines):
    result = {}
    for line in meta_lines:
        match = re.match(r"^>\s*([^：:]+)[：:]\s*(.*?)\s*$", line.strip())
        if match:
            result[match.group(1).strip()] = match.group(2)
    return result


def file_no_meta_hash(text):
    parts = split_case(text)
    return sha_text("".join(parts["prefix"] + parts["suffix"]))


def sections_hash(text):
    parts = split_case(text)
    return sha_text("".join(parts["prefix"][parts["title_index"] + 1:] + parts["suffix"]))


def extract_field(text, label):
    match = re.search(r"\*\*" + label + r"\*\*[：:](.*?)(?=\n\*\*|\n---|\n\*变体\*)", text, re.S)
    return re.sub(r"\s+", " ", match.group(1)).strip() if match else ""


def earliest_date(text):
    dates = re.findall(r"20\d{2}-\d{2}-\d{2}", text)
    return min(dates) if dates else None


def title_name(text):
    for line in text.splitlines():
        if line.startswith("# "):
            value = line[2:].strip()
            match = re.match(r"^[CD]-\d{3,}\s+(.+)$", value)
            return match.group(1).strip() if match else value
    raise MigrationError("缺少标题")


def clean_tag(value):
    value = re.sub(r"[§]", "", value or "")
    value = re.sub(r"^[A-Z]\s+", "", value)
    value = re.sub(r"[（(].*", "", value)
    return value.strip()[:20]


def choose_family(legacy, decision):
    return decision.get("family") or legacy.get("家族") or None


def metadata_values(case_id, name, scope, project, status, confidence, source,
                    created_at, updated_at, hit_count, tags, related, playbook,
                    family, legacy_redline):
    values = {
        "schema": "2", "id": case_id, "name": name, "scope": scope,
        "project": project or "null", "status": status, "confidence": confidence,
        "source": source, "created_at": created_at, "updated_at": updated_at,
        "hit_count": str(hit_count), "tags": ", ".join(tags) if tags else "null",
        "related": ", ".join(related) if related else "null",
        "playbook": playbook or "null",
    }
    if family:
        values["family"] = family
    if legacy_redline:
        values["legacy_redline"] = "true"
    return values


def render_meta_block(values):
    return "\n".join(model.render_meta(values)) + "\n"


def replace_meta(text, values):
    parts = split_case(text)
    return "".join(parts["prefix"]) + render_meta_block(values) + "".join(parts["suffix"])


def build_new_c(d_text, new_id, name, values):
    parts = split_case(d_text)
    title = "# {} {}\n".format(new_id, name)
    body_prefix = "".join(parts["prefix"][parts["title_index"] + 1:])
    suffix = "".join(parts["suffix"])
    return title + body_prefix + render_meta_block(values) + suffix


def validate_enums(scope, status, confidence, source):
    if scope not in SCOPES:
        raise MigrationError("scope 非法: " + str(scope))
    if status not in STATUSES:
        raise MigrationError("status 非法: " + str(status))
    if confidence not in CONFIDENCES:
        raise MigrationError("confidence 非法: " + str(confidence))
    if source not in SOURCES:
        raise MigrationError("source 非法: " + str(source))


def plan_c(source, migration_time, output):
    source = os.path.abspath(os.path.expanduser(source))
    case_dir = os.path.join(source, "cases")
    files = sorted(name for name in os.listdir(case_dir)
                   if name.startswith("C-") and name.endswith(".md"))
    decisions = []
    for name in files:
        path = os.path.join(case_dir, name)
        text = read_raw(path)
        parts = split_case(text)
        legacy = meta_map(parts["meta"])
        case_id = legacy.get("id") or name.split("_", 1)[0]
        name_value = title_name(text)
        body = "".join(parts["suffix"])
        created = earliest_date(body) or migration_time[:10]
        created_source = "body_date" if earliest_date(body) else "migration_date"
        family = legacy.get("家族") or None
        family_short = clean_tag(family) if family else "未分类"
        redline = extract_field(body, "红线")
        redline_len = len(redline.strip())
        related = sorted(set(re.findall(r"\bC-\d{3,}\b", extract_field(body, "参见"))))
        playbook_match = re.search(r"(playbooks/[^\s)）\]`]+)", extract_field(body, "操作知识"))
        playbook = playbook_match.group(1).rstrip("/.,，。") if playbook_match else None
        if playbook and not os.path.exists(os.path.join(source, playbook)):
            playbook = None
        try:
            hit = int(legacy.get("命中次数", "0"))
        except ValueError:
            hit = 0
        decisions.append({
            "id": case_id,
            "name": name_value,
            "family": family,
            "scope": "global",
            "status": "provisional",
            "confidence": "low",
            "source": "task_retrospective",
            "source_inferred": True,
            "created_at": created,
            "created_at_source": created_source,
            "tags": ["legacy", family_short],
            "related": related,
            "playbook": playbook,
            "hit_count": hit,
            "redline_len": redline_len,
            "legacy_redline": redline_len > 30,
            "body_hash_before": file_no_meta_hash(text),
            "rationale": "保守默认：provisional/low/global/task_retrospective；产品负责人抽查后可调整。",
        })
    payload = {
        "schema": "ai-experience-library-phase5-c-decisions-v1",
        "source_casebook": source,
        "migration_time": migration_time,
        "c_cases": decisions,
    }
    write_raw(output, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print("PLAN_C cases={} output={}".format(len(decisions), output))
    return 0


def load_decisions(path, key, expected):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise MigrationError("决策文件不可读：{}".format(error))
    items = data.get(key)
    if not isinstance(items, list):
        raise MigrationError("决策文件缺少 {}".format(key))
    ids = [item.get("id") for item in items if isinstance(item, dict)]
    if len(ids) != expected or len(set(ids)) != expected:
        raise MigrationError("{} 数量/唯一性不符：期望 {}，实际 {}".format(key, expected, len(ids)))
    return data, items


def run(cmd, timeout=120):
    result = subprocess.run(cmd, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=timeout,
                            creationflags=CREATE_NO_WINDOW)
    return result


def render_c_worksheet(path, migration_time, records):
    lines = [
        "# Phase 5 C 迁移工作表（真实库 staging）",
        "",
        "> 31 条旧 C 的迁移结果。`updated_at` 全部为同一个迁移时间（补充②）。",
        "> 本表是真实库 staging；测试库同号 C-001~C-031 是另一份副本。",
        "> `legacy_redline=true` 表示保留旧长红线，checker 只 WARN；不是新写案例的豁免。",
        "",
        "| ID | 名称 | scope | status | confidence | source | created_at | created_at_source | updated_at | tags | related | playbook | hit_count | legacy_redline | body_hash_before | body_hash_after | equal |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for item in records:
        c = item["decision"]
        lines.append("| {id} | {name} | {scope} | {status} | {confidence} | {source} | {created} | {csrc} | {updated} | {tags} | {related} | {playbook} | {hit} | {lr} | {before} | {after} | {equal} |".format(
            id=c["id"], name=c["name"], scope=c["scope"], status=c["status"],
            confidence=c["confidence"], source=c["source"], created=c["created_at"],
            csrc=c["created_at_source"], updated=migration_time,
            tags=", ".join(c.get("tags") or []), related=", ".join(c.get("related") or []),
            playbook=c.get("playbook") or "", hit=c.get("hit_count", 0),
            lr="true" if item.get("legacy_redline") else "false",
            before=item["before"][:16], after=item["after"][:16],
            equal="OK" if item["before"] == item["after"] else "MISMATCH"))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("WORKSHEET_C", path)


def render_d_worksheet(path, records):
    lines = [
        "# Phase 5 D 分类工作表（逐文件复核 · 真实库 staging）",
        "",
        "> 16 条 D 的逐文件复核结果，随 staging 交付，待产品负责人核对 16 行后才进入切换确认。",
        "> 编号口径：C-001~C-031 为真实库旧案例；C-032~C-042 为真实库 staging 新编号；测试库同号不同物。",
        "> 正文段哈希：D 原文与新 C 的正文段必须相等；D 归档原字节不变。",
        "",
        "| ID | 形状名 | 当前元数据 | 证据 | 重叠 | 最终动作 | 目标/新 C | status/confidence/source | legacy_redline | D_body_hash | new_C_body_hash | equal | 理由 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for item in records:
        d = item["decision"]
        lines.append("| {id} | {name} | {meta} | {ev} | {ov} | {action} | {target} | {scs} | {lr} | {dh} | {ch} | {eq} | {why} |".format(
            id=d["id"], name=item["name"], meta=d.get("current_meta", ""),
            ev=d.get("evidence", ""), ov=d.get("overlap", ""), action=d["action"],
            target=d.get("new_id") or ", ".join(d.get("targets") or []),
            scs="{}/{}/{}".format(d.get("status", "-"), d.get("confidence", "-"),
                                 d.get("source", "-")),
            lr="true" if item.get("legacy_redline") else "false",
            dh=item.get("d_hash", "")[:16], ch=item.get("c_hash", "")[:16],
            eq=item.get("equal", "-"),
            why=d.get("rationale", "")[:80]))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("WORKSHEET_D", path)


def apply_migration(source, target, c_decisions, d_decisions, migration_time, artifacts,
                    worksheet_c, worksheet_d):
    source = os.path.abspath(os.path.expanduser(source))
    target = os.path.abspath(os.path.expanduser(target))
    if not os.path.isdir(source):
        raise MigrationError("source 不存在")
    if os.path.exists(target):
        raise MigrationError("target 已存在，拒绝覆盖：{}".format(target))
    os.makedirs(artifacts, exist_ok=True)
    _, c_items = load_decisions(c_decisions, "c_cases", 31)
    _, d_items = load_decisions(d_decisions, "d_cases", 16)
    c_ids = {item["id"] for item in c_items}
    d_ids = {item["id"] for item in d_items}
    source_c = {name.split("_", 1)[0] for name in os.listdir(os.path.join(source, "cases"))
                if name.startswith("C-") and name.endswith(".md")}
    source_d = {name.split("_", 1)[0] for name in os.listdir(os.path.join(source, "cases", "_drafts"))
                if name.startswith("D-") and name.endswith(".md")}
    if c_ids != source_c:
        raise MigrationError("C 决策与源 C 不一致")
    if d_ids != source_d:
        raise MigrationError("D 决策与源 D 不一致")
    # Validate new IDs and targets before copying.
    new_ids = []
    for item in d_items:
        validate_enums(item.get("scope", "global"), item.get("status", "provisional"),
                       item.get("confidence", "low"), item.get("source", "execution_failure"))
        if item["action"] not in ACTIONS:
            raise MigrationError("D 动作非法: " + item["action"])
        if item["action"] == "new_case":
            new_id = item.get("new_id")
            if not new_id or not re.match(r"^C-\d{3,}$", new_id):
                raise MigrationError("new_case 缺少合法 new_id: " + str(item.get("id")))
            new_ids.append(new_id)
    if len(set(new_ids)) != len(new_ids):
        raise MigrationError("new_id 重复")
    max_old = max(int(cid.split("-")[1]) for cid in c_ids)
    if any(int(nid.split("-")[1]) <= max_old for nid in new_ids):
        raise MigrationError("new_id 必须大于旧 C 最大编号")
    shutil.copytree(source, target)
    c_records = []
    for item in c_items:
        cid = item["id"]
        name = next(n for n in os.listdir(os.path.join(source, "cases"))
                    if n.startswith(cid + "_") and n.endswith(".md"))
        src_path = os.path.join(source, "cases", name)
        dst_path = os.path.join(target, "cases", name)
        text = read_raw(src_path)
        parts = split_case(text)
        legacy = meta_map(parts["meta"])
        body = "".join(parts["suffix"])
        redline_len = len(extract_field(body, "红线").strip())
        legacy_redline = redline_len > 30
        validate_enums(item["scope"], item["status"], item["confidence"], item["source"])
        values = metadata_values(cid, item["name"], item["scope"], item.get("project"),
                                 item["status"], item["confidence"], item["source"],
                                 item["created_at"], migration_time, int(item.get("hit_count", 0)),
                                 item.get("tags") or [], item.get("related") or [],
                                 item.get("playbook"), choose_family(legacy, item),
                                 legacy_redline)
        new_text = replace_meta(text, values)
        write_raw(dst_path, new_text)
        before = file_no_meta_hash(text)
        after = file_no_meta_hash(new_text)
        if before != after:
            raise MigrationError("{} 正文哈希改变：{} != {}".format(cid, before, after))
        c_records.append({
            "decision": item, "name": name, "before": before, "after": after,
            "full_before": sha_file(src_path), "full_after": sha_text(new_text),
            "legacy_redline": legacy_redline, "redline_len": redline_len,
        })
    d_records = []
    # Create all new C first so link targets exist.
    for item in d_items:
        if item["action"] != "new_case":
            continue
        did = item["id"]
        name = next(n for n in os.listdir(os.path.join(target, "cases", "_drafts"))
                    if n.startswith(did + "_") and n.endswith(".md"))
        d_path = os.path.join(target, "cases", "_drafts", name)
        d_text = read_raw(d_path)
        d_name = title_name(d_text)
        d_family = meta_map(split_case(d_text)["meta"]).get("家族") or None
        body = "".join(split_case(d_text)["suffix"])
        redline_len = len(extract_field(body, "红线").strip())
        legacy_redline = redline_len > 30
        created = item.get("created_at") or earliest_date(body) or migration_time[:10]
        cid = item["new_id"]
        values = metadata_values(cid, d_name, item.get("scope", "global"),
                                 item.get("project"), item.get("status", "provisional"),
                                 item.get("confidence", "low"), item["source"], created,
                                 migration_time, int(item.get("hit_count", 0)),
                                 item.get("tags") or [], item.get("related") or [],
                                 item.get("playbook"), choose_family({"家族": d_family}, item),
                                 legacy_redline)
        new_text = build_new_c(d_text, cid, d_name, values)
        dst_c = os.path.join(target, "cases", "{}_{}.md".format(cid, model.safe_name(d_name)))
        if os.path.exists(dst_c):
            raise MigrationError("新 C 文件冲突: " + dst_c)
        write_raw(dst_c, new_text)
        d_hash = sections_hash(d_text)
        c_hash = sections_hash(new_text)
        if d_hash != c_hash:
            raise MigrationError("{} 正文段哈希改变".format(did))
        d_records.append({
            "decision": item, "name": d_name, "d_hash": d_hash, "c_hash": c_hash,
            "equal": "OK", "legacy_redline": legacy_redline,
        })
    # Archive / link / leave every D.
    for item in d_items:
        did = item["id"]
        name = next(n for n in os.listdir(os.path.join(target, "cases", "_drafts"))
                    if n.startswith(did + "_") and n.endswith(".md"))
        src = os.path.join(target, "cases", "_drafts", name)
        if item["action"] == "blocked":
            continue
        archive_dir = os.path.join(target, "archive", "drafts")
        os.makedirs(archive_dir, exist_ok=True)
        dst = os.path.join(archive_dir, name)
        before = sha_file(src)
        shutil.move(src, dst)
        after = sha_file(dst)
        if before != after:
            raise MigrationError("{} 归档哈希改变".format(did))
        if item["action"] != "new_case":
            d_records.append({
                "decision": item, "name": title_name(read_raw(dst)),
                "d_hash": "", "c_hash": "", "equal": "-",
                "legacy_redline": False,
            })
    # Rules + drafts README.
    rules = os.path.join(target, "Rules_Structure.md")
    if os.path.isfile(rules):
        os.makedirs(os.path.join(target, "archive"), exist_ok=True)
        shutil.copy2(rules, os.path.join(target, "archive", "Rules_Structure-legacy.md"))
    shutil.copy2(SEED_RULES, rules)
    drafts_readme = os.path.join(target, "cases", "_drafts", "README.md")
    Path(drafts_readme).write_text(
        "# _drafts/\n\n当前草稿数：0\n\nPhase 5 已将 D-005~D-020 归档到 `archive/drafts/`；不再新建 D-。\n",
        encoding="utf-8")
    # Rebuild v2 index and check.
    rebuild = run([PY, MANAGE, "rebuild-index", "--casebook", target,
                   "--write", "--migrate-history"], timeout=180)
    if rebuild.returncode != 0:
        raise MigrationError("索引重建失败：{}".format((rebuild.stdout + rebuild.stderr)[-1200:]))
    strict = run([PY, CHECK, "--casebook", target, "--mode", "strict"], timeout=120)
    auto = run([PY, CHECK, "--casebook", target, "--mode", "auto"], timeout=120)
    if strict.returncode != 0 or auto.returncode != 0:
        raise MigrationError("staging 校验失败：strict={} auto={} {}".format(
            strict.returncode, auto.returncode, (strict.stdout + strict.stderr)[-1200:]))
    cases = [name for name in os.listdir(os.path.join(target, "cases"))
             if name.startswith("C-") and name.endswith(".md")]
    archived = [name for name in os.listdir(os.path.join(target, "archive", "drafts"))
                if name.startswith("D-") and name.endswith(".md")]
    drafts = [name for name in os.listdir(os.path.join(target, "cases", "_drafts"))
              if name.startswith("D-") and name.endswith(".md")]
    index_text = Path(target, "00_index.md").read_text(encoding="utf-8")
    index_rows = len([line for line in index_text.splitlines() if line.startswith("| C-")])
    identity = {
        "c_count": len(cases), "d_archived": len(archived),
        "index_rows": index_rows, "drafts_remaining": len(drafts),
        "expected": {"c_count": 42, "d_archived": 16, "index_rows": 42, "drafts_remaining": 0},
    }
    identity["ok"] = all(identity[key] == identity["expected"][key] for key in identity["expected"])
    manifest = run([PY, MANIFEST, "--casebook", target, "--output",
                    os.path.join(artifacts, "staging-manifest.json")], timeout=120)
    if manifest.returncode != 0:
        raise MigrationError("staging manifest 失败")
    body = {
        "schema": "ai-experience-library-phase5-body-hashes-v1",
        "migration_time": migration_time,
        "c_cases": c_records,
        "d_cases": d_records,
        "identity": identity,
    }
    write_raw(os.path.join(artifacts, "body-hashes.json"),
              json.dumps(body, ensure_ascii=False, indent=2) + "\n")
    write_raw(os.path.join(artifacts, "migration-identity.json"),
              json.dumps(identity, ensure_ascii=False, indent=2) + "\n")
    write_raw(os.path.join(artifacts, "check-strict.log"), strict.stdout + strict.stderr)
    write_raw(os.path.join(artifacts, "check-auto.log"), auto.stdout + auto.stderr)
    render_c_worksheet(worksheet_c, migration_time, c_records)
    render_d_worksheet(worksheet_d, d_records)
    print("STAGING", target)
    print("IDENTITY", json.dumps(identity, ensure_ascii=False))
    print("ARTIFACTS", artifacts)
    if not identity["ok"]:
        print("P5-6_MISMATCH 需要重算并说明")
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description="Phase 5 staging migration")
    parser.add_argument("--plan-c", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--source", required=True)
    parser.add_argument("--target")
    parser.add_argument("--output")
    parser.add_argument("--c-decisions")
    parser.add_argument("--d-decisions")
    parser.add_argument("--migration-time")
    parser.add_argument("--artifacts")
    parser.add_argument("--worksheet-c")
    parser.add_argument("--worksheet-d")
    args = parser.parse_args()
    try:
        if args.plan_c:
            migration_time = args.migration_time or datetime.datetime.now().astimezone().isoformat(timespec="seconds")
            if not args.output:
                raise MigrationError("--plan-c 需要 --output")
            return plan_c(args.source, migration_time, args.output)
        if args.apply:
            for name in ("target", "c_decisions", "d_decisions", "migration_time",
                         "artifacts", "worksheet_c", "worksheet_d"):
                if not getattr(args, name):
                    raise MigrationError("--apply 缺少 --" + name.replace("_", "-"))
            return apply_migration(args.source, args.target, args.c_decisions,
                                   args.d_decisions, args.migration_time,
                                   args.artifacts, args.worksheet_c, args.worksheet_d)
        parser.print_help()
        return 2
    except (MigrationError, OSError, ValueError) as error:
        print("FAIL MIGRATE " + str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
