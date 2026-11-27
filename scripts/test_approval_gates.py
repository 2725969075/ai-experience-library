#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Positive/negative tests for the Phase 5 r1 approval gates.

Every fixture is created under a temporary directory.  No test writes to the
real library, the formal staging path, the formal r1 ledger or the candidate
approval files.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import casebook_approval as approval
import casebook_manifest as manifest
import casebook_model as model
import check_casebook
import create_staging
import switch_casebook

BATCH = model.CURRENT_MIGRATION_BATCH
OLD_BATCH = "phase5-20261125"
ACCEPTANCE_IDS = list(approval.R1_ACCEPTANCE_IDS)
LONG_IDS = ["C-{:03d}".format(number) for number in range(101, 124)]
CHECK_APPROVALS = str(HERE / "check_approvals.py")
CHECK_CASEBOOK = str(HERE / "check_casebook.py")

if sys.version_info < (3, 10):
    def _write_text(self, data, encoding=None, errors=None, newline=None):
        with open(str(self), "w", encoding=encoding or "utf-8",
                  errors=errors, newline=newline) as handle:
            handle.write(data)
    Path.write_text = _write_text


def write_text(path, text):
    Path(path).write_text(text, encoding="utf-8", newline="")


def write_json(path, data):
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def sha_file(path):
    return model.sha256_file(str(path))


def case_text(cid, name, redline="先验证再宣称", legacy=False):
    text = check_casebook.make_case_text(cid, name, redline)
    if legacy:
        text = text.replace("> playbook：null\n",
                            "> playbook：null\n> legacy_redline：true\n")
    return text


def build_combined_book(root, formal="PENDING", content_all_accept=False,
                        extra_long=False):
    root = Path(root)
    book = root / "book"
    cases_dir = book / "cases"
    drafts = cases_dir / "_drafts"
    archive = book / "archive" / "drafts"
    for path in (cases_dir, drafts, archive):
        path.mkdir(parents=True, exist_ok=True)
    write_text(drafts / "README.md", "# _drafts/\n\n当前草稿数：0\n")
    protocol = root / "protocol.md"
    write_text(protocol, "# test protocol\n")
    worksheet = root / "worksheet.md"
    write_text(worksheet, "# test worksheet\n")
    old_ledger_path = root / "old-ledger.json"
    write_json(old_ledger_path, {
        "schema": "ai-experience-library-redline-exceptions-v1",
        "migration_batch": OLD_BATCH,
        "entries": [],
    })

    cases = {}
    for cid in ACCEPTANCE_IDS:
        name = "acceptance_sample_" + cid.split("-")[1]
        path = cases_dir / "{}_{}.md".format(cid, name)
        write_text(path, case_text(cid, name))
        cases[cid] = model.parse_case_file(str(path))
    long_cases = {}
    d_cases = {}
    for cid in LONG_IDS:
        name = "long_sample_" + cid.split("-")[1]
        path = cases_dir / "{}_{}.md".format(cid, name)
        write_text(path, case_text(cid, name, "长" * 31, legacy=True))
        long_cases[cid] = model.parse_case_file(str(path))
        did = "D-" + cid.split("-")[1]
        d_name = "draft_sample_" + cid.split("-")[1]
        d_path = archive / "{}_{}.md".format(did, d_name)
        write_text(d_path, case_text(did, d_name, "D 来源长红线"))
        d_cases[cid] = (did, d_path, model.parse_case_file(str(d_path)))
    if extra_long:
        cid = "C-124"
        name = "long_sample_124"
        path = cases_dir / "{}_{}.md".format(cid, name)
        write_text(path, case_text(cid, name, "长" * 31, legacy=True))
        long_cases[cid] = model.parse_case_file(str(path))

    all_cases = list(cases.values()) + list(long_cases.values())
    write_text(book / "00_index.md",
               model.render_index([model.index_row_from_case(case)
                                   for case in all_cases], "test", "无"))

    acceptance = build_acceptance(cases, formal, content_all_accept)
    acceptance_path = root / "acceptance.json"
    write_json(acceptance_path, acceptance)
    ledger = build_ledger(book, long_cases, d_cases, signed=True,
                          old_ledger_path=old_ledger_path)
    ledger_path = root / "ledger.json"
    write_json(ledger_path, ledger)
    binding = {
        scope: {key: manifest.build(str(book), scope)[key]
                for key in ("files", "bytes", "digest")}
        for scope in ("full", "active", "archive")
    }
    binding_path = root / "manifest-binding.json"
    write_json(binding_path, binding)
    return {
        "root": root, "book": book, "cases": cases, "long_cases": long_cases,
        "d_cases": d_cases, "acceptance": acceptance, "acceptance_path": acceptance_path,
        "ledger": ledger, "ledger_path": ledger_path,
        "binding": binding, "binding_path": binding_path,
        "protocol": protocol, "worksheet": worksheet,
        "old_ledger_path": old_ledger_path,
    }


