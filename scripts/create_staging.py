#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""create_staging.py — guarded staging creation for Phase 5 r1.

Creating a staging copy is a separate authorization from case acceptance,
exception inheritance and the final switch.  This script refuses to copy
unless the batch authorization JSON is explicitly approved and its signed
counters, ledger and manifest bindings agree with the candidate.

It never switches the real library and never signs anything.

Usage:
  python scripts/create_staging.py --candidate <dir> --staging <dir> \
      --authorization <batch.json> --ledger <exceptions-v2.json> \
      --acceptance <case-acceptance.json> --protocol <protocol.md>
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

import casebook_approval as approval
import casebook_manifest as manifest
import casebook_model as model

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHECK = os.path.join(HERE, "check_casebook.py")
DEFAULT_OLD_LEDGER = os.path.join(ROOT, "docs", "design", "phase5-redline-exceptions.json")
CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

APPROVED_STAGING_STATUSES = ("APPROVED_FOR_STAGING", "STAGING_AUTHORIZED")
SIGNED_STATUSES = ("SIGNED", "APPROVED")


class StagingError(Exception):
    pass


def _sha_ok(value):
    return model.is_sha256(value)


def _require(condition, message):
    if not condition:
        raise StagingError(message)


def _digest(scope_map, scope):
    value = scope_map.get(scope) or {}
    return value.get("digest")


def load_authorization(path, batch):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise StagingError("授权文件不可读：{}".format(error))
    _require(isinstance(data, dict), "授权文件必须是对象")
    _require(data.get("schema") == "ai-experience-library-phase5-batch-approval-v1",
             "授权文件 schema 非法")
    _require(data.get("migration_batch") == batch,
             "授权批次不匹配：{} != {}".format(data.get("migration_batch"), batch))
    _require(data.get("status") in APPROVED_STAGING_STATUSES,
             "staging 未授权（status={}）".format(data.get("status")))
    _require(model.approved_by_ok(data.get("approved_by")),
             "授权缺少有效 approved_by")
    _require(model.approved_at_ok(data.get("approved_at")),
             "授权缺少有效 approved_at")
    _require(data.get("binding_status") == "READY",
             "授权 binding_status 不是 READY：{}".format(data.get("binding_status")))
    staging = data.get("staging") or {}
    _require(isinstance(staging, dict), "授权缺少 staging 对象")
    _require(staging.get("authorized") is True, "staging.authorized 不为 true")
    _require(staging.get("status") == "AUTHORIZED",
             "staging.status 不是 AUTHORIZED：{}".format(staging.get("status")))
    acceptance = data.get("case_acceptance") or {}
    _require(acceptance.get("status") in SIGNED_STATUSES,
             "案例验收未完成正式签署")
    _require(acceptance.get("total") == 7 and acceptance.get("signed") == 7,
             "案例验收签署数不是 7/7")
    inheritance = data.get("inheritance") or {}
    _require(inheritance.get("status") in SIGNED_STATUSES,
             "23 条继承未完成签署")
    _require(inheritance.get("total") == 23 and inheritance.get("signed") == 23,
             "23 条继承签署数不是 23/23")
    exceptions = data.get("redline_exceptions") or {}
    _require(exceptions.get("status") == "APPROVED",
             "r1 例外台账未标记 APPROVED")
    _require(_sha_ok(exceptions.get("sha256")),
             "r1 例外台账缺少 SHA-256 绑定")
    manifests = data.get("manifests") or {}
    for scope in ("full", "active", "archive"):
        _require(_sha_ok(_digest(manifests, scope)),
                 "授权缺少 {} manifest digest".format(scope))
    return data


def run_casebook_check(candidate, ledger, batch, protocol):
    cmd = [sys.executable, CHECK, "--casebook", candidate, "--mode", "strict",
           "--exceptions", ledger, "--expected-batch", batch,
           "--index-rebuild-check"]
    if protocol:
        cmd.extend(["--protocol", protocol])
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=120,
                            creationflags=CREATE_NO_WINDOW)
    if result.returncode != 0:
        raise StagingError("候选案例库校验失败（exit {}）：{}".format(
            result.returncode, (result.stdout + result.stderr)[-800:]))


