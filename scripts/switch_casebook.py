#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""switch_casebook.py — Phase 5 guarded real-library switch (not run by default).

Requires an explicit approval JSON recording:
  - owner_confirmed=true
  - 3~5 migrated C full-text spot checks (full_text_ok=true)
  - 16 D worksheet rows reviewed, with the worksheet SHA-256
  - pre/staging manifest digests and check_all exits 0
  - a pre-switch legacy backup copy whose manifest matches the pre manifest
  - an approved legacy_redline exceptions ledger with its SHA-256; every
    exception must have approved_by/approved_at and matching origin/case hashes
The switch backs up the real library, swaps staging into place, verifies, and
rolls back on failure. A journal makes interrupted switches recoverable.
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import casebook_approval as approval_gate
import casebook_manifest as manifest
import casebook_model as model

PY = sys.executable
CHECK = os.path.join(HERE, "check_casebook.py")
DEFAULT_REAL = os.path.expanduser("~/.ai-casebook")
DEFAULT_JOURNAL = os.path.expanduser("~/.ai-dev-gate/switch-journal.json")
DEFAULT_D_WORKSHEET = os.path.join(ROOT, "docs", "design", "phase5-d-classification.md")
DEFAULT_EXCEPTIONS = os.path.join(ROOT, "docs", "design", "phase5-redline-exceptions.json")
DEFAULT_OLD_LEDGER = os.path.join(ROOT, "docs", "design", "phase5-redline-exceptions.json")
DEFAULT_ACCEPTANCE = os.path.join(
    ROOT, "docs", "approvals", "phase5-20261126-r1-case-acceptance.json")
TEST_FAIL_POST = "AI_DEV_GATE_SWITCH_TEST_FAIL_POST"
TEST_CRASH = "AI_DEV_GATE_SWITCH_TEST_CRASH"


class SwitchError(Exception):
    pass


def sha(path):
    return manifest.file_sha256(path) if os.path.isfile(path) else None


def digest_of(root):
    try:
        return manifest.build(root)
    except OSError as error:
        raise SwitchError("manifest 读取失败：{}".format(error))


def run_check(casebook, mode, expected_batch=None):
    cmd = [PY, CHECK, "--casebook", casebook, "--mode", mode]
    if expected_batch:
        cmd.extend(["--expected-batch", expected_batch])
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=120,
                            creationflags=CREATE_NO_WINDOW)
    return result.returncode, result.stdout + result.stderr


def write_journal(path, state):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def read_journal(path):
    if not os.path.isfile(path):
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SwitchError("切换日志不可读：{}".format(error))


def load_approval(path, d_worksheet):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SwitchError("审批文件不可读：{}".format(error))
    if not isinstance(data, dict) or data.get("owner_confirmed") is not True:
        raise SwitchError("审批未记录 owner_confirmed=true")
    if data.get("migration_batch") != model.CURRENT_MIGRATION_BATCH:
        raise SwitchError("审批批次不是当前批次 {}：{}".format(
            model.CURRENT_MIGRATION_BATCH, data.get("migration_batch")))
    spot = data.get("spot_checks")
    if not isinstance(spot, list) or not (3 <= len(spot) <= 5):
        raise SwitchError("spot_checks 必须 3~5 条")
    for item in spot:
        if not isinstance(item, dict) or item.get("full_text_ok") is not True:
            raise SwitchError("spot_checks 必须逐条 full_text_ok=true")
    if data.get("d_rows_reviewed") != 16:
        raise SwitchError("d_rows_reviewed 必须为 16")
    if sha(d_worksheet) != data.get("d_worksheet_sha256"):
        raise SwitchError("D 工作表哈希与审批不一致；表已变更，需要重新核对 16 行")
    if data.get("check_all_pre_exit") != 0 or data.get("check_all_staging_exit") != 0:
        raise SwitchError("审批中的 check_all 基线不是退出 0")
    for key in ("pre_manifest_digest", "staging_manifest_digest",
                "staging_active_manifest_digest", "staging_archive_manifest_digest",
                "legacy_backup_path", "legacy_backup_digest",
                "redline_exceptions_path", "redline_exceptions_sha256",
                "case_acceptance_path", "case_acceptance_sha256"):
        if not data.get(key):
            raise SwitchError("审批缺少 " + key)
    for key in ("redline_exceptions_sha256", "case_acceptance_sha256"):
        digest = data.get(key)
        if not model.is_sha256(digest):
            raise SwitchError("审批中的 {} 不是合法 SHA-256".format(key))
    return data


def verify_spot_checks(staging, spot):
    for item in spot:
        cid = str(item.get("id", ""))
        files = [name for name in os.listdir(os.path.join(staging, "cases"))
                 if name.startswith(cid + "_") and name.endswith(".md")]
        if not files:
            raise SwitchError("抽查 C 不存在于 staging: " + cid)