def build_acceptance(cases, formal="PENDING", content_all_accept=False):
    records = []
    for cid in ACCEPTANCE_IDS:
        case = cases[cid]
        redline = (case.get("redline") or "").strip()
        derived = cid in ("C-043", "C-044", "C-045")
        if cid == "C-043":
            derived_from = ["C-020"]
        elif cid == "C-044":
            derived_from = ["C-020"]
        elif cid == "C-045":
            derived_from = ["C-023"]
        else:
            derived_from = None
        if content_all_accept:
            content_decision = "ACCEPT"
            content_status = "ACTIVE"
            reviewed_hash = sha_file(case["path"])
        elif cid == "C-023":
            content_decision = "DEFER"
            content_status = "STALE_PENDING_REREVIEW"
            reviewed_hash = "1" * 64
        else:
            content_decision = "ACCEPT"
            content_status = "ACTIVE"
            reviewed_hash = sha_file(case["path"])
        formal_decision = "ACCEPTED" if formal == "ACCEPTED" else "PENDING"
        signed = formal_decision == "ACCEPTED"
        records.append({
            "case_id": cid,
            "name": case.get("name"),
            "migration_batch": BATCH,
            "change_type": "derived" if derived else "rewritten",
            "derived_from": derived_from,
            "origin_v2_file_sha256": None if derived else "0" * 64,
            "origin_v2_redline_sha256": None if derived else "0" * 64,
            "history_summary": "fixture history",
            "r1_changes": ["fixture change"],
            "binding": {
                "migration_batch": BATCH,
                "case_path": "cases/" + os.path.basename(case["path"]),
                "case_file_sha256": sha_file(case["path"]),
                "redline": redline,
                "redline_length": len(redline),
                "redline_sha256": model.sha256_text(redline),
                "source": case.get("source"),
                "related": list(case.get("related") or []),
            },
            "content_review": {
                "decision": content_decision,
                "reviewer": "fixture-reviewer",
                "reviewed_at": "2026-11-26",
                "status": content_status,
                "case_file_sha256": reviewed_hash,
                "redline_sha256": model.sha256_text(redline),
                "is_formal_approval": False,
                "note": "fixture content review",
            },
            "formal_approval": {
                "decision": formal_decision,
                "approved_by": "fixture-owner-not-a-real-person" if signed else None,
                "approved_at": "2026-11-26T00:00:00+08:00" if signed else None,
                "batch_id": BATCH,
                "bound_case_file_sha256": sha_file(case["path"]),
                "bound_redline_sha256": model.sha256_text(redline),
            },
            "staging_binding": "PENDING_STAGING_CREATION",
            "note": "fixture record",
        })
    accepted = sum(1 for item in records
                   if item["formal_approval"]["decision"] == "ACCEPTED")
    rejected = sum(1 for item in records
                   if item["formal_approval"]["decision"] == "REJECTED")
    deferred = sum(1 for item in records
                   if item["formal_approval"]["decision"] == "DEFERRED")
    pending = len(records) - accepted - rejected - deferred
    if accepted == len(records):
        status = "APPROVED"
    elif rejected:
        status = "REJECTED"
    elif accepted or deferred:
        status = "PARTIAL"
    else:
        status = "PENDING_SIGNATURES"
    content_counts = {
        "accept": sum(1 for item in records
                      if item["content_review"]["decision"] == "ACCEPT"),
        "reject": sum(1 for item in records
                      if item["content_review"]["decision"] == "REJECT"),
        "defer": sum(1 for item in records
                     if item["content_review"]["decision"] == "DEFER"),
        "pending": sum(1 for item in records
                       if item["content_review"]["decision"] == "PENDING"),
        "stale": sum(1 for item in records
                     if item["content_review"]["status"] == "STALE_PENDING_REREVIEW"),
    }
    return {
        "schema": "ai-experience-library-case-acceptance-v1",
        "schema_version": 2,
        "migration_batch": BATCH,
        "status": status,
        "generated_at": "2026-11-26",
        "casebook_label": "fixture",
        "notes": ["fixture only"],
        "summary": {
            "total": len(records),
            "formal": {
                "accepted": accepted, "rejected": rejected,
                "deferred": deferred, "pending": pending,
            },
            "content_review": content_counts,
        },
        "records": records,
    }