def validate_signed_data(candidate, authorization, ledger_path, acceptance_path,
                         batch, manifest_binding, old_ledger_path):
    try:
        acceptance = approval.read_json(acceptance_path)
    except (OSError, ValueError) as error:
        raise StagingError("案例验收数据不可读：{}".format(error))
    errors, warnings, _ = approval.validate_acceptance_payload(
        acceptance, candidate, expected_batch=batch, require_accepted=True)
    if errors:
        raise StagingError("案例验收未通过：" + "；".join(errors[:8]))
    try:
        ledger = approval.read_json(ledger_path)
    except (OSError, ValueError) as error:
        raise StagingError("例外台账不可读：{}".format(error))
    errors, warnings, stats = approval.validate_ledger_payload(
        ledger, candidate, expected_batch=batch, require_signed=True,
        manifest_binding=manifest_binding, old_ledger_path=old_ledger_path)
    if errors:
        raise StagingError("例外台账未通过：" + "；".join(errors[:8]))
    if stats.get("pending"):
        raise StagingError("还有 {} 条例外未签署".format(stats["pending"]))


def create(candidate, staging, authorization_path, batch, protocol=None,
           dry_run=False, old_ledger=None):
    candidate = os.path.abspath(os.path.expanduser(candidate))
    staging = os.path.abspath(os.path.expanduser(staging))
    _require(os.path.isdir(candidate), "候选案例库不存在：" + candidate)
    _require(not os.path.exists(staging), "staging 已存在，拒绝覆盖：" + staging)
    authorization = load_authorization(authorization_path, batch)
    declared_staging = (authorization.get("staging") or {}).get("path")
    if declared_staging:
        declared_abs = os.path.abspath(os.path.expanduser(declared_staging))
        if os.path.normcase(declared_abs) != os.path.normcase(staging):
            raise StagingError("授权 staging 路径与目标不一致：{} != {}".format(
                declared_abs, staging))
    exceptions = authorization.get("redline_exceptions") or {}
    acceptance = authorization.get("case_acceptance") or {}
    ledger_path = os.path.abspath(os.path.expanduser(exceptions.get("path") or ""))
    acceptance_path = os.path.abspath(os.path.expanduser(acceptance.get("path") or ""))
    _require(os.path.isfile(ledger_path), "授权绑定的例外台账不存在：" + ledger_path)
    _require(os.path.isfile(acceptance_path), "授权绑定的验收数据不存在：" + acceptance_path)
    _require(model.sha256_file(ledger_path) == exceptions.get("sha256"),
             "例外台账文件哈希与授权不一致")
    declared_acceptance_sha = acceptance.get("sha256")
    if declared_acceptance_sha:
        _require(model.sha256_file(acceptance_path) == declared_acceptance_sha,
                 "验收数据文件哈希与授权不一致")
    computed = {
        scope: manifest.build(candidate, scope)
        for scope in ("full", "active", "archive")
    }
    for scope in ("full", "active", "archive"):
        expected = _digest(authorization.get("manifests") or {}, scope)
        _require(computed[scope]["digest"] == expected,
                 "候选 {} manifest 与授权不一致".format(scope))
    old_ledger_path = os.path.abspath(os.path.expanduser(
        old_ledger or DEFAULT_OLD_LEDGER))
    validate_signed_data(candidate, authorization, ledger_path, acceptance_path,
                         batch, computed, old_ledger_path)
    run_casebook_check(candidate, ledger_path, batch, protocol)
    if dry_run:
        print("STAGING_AUTHORIZED_DRY_RUN candidate={} staging={}".format(
            candidate, staging))
        return computed
    parent = os.path.dirname(staging)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    shutil.copytree(candidate, staging)
    manifests = {}
    for scope in ("full", "active", "archive"):
        got = manifest.build(staging, scope)
        if got["digest"] != computed[scope]["digest"]:
            shutil.rmtree(staging, ignore_errors=True)
            raise StagingError("staging 复制后的 {} manifest 不一致".format(scope))
        manifests[scope] = {key: got[key] for key in ("files", "bytes", "digest")}
    binding_path = staging + ".manifests.json"
    with open(binding_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump({
            "schema": "ai-experience-library-staging-manifests-v1",
            "migration_batch": batch,
            "candidate": candidate,
            "staging": staging,
            "manifests": manifests,
        }, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("STAGING_CREATED staging={} manifests={}".format(staging, binding_path))
    return manifests


def main(argv=None):
    parser = argparse.ArgumentParser(description="Phase 5 r1 guarded staging creation")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--staging", required=True)
    parser.add_argument("--authorization", required=True)
    parser.add_argument("--migration-batch", default=model.CURRENT_MIGRATION_BATCH)
    parser.add_argument("--protocol")
    parser.add_argument("--old-ledger", default=DEFAULT_OLD_LEDGER)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        create(args.candidate, args.staging, args.authorization,
               args.migration_batch, args.protocol, args.dry_run,
               args.old_ledger)
        return 0
    except (StagingError, OSError, ValueError) as error:
        print("FAIL STAGING " + str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