def verify_backup_copy(approval):
    path = os.path.abspath(os.path.expanduser(approval["legacy_backup_path"]))
    if not os.path.isdir(path):
        raise SwitchError("legacy 备份副本不存在：" + path)
    got = digest_of(path)["digest"]
    if got != approval["legacy_backup_digest"]:
        raise SwitchError("legacy 备份副本 manifest 不一致")
    if got != approval["pre_manifest_digest"]:
        raise SwitchError("legacy 备份副本与 pre manifest 不一致")


def verify_redline_exceptions(real, staging, approval, expected_batch=None):
    path = os.path.abspath(os.path.expanduser(
        approval.get("redline_exceptions_path") or DEFAULT_EXCEPTIONS))
    if not os.path.isfile(path):
        raise SwitchError("legacy_redline 例外台账不存在：" + path)
    if sha(path) != approval.get("redline_exceptions_sha256"):
        raise SwitchError("legacy_redline 例外台账文件哈希与审批不一致")
    raw, error = model.load_redline_exceptions_data(path)
    if error:
        raise SwitchError(error)
    batch = (approval.get("migration_batch") or expected_batch
             or raw.get("migration_batch"))
    if batch not in model.SUPPORTED_MIGRATION_BATCHES:
        raise SwitchError("不支持的迁移批次: {}".format(batch))
    manifest_binding = None
    if all(approval.get(key) for key in (
            "staging_manifest_digest", "staging_active_manifest_digest",
            "staging_archive_manifest_digest")):
        manifest_binding = {
            "full": {"digest": approval["staging_manifest_digest"]},
            "active": {"digest": approval["staging_active_manifest_digest"]},
            "archive": {"digest": approval["staging_archive_manifest_digest"]},
        }
    old_ledger_path = os.path.abspath(os.path.expanduser(
        approval.get("old_ledger_path") or DEFAULT_OLD_LEDGER))
    errors, warnings, stats = approval_gate.validate_ledger_payload(
        raw, staging, expected_batch=batch, require_signed=True,
        legacy_origin=real, manifest_binding=manifest_binding,
        old_ledger_path=old_ledger_path)
    pending = stats.get("pending", 0)
    if pending:
        raise SwitchError(
            "还有 {} 条 legacy_redline 例外未审批，切换被阻止；{}".format(
                pending, "；".join(errors[:6])))
    if errors:
        raise SwitchError("例外台账校验失败：{}".format("；".join(errors[:8])))
    return stats.get("entries", 0)


def verify_case_acceptance(staging, approval):
    path = os.path.abspath(os.path.expanduser(approval["case_acceptance_path"]))
    if not os.path.isfile(path):
        raise SwitchError("案例验收数据不存在：" + path)
    if sha(path) != approval.get("case_acceptance_sha256"):
        raise SwitchError("案例验收数据文件哈希与审批不一致")
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SwitchError("案例验收数据不可读：{}".format(error))
    errors, warnings, stats = approval_gate.validate_acceptance_payload(
        data, staging, expected_batch=approval.get("migration_batch"),
        require_accepted=True)
    if errors:
        raise SwitchError("案例验收校验失败：{}".format("；".join(errors[:8])))
    return stats


def verify_manifests(real, staging, approval):
    pre = digest_of(real)
    stage = digest_of(staging)
    active = manifest.build(staging, "active")
    archive = manifest.build(staging, "archive")
    if pre["digest"] != approval["pre_manifest_digest"]:
        raise SwitchError("真实库 manifest 与审批 pre manifest 不一致")
    if stage["digest"] != approval["staging_manifest_digest"]:
        raise SwitchError("staging 全量 manifest 与审批不一致")
    if active["digest"] != approval["staging_active_manifest_digest"]:
        raise SwitchError("staging 活动 manifest 与审批不一致")
    if archive["digest"] != approval["staging_archive_manifest_digest"]:
        raise SwitchError("staging 归档 manifest 与审批不一致")
    return pre, stage


def preflight(real, staging, approval):
    if not os.path.isdir(real) or not os.path.isdir(staging):
        raise SwitchError("real/staging 不存在")
    pre, stage = verify_manifests(real, staging, approval)
    verify_spot_checks(staging, approval["spot_checks"])
    verify_backup_copy(approval)
    verify_case_acceptance(staging, approval)
    verify_redline_exceptions(real, staging, approval,
                              expected_batch=approval.get("migration_batch"))
    real_check = run_check(real, "legacy", approval.get("migration_batch"))
    stage_check = run_check(staging, "auto", approval.get("migration_batch"))
    if real_check[0] != 0:
        raise SwitchError("真实库 legacy 校验失败：" + real_check[1][-600:])
    if stage_check[0] != 0:
        raise SwitchError("staging v2 校验失败：" + stage_check[1][-600:])
    return pre, stage