def build_ledger(book, long_cases, d_cases, signed=True, old_ledger_path=None):
    cases_manifest = {
        scope: {key: manifest.build(str(book), scope)[key]
                for key in ("files", "bytes", "digest")}
        for scope in ("full", "active", "archive")
    }
    entries = []
    inheritance_records = []
    for cid in sorted(long_cases):
        if cid not in d_cases:
            continue
        case = long_cases[cid]
        did, d_path, d_case = d_cases[cid]
        redline = (case.get("redline") or "").strip()
        case_hash = sha_file(case["path"])
        redline_hash = model.sha256_text(redline)
        entry = {
            "id": cid,
            "class": "B",
            "class_name": "draft_migrated",
            "migration_batch": BATCH,
            "origin_type": "d_draft",
            "origin_id": did,
            "origin_casebook": "staging",
            "origin_path": "archive/drafts/" + os.path.basename(d_path),
            "origin_file_sha256": sha_file(d_path),
            "origin_body_sha256": model.sections_hash_text(d_case),
            "case_path": "cases/" + os.path.basename(case["path"]),
            "case_file_sha256": case_hash,
            "redline_length": len(redline),
            "redline_sha256": redline_hash,
            "approved_by": "fixture-owner-not-a-real-person" if signed else None,
            "approved_at": "2026-11-26T00:00:00+08:00" if signed else None,
            "status": "approved" if signed else "pending_review",
            "reason": "fixture legacy exception",
            "inherited_from": OLD_BATCH,
            "inherited_case_file_sha256": case_hash,
            "inherited_redline_sha256": redline_hash,
            "hash_unchanged": True,
        }
        entries.append(entry)
        inheritance_records.append({
            "case_id": cid,
            "migration_batch": BATCH,
            "case_path": entry["case_path"],
            "inherited_from": OLD_BATCH,
            "old_ledger_sha256": sha_file(old_ledger_path),
            "old_case_file_sha256": case_hash,
            "new_case_file_sha256": case_hash,
            "old_redline_sha256": redline_hash,
            "new_redline_sha256": redline_hash,
            "hash_unchanged": True,
            "decision": ("INHERIT_APPROVED" if signed
                         else "INHERIT_PENDING_PRODUCT_OWNER_SIGNATURE"),
            "approved_by": "fixture-owner-not-a-real-person" if signed else None,
            "approved_at": "2026-11-26T00:00:00+08:00" if signed else None,
        })
    return {
        "schema": "ai-experience-library-redline-exceptions-v2",
        "schema_version": 2,
        "migration_batch": BATCH,
        "created_at": "2026-11-26T00:00:00+08:00" if signed else None,
        "status": "approved" if signed else "pending_product_owner_approval",
        "staging_manifest": {
            "full_digest": cases_manifest["full"]["digest"],
            "active_digest": cases_manifest["active"]["digest"],
            "archive_digest": cases_manifest["archive"]["digest"],
        } if signed else None,
        "notes": ["fixture only"],
        "entries": entries,
        "inheritance": {
            "old_ledger_path": "docs/design/phase5-20261125-redline-exceptions.json",
            "old_ledger_sha256": sha_file(old_ledger_path),
            "rule": "fixture inheritance",
            "records": inheritance_records,
        },
    }


def run_cli(script, args):
    result = subprocess.run([sys.executable, str(script)] + list(args),
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=120)
    return result.returncode, result.stdout + result.stderr


def gate(book, acceptance_path, extra=None):
    args = ["--casebook", str(book), "--acceptance", str(acceptance_path)]
    args.extend(extra or [])
    return run_cli(CHECK_APPROVALS, args)


def check_casebook_cli(book, ledger, protocol, expected_batch=BATCH):
    return run_cli(CHECK_CASEBOOK, [
        "--casebook", str(book), "--mode", "strict",
        "--exceptions", str(ledger), "--protocol", str(protocol),
        "--expected-batch", expected_batch, "--index-rebuild-check",
    ])


def build_authorization(fixture, staging_path, status="APPROVED_FOR_STAGING",
                        authorized=True):
    acceptance_path = fixture["acceptance_path"]
    ledger_path = fixture["ledger_path"]
    return {
        "schema": "ai-experience-library-phase5-batch-approval-v1",
        "migration_batch": BATCH,
        "status": status,
        "generated_at": "2026-11-26",
        "approved_by": "fixture-owner-not-a-real-person",
        "approved_at": "2026-11-26T00:00:00+08:00",
        "binding_status": "READY",
        "staging": {
            "path": str(staging_path),
            "status": "AUTHORIZED" if authorized else "NOT_CREATED",
            "authorized": authorized,
        },
        "manifests": fixture["binding"],
        "redline_exceptions": {
            "path": str(ledger_path),
            "status": "APPROVED",
            "sha256": sha_file(ledger_path),
            "approved": 23,
            "total": 23,
        },
        "case_acceptance": {
            "path": str(acceptance_path),
            "status": "SIGNED",
            "sha256": sha_file(acceptance_path),
            "signed": 7,
            "total": 7,
        },
        "inheritance": {
            "status": "SIGNED",
            "signed": 23,
            "total": 23,
        },
    }