def rollback(real, staging, backup, journal, reason):
    failed = staging + "-failed-" + time.strftime("%Y%m%d-%H%M%S")
    if os.path.isdir(real) and os.path.isdir(backup):
        os.rename(real, failed)
        os.rename(backup, real)
    elif not os.path.isdir(real) and os.path.isdir(backup):
        os.rename(backup, real)
    state = read_journal(journal) or {}
    state.update({"state": "rolled_back", "reason": reason,
                  "failed_path": failed if os.path.isdir(failed) else None,
                  "rolled_back_at": datetime.datetime.now().isoformat(timespec="seconds")})
    write_journal(journal, state)
    check = run_check(real, "legacy")
    return check[0], failed, check[1]


def switch(real, staging, backup, journal, approval):
    real = os.path.abspath(os.path.expanduser(real))
    staging = os.path.abspath(os.path.expanduser(staging))
    backup = os.path.abspath(os.path.expanduser(backup))
    if os.path.exists(backup):
        raise SwitchError("备份路径已存在，拒绝覆盖：" + backup)
    if os.path.exists(journal):
        state = read_journal(journal)
        if state and state.get("state") not in ("verified", "rolled_back"):
            raise SwitchError("存在未完成切换日志；先运行 --recover")
    pre, stage = preflight(real, staging, approval)
    state = {
        "state": "prepared", "real": real, "staging": staging, "backup": backup,
        "pre_manifest": pre["digest"], "staging_manifest": stage["digest"],
        "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    write_journal(journal, state)
    os.rename(real, backup)
    state["state"] = "backed_up"
    write_journal(journal, state)
    if os.environ.get(TEST_CRASH) == "after-backup":
        os._exit(17)
    backup_digest = digest_of(backup)["digest"]
    if backup_digest != pre["digest"]:
        os.rename(backup, real)
        state["state"] = "rolled_back"
        state["reason"] = "backup manifest mismatch"
        write_journal(journal, state)
        raise SwitchError("legacy 备份 manifest 不一致，未换入")
    os.rename(staging, real)
    state["state"] = "swapped"
    write_journal(journal, state)
    if os.environ.get(TEST_CRASH) == "after-swap":
        os._exit(17)
    ok = True
    if os.environ.get(TEST_FAIL_POST) == "1":
        ok = False
    post = digest_of(real)
    if post["digest"] != stage["digest"]:
        ok = False
    check = run_check(real, "auto", approval.get("migration_batch"))
    if check[0] != 0:
        ok = False
    if not ok:
        rc, failed, output = rollback(real, staging, backup, journal, "post-check failed")
        raise SwitchError("切换后校验失败，已回滚；legacy_exit={}；failed={}".format(rc, failed))
    state["state"] = "verified"
    state["verified_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    state["backup_manifest"] = backup_digest
    write_journal(journal, state)
    print("SWITCHED real={} backup={} staging_manifest={}".format(
        real, backup, stage["digest"]))
    return 0


def recover(journal):
    state = read_journal(journal)
    if not state:
        print("NO_JOURNAL")
        return 0
    status = state.get("state")
    real = state.get("real")
    backup = state.get("backup")
    staging = state.get("staging")
    if status == "verified":
        print("ALREADY_VERIFIED")
        return 0
    if status == "rolled_back":
        print("ALREADY_ROLLED_BACK")
        return 0
    if status == "prepared":
        state["state"] = "rolled_back"
        state["reason"] = "prepared only"
        write_journal(journal, state)
        print("RECOVERED prepared -> rolled_back")
        return 0
    if status == "backed_up":
        if not os.path.isdir(real) and os.path.isdir(backup):
            os.rename(backup, real)
        state["state"] = "rolled_back"
        state["reason"] = "recover backed_up"
        write_journal(journal, state)
        check = run_check(real, "legacy")
        print("RECOVERED backed_up -> legacy exit={}".format(check[0]))
        return 0 if check[0] == 0 else 1
    if status == "swapped":
        rc, failed, output = rollback(real, staging, backup, journal, "recover swapped")
        print("RECOVERED swapped -> rolled_back legacy_exit={} failed={}".format(rc, failed))
        return 0 if rc == 0 else 1
    raise SwitchError("未知切换日志状态: " + str(status))


def selftest(real, staging):
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="switch-selftest-") as temp:
        root = Path(temp)
        source_real = root / "source-real"
        source_staging = root / "source-staging"
        shutil.copytree(os.path.abspath(os.path.expanduser(real)), source_real)
        shutil.copytree(os.path.abspath(os.path.expanduser(staging)), source_staging)
        backup_copy = root / "legacy-backup-verify"
        shutil.copytree(source_real, backup_copy)
        pre = digest_of(str(source_real))
        stage = digest_of(str(source_staging))
        approval = {"owner_confirmed": True,
                    "migration_batch": "phase5-20261125"}
        approval_path = root / "approval.json"
        approval_path.write_text(json.dumps(approval, ensure_ascii=False), encoding="utf-8")
        # Approval gates have their own fixtures; this selftest exercises the
        # swap/backup/rollback/recovery mechanics with a stubbed preflight.
        original_preflight = globals()["preflight"]
        globals()["preflight"] = lambda real, staging, _approval: (
            digest_of(real), digest_of(staging))
        try:
            # Success
            real1 = root / "real1"
            staging1 = root / "staging1"
            backup1 = root / "backup1"
            journal1 = root / "journal1.json"
            shutil.copytree(source_real, real1)
            shutil.copytree(source_staging, staging1)
            rc = switch(str(real1), str(staging1), str(backup1), str(journal1), approval)
            check(rc == 0, "切换成功退出 0")
            check(digest_of(str(real1))["digest"] == stage["digest"], "切换后 manifest 等于 staging")
            check(digest_of(str(backup1))["digest"] == pre["digest"], "legacy 备份 manifest 等于 pre")
            check(json.loads(journal1.read_text(encoding="utf-8"))["state"] == "verified",
                  "切换日志 verified")
            # Failure + rollback
            real2 = root / "real2"
            staging2 = root / "staging2"
            backup2 = root / "backup2"
            journal2 = root / "journal2.json"
            shutil.copytree(source_real, real2)
            shutil.copytree(source_staging, staging2)
            os.environ[TEST_FAIL_POST] = "1"
            try:
                try:
                    switch(str(real2), str(staging2), str(backup2), str(journal2), approval)
                    check(False, "post-check 失败未回滚")
                except SwitchError:
                    check(True, "post-check 失败触发回滚")
            finally:
                os.environ.pop(TEST_FAIL_POST, None)
            check(digest_of(str(real2))["digest"] == pre["digest"], "回滚后 real 等于 pre")
            check(json.loads(journal2.read_text(encoding="utf-8"))["state"] == "rolled_back",
                  "回滚日志 rolled_back")
            # Recovery from backed_up
            real3 = root / "real3"
            staging3 = root / "staging3"
            backup3 = root / "backup3"
            journal3 = root / "journal3.json"
            shutil.copytree(source_real, real3)
            shutil.copytree(source_staging, staging3)
            os.rename(real3, backup3)
            write_journal(str(journal3), {"state": "backed_up", "real": str(real3),
                                          "staging": str(staging3), "backup": str(backup3)})
            check(recover(str(journal3)) == 0
                  and digest_of(str(real3))["digest"] == pre["digest"],
                  "中断恢复 backed_up -> 原 legacy 完整")
        finally:
            globals()["preflight"] = original_preflight
        print("RESULT: {} PASS".format(passed))
    return 0


def main():
    parser = argparse.ArgumentParser(description="Phase 5 guarded switch")
    parser.add_argument("--real", default=DEFAULT_REAL)
    parser.add_argument("--staging")
    parser.add_argument("--backup")
    parser.add_argument("--journal", default=DEFAULT_JOURNAL)
    parser.add_argument("--approval")
    parser.add_argument("--d-worksheet", default=DEFAULT_D_WORKSHEET)
    parser.add_argument("--confirm-switch", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--recover", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    try:
        if args.selftest:
            if not args.staging:
                print("FAIL --selftest 需要 --staging")
                return 2
            return selftest(args.real, args.staging)
        if args.recover:
            return recover(args.journal)
        if args.preflight:
            if not args.approval or not args.staging:
                print("FAIL --preflight 需要 --approval --staging")
                return 2
            approval = load_approval(args.approval, args.d_worksheet)
            pre, stage = preflight(args.real, args.staging, approval)
            print("PREFLIGHT OK real={} staging={} pre={} stage={}".format(
                args.real, args.staging, pre["digest"], stage["digest"]))
            return 0
        if not args.confirm_switch or not args.approval or not args.staging:
            print("FAIL 真实切换需要 --confirm-switch --approval --staging")
            return 2
        approval = load_approval(args.approval, args.d_worksheet)
        backup = args.backup or (args.real.rstrip("/\\") + "-legacy-backup-"
                                 + time.strftime("%Y%m%d-%H%M%S"))
        return switch(args.real, args.staging, backup, args.journal, approval)
    except (SwitchError, OSError, ValueError) as error:
        print("FAIL SWITCH " + str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