def main():
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="approval-gates-") as temp:
        root = Path(temp)

        # A. PENDING + 6 ACCEPT / 1 DEFER: informal gate passes, formal blocks.
        fixture = build_combined_book(root / "a")
        code, output = gate(fixture["book"], fixture["acceptance_path"])
        check(code == 0 and "APPROVALS OK" in output,
              "PENDING 验收：非正式门禁放行")
        check("C-023" in output and "旧文件哈希" in output,
              "C-023 内容审查过期只告警")
        code, output = gate(fixture["book"], fixture["acceptance_path"],
                            ["--require-accepted"])
        check(code == 1 and "C-023" in output and "PENDING" in output,
              "PENDING 验收：正式门禁阻断并指出 C-023")

        # B. 7/7 ACCEPTED: formal gate passes.
        full = build_combined_book(root / "b", formal="ACCEPTED",
                                   content_all_accept=True)
        code, output = gate(full["book"], full["acceptance_path"],
                            ["--require-accepted"])
        check(code == 0, "7/7 ACCEPTED：正式门禁放行")

        # C. Case hash changed after acceptance.
        tampered = build_combined_book(root / "c", formal="ACCEPTED",
                                       content_all_accept=True)
        target = Path(tampered["cases"]["C-003"]["path"])
        write_text(target, target.read_text(encoding="utf-8") + "\n")
        code, output = gate(tampered["book"], tampered["acceptance_path"],
                            ["--require-accepted"])
        check(code == 1 and "案例文件哈希" in output,
              "验收后案例文件变化：正式门禁阻断")

        # D. Acceptance batch mismatch.
        batch_fixture = build_combined_book(root / "d", formal="ACCEPTED",
                                            content_all_accept=True)
        data = copy.deepcopy(batch_fixture["acceptance"])
        data["migration_batch"] = OLD_BATCH
        for record in data["records"]:
            record["binding"]["migration_batch"] = OLD_BATCH
            record["formal_approval"]["batch_id"] = OLD_BATCH
        batch_path = batch_fixture["root"] / "acceptance-old-batch.json"
        write_json(batch_path, data)
        code, output = gate(batch_fixture["book"], batch_path,
                            ["--require-accepted"])
        check(code == 1 and "批次" in output,
              "验收批次不匹配：正式门禁阻断")

        # E. ACCEPTED without approved_by/approved_at.
        missing = build_combined_book(root / "e", formal="ACCEPTED",
                                      content_all_accept=True)
        data = copy.deepcopy(missing["acceptance"])
        data["records"][0]["formal_approval"]["approved_by"] = None
        data["records"][1]["formal_approval"]["approved_at"] = None
        missing_path = missing["root"] / "acceptance-missing-signature.json"
        write_json(missing_path, data)
        code, output = gate(missing["book"], missing_path,
                            ["--require-accepted"])
        check(code == 1 and "approved_by" in output and "approved_at" in output,
              "ACCEPTED 缺签署主体/时间：正式门禁阻断")

        # F. C-023 DEFER cannot become ACCEPTED even if the formal flag says so.
        defer_formal = build_combined_book(root / "f", formal="ACCEPTED",
                                           content_all_accept=False)
        code, output = gate(defer_formal["book"], defer_formal["acceptance_path"],
                            ["--require-accepted"])
        check(code == 1 and "内容审查不是 ACCEPT" in output
              and "内容审查哈希已过期" in output,
              "C-023 内容审查 DEFER/过期：不能正式 ACCEPTED")

        # G. Full approval + signed ledger + manifest binding passes.
        full_code, full_output = gate(
            full["book"], full["acceptance_path"],
            ["--require-accepted", "--ledger", str(full["ledger_path"]),
             "--manifest-binding", str(full["binding_path"]),
             "--old-ledger", str(full["old_ledger_path"]),
             "--require-signed"])
        check(full_code == 0,
              "7/7 验收 + 23/23 继承 + manifest 全绑定：门禁放行")
        usage_code, usage_output = gate(
            full["book"], full["acceptance_path"], ["--require-signed"])
        check(usage_code == 2 and "--ledger" in usage_output,
              "require-signed 缺台账：用法错误退出 2")

        # H. Unsigned ledger blocks.
        unsigned = build_combined_book(root / "h", formal="ACCEPTED",
                                       content_all_accept=True)
        data = copy.deepcopy(unsigned["ledger"])
        data["status"] = "pending_product_owner_approval"
        data["created_at"] = None
        data["staging_manifest"] = None
        for entry in data["entries"]:
            entry["status"] = "pending_review"
            entry["approved_by"] = None
            entry["approved_at"] = None
        for record in data["inheritance"]["records"]:
            record["decision"] = "INHERIT_PENDING_PRODUCT_OWNER_SIGNATURE"
            record["approved_by"] = None
            record["approved_at"] = None
        unsigned_ledger = unsigned["root"] / "ledger-unsigned.json"
        write_json(unsigned_ledger, data)
        code, output = gate(unsigned["book"], unsigned["acceptance_path"],
                            ["--require-accepted", "--ledger",
                             str(unsigned_ledger),
                             "--old-ledger", str(unsigned["old_ledger_path"]),
                             "--require-signed"])
        check(code == 1 and "未标记 approved" in output,
              "未签署台账：正式门禁阻断")

        # I. Ledger case hash changed.
        hash_fixture = build_combined_book(root / "i")
        ledger_path = hash_fixture["root"] / "ledger-hash.json"
        write_json(ledger_path, hash_fixture["ledger"])
        target = Path(hash_fixture["long_cases"]["C-101"]["path"])
        write_text(target, target.read_text(encoding="utf-8") + "\n")
        code, output = gate(hash_fixture["book"], hash_fixture["acceptance_path"],
                            ["--ledger", str(ledger_path),
                             "--old-ledger", str(hash_fixture["old_ledger_path"]),
                             "--require-signed"])
        check(code == 1 and "案例文件哈希" in output,
              "已签署台账但案例哈希变化：门禁阻断")

        # J. Ledger set changed (extra long case not in ledger).
        set_fixture = build_combined_book(root / "j", extra_long=True)
        code, output = gate(set_fixture["book"], set_fixture["acceptance_path"],
                            ["--ledger", str(set_fixture["ledger_path"]),
                             "--old-ledger", str(set_fixture["old_ledger_path"]),
                             "--require-signed"])
        check(code == 1 and "缺少长红线案例" in output,
              "长红线集合增加：台账集合不一致阻断")

        # K. Ledger batch mismatch.
        batch_ledger_fixture = build_combined_book(root / "k")
        data = copy.deepcopy(batch_ledger_fixture["ledger"])
        data["migration_batch"] = OLD_BATCH
        for entry in data["entries"]:
            entry["migration_batch"] = OLD_BATCH
        for record in data["inheritance"]["records"]:
            record["migration_batch"] = OLD_BATCH
        bad_ledger = batch_ledger_fixture["root"] / "ledger-old-batch.json"
        write_json(bad_ledger, data)
        code, output = gate(batch_ledger_fixture["book"],
                            batch_ledger_fixture["acceptance_path"],
                            ["--ledger", str(bad_ledger),
                             "--old-ledger", str(batch_ledger_fixture["old_ledger_path"]),
                             "--require-signed"])
        check(code == 1 and "批次" in output,
              "例外台账批次不匹配：门禁阻断")

        # L. Inheritance hash tampered.
        inherit_fixture = build_combined_book(root / "l")
        data = copy.deepcopy(inherit_fixture["ledger"])
        data["inheritance"]["records"][0]["new_case_file_sha256"] = "e" * 64
        inherit_ledger = inherit_fixture["root"] / "ledger-inherit.json"
        write_json(inherit_ledger, data)
        code, output = gate(inherit_fixture["book"],
                            inherit_fixture["acceptance_path"],
                            ["--ledger", str(inherit_ledger),
                             "--old-ledger", str(inherit_fixture["old_ledger_path"]),
                             "--require-signed"])
        check(code == 1 and "inheritance" in output and "哈希" in output,
              "继承记录哈希被改：门禁阻断")

        # L2. Old ledger SHA mismatch.
        old_mismatch = build_combined_book(root / "l2")
        code, output = gate(old_mismatch["book"], old_mismatch["acceptance_path"],
                            ["--ledger", str(old_mismatch["ledger_path"]),
                             "--old-ledger", str(old_mismatch["protocol"]),
                             "--require-signed"])
        check(code == 1 and "旧台账 SHA-256" in output,
              "旧台账 SHA 不一致：门禁阻断")

        # L3. Ledger case_path mismatch.
        path_fixture = build_combined_book(root / "l3")
        data = copy.deepcopy(path_fixture["ledger"])
        data["entries"][0]["case_path"] = "cases/C-999.md"
        path_ledger = path_fixture["root"] / "ledger-case-path.json"
        write_json(path_ledger, data)
        code, output = gate(path_fixture["book"], path_fixture["acceptance_path"],
                            ["--ledger", str(path_ledger),
                             "--old-ledger", str(path_fixture["old_ledger_path"]),
                             "--require-signed"])
        check(code == 1 and "case_path" in output,
              "例外条目 case_path 不匹配：门禁阻断")

        # M. Manifest binding mismatch.
        manifest_fixture = build_combined_book(root / "m")
        bad_binding = copy.deepcopy(manifest_fixture["binding"])
        bad_binding["full"]["digest"] = "f" * 64
        bad_binding_path = manifest_fixture["root"] / "bad-binding.json"
        write_json(bad_binding_path, bad_binding)
        code, output = gate(manifest_fixture["book"],
                            manifest_fixture["acceptance_path"],
                            ["--manifest-binding", str(bad_binding_path)])
        check(code == 1 and "manifest" in output,
              "manifest 绑定不一致：门禁阻断")

        # N. Manifest scopes: active excludes archive and _drafts.
        full_manifest = manifest.build(str(fixture["book"]), "full")
        active_manifest = manifest.build(str(fixture["book"]), "active")
        archive_manifest = manifest.build(str(fixture["book"]), "archive")
        active_paths = {item["path"] for item in active_manifest["entries"]}
        archive_paths = {item["path"] for item in archive_manifest["entries"]}
        check(not any(path.startswith("archive/") for path in active_paths),
              "活动 manifest 排除 archive/")
        check(not any(path.startswith("cases/_drafts/") for path in active_paths),
              "活动 manifest 排除 cases/_drafts/")
        check(all(path.startswith("archive/") for path in archive_paths),
              "归档 manifest 只含 archive/")
        check(full_manifest["files"] > active_manifest["files"],
              "全量 manifest 包含活动+归档")

        # O. check_casebook expected_batch gate.
        code, output = check_casebook_cli(full["book"], full["ledger_path"],
                                          full["protocol"])
        check(code == 0, "check_casebook 显式 r1 批次：放行")
        code, output = check_casebook_cli(full["book"], full["ledger_path"],
                                          full["protocol"], expected_batch=OLD_BATCH)
        check(code == 1 and "批次" in output,
              "check_casebook 旧批次期望：阻断")

        # P. Unauthorized staging creation.
        unauthorized_root = root / "p"
        unauthorized_root.mkdir()
        pending_auth = build_authorization(
            full, unauthorized_root / "staging-unauthorized",
            status="PENDING_STAGING_AUTHORIZATION", authorized=False)
        pending_path = unauthorized_root / "authorization-pending.json"
        write_json(pending_path, pending_auth)
        code, output = run_cli(create_staging.__file__, [
            "--candidate", str(full["book"]),
            "--staging", str(unauthorized_root / "staging-unauthorized"),
            "--authorization", str(pending_path),
            "--protocol", str(full["protocol"]),
            "--old-ledger", str(full["old_ledger_path"]),
        ])
        check(code == 1 and "未授权" in output,
              "未授权 staging：创建被拒绝")
        check(not (unauthorized_root / "staging-unauthorized").exists(),
              "未授权 staging：目标目录未创建")

        # Q. Authorized staging creation with all gates satisfied.
        staging_root = root / "q"
        staging_root.mkdir()
        staging_target = staging_root / "staging"
        wrong_path_auth = build_authorization(full, staging_root / "other-path")
        wrong_path = staging_root / "authorization-wrong-path.json"
        write_json(wrong_path, wrong_path_auth)
        code, output = run_cli(create_staging.__file__, [
            "--candidate", str(full["book"]),
            "--staging", str(staging_target),
            "--authorization", str(wrong_path),
            "--protocol", str(full["protocol"]),
            "--old-ledger", str(full["old_ledger_path"]),
        ])
        check(code == 1 and "路径" in output,
              "授权 staging 路径不一致：创建被拒绝")
        check(not staging_target.exists(),
              "授权路径不一致：目标目录未创建")
        authorization = build_authorization(full, staging_target)
        authorization_path = staging_root / "authorization.json"
        write_json(authorization_path, authorization)
        code, output = run_cli(create_staging.__file__, [
            "--candidate", str(full["book"]),
            "--staging", str(staging_target),
            "--authorization", str(authorization_path),
            "--protocol", str(full["protocol"]),
            "--old-ledger", str(full["old_ledger_path"]),
        ])
        check(code == 0 and "STAGING_CREATED" in output,
              "全部条件满足：staging 创建放行")
        check((staging_target / "00_index.md").is_file(),
              "staging 复制后索引存在")
        check(Path(str(staging_target) + ".manifests.json").is_file(),
              "staging manifest 绑定文件已生成")

        # R. switch preflight: all gates composed; content checks stubbed.
        preflight_root = root / "r"
        preflight_root.mkdir()
        real = preflight_root / "real"
        real.mkdir()
        write_text(real / "legacy.txt", "legacy\n")
        backup = preflight_root / "legacy-backup"
        shutil.copytree(real, backup)
        pre_digest = manifest.build(str(real))["digest"]
        approval_data = {
            "migration_batch": BATCH,
            "owner_confirmed": True,
            "spot_checks": [{"id": "C-003", "full_text_ok": True},
                            {"id": "C-020", "full_text_ok": True},
                            {"id": "C-023", "full_text_ok": True}],
            "d_rows_reviewed": 16,
            "d_worksheet_sha256": sha_file(full["worksheet"]),
            "pre_manifest_digest": pre_digest,
            "staging_manifest_digest": full["binding"]["full"]["digest"],
            "staging_active_manifest_digest": full["binding"]["active"]["digest"],
            "staging_archive_manifest_digest": full["binding"]["archive"]["digest"],
            "check_all_pre_exit": 0,
            "check_all_staging_exit": 0,
            "legacy_backup_path": str(backup),
            "legacy_backup_digest": pre_digest,
            "redline_exceptions_path": str(full["ledger_path"]),
            "redline_exceptions_sha256": sha_file(full["ledger_path"]),
            "old_ledger_path": str(full["old_ledger_path"]),
            "case_acceptance_path": str(full["acceptance_path"]),
            "case_acceptance_sha256": sha_file(full["acceptance_path"]),
        }
        approval_path = preflight_root / "switch-approval.json"
        write_json(approval_path, approval_data)
        original_run_check = switch_casebook.run_check
        switch_casebook.run_check = lambda *args, **kwargs: (0, "stub")
        try:
            loaded = switch_casebook.load_approval(
                str(approval_path), str(full["worksheet"]))
            pre, stage = switch_casebook.preflight(
                str(real), str(full["book"]), loaded)
            check(pre["digest"] == pre_digest,
                  "switch preflight：真实库基线匹配")
            check(stage["digest"] == full["binding"]["full"]["digest"],
                  "switch preflight：staging 全量 manifest 匹配")
            pending_approval = dict(approval_data)
            pending_approval["case_acceptance_path"] = str(fixture["acceptance_path"])
            pending_approval["case_acceptance_sha256"] = sha_file(
                fixture["acceptance_path"])
            try:
                switch_casebook.preflight(str(real), str(full["book"]),
                                          pending_approval)
                check(False, "switch preflight 未阻断未签署验收")
            except switch_casebook.SwitchError as error:
                check("案例验收" in str(error),
                      "switch preflight：未签署验收阻断")
            bad_manifest = dict(approval_data)
            bad_manifest["staging_active_manifest_digest"] = "f" * 64
            try:
                switch_casebook.preflight(str(real), str(full["book"]),
                                          bad_manifest)
                check(False, "switch preflight 未阻断 manifest 变化")
            except switch_casebook.SwitchError as error:
                check("活动 manifest" in str(error),
                      "switch preflight：活动 manifest 变化阻断")
            old_batch = dict(approval_data)
            old_batch["migration_batch"] = OLD_BATCH
            old_path = preflight_root / "switch-approval-old-batch.json"
            write_json(old_path, old_batch)
            try:
                switch_casebook.load_approval(str(old_path), str(full["worksheet"]))
                check(False, "switch load_approval 未阻断旧批次")
            except switch_casebook.SwitchError as error:
                check("批次" in str(error),
                      "switch load_approval：旧批次阻断")
        finally:
            switch_casebook.run_check = original_run_check

        print("SKIP network sync failure test: this phase does not touch sync code")
        print("RESULT: {} PASS".format(passed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
