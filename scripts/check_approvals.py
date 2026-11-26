#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_approvals.py — formal approval and version-binding gate.

This gate is fail-closed.  It checks:

  * the 7 ordinary case acceptance records (schema, batch, file/redline
    hashes, content review, formal decision, subject/time)
  * the 23 legacy_redline exception ledger and its inheritance records
  * full/active/archive manifest bindings

It never signs anything and never writes to the casebook.

Usage:
  python scripts/check_approvals.py --casebook <path> --acceptance <json>
  python scripts/check_approvals.py --casebook <path> --acceptance <json> \
      --ledger <json> --manifest-binding <json> --require-accepted --require-signed
"""
import argparse
import os
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

import casebook_approval as approval
import casebook_model as model

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Phase 5 approval gate (read-only)")
    parser.add_argument("--casebook", required=True)
    parser.add_argument("--acceptance", required=True)
    parser.add_argument("--ledger")
    parser.add_argument("--manifest-binding")
    parser.add_argument("--legacy-origin")
    parser.add_argument("--old-ledger")
    parser.add_argument("--expected-batch", default=model.CURRENT_MIGRATION_BATCH)
    parser.add_argument("--require-accepted", action="store_true")
    parser.add_argument("--require-signed", action="store_true")
    args = parser.parse_args(argv)

    casebook = os.path.abspath(os.path.expanduser(args.casebook))
    if not os.path.isdir(casebook):
        print("FAIL 案例库目录不存在: " + casebook)
        return 2
    if args.require_signed and not args.ledger:
        print("FAIL --require-signed 需要同时提供 --ledger")
        return 2
    errors = []
    warnings = []
    try:
        acceptance = approval.read_json(args.acceptance)
    except (OSError, ValueError) as error:
        print("FAIL 验收数据不可读: {}".format(error))
        return 2
    acceptance_errors, acceptance_warnings, acceptance_stats = (
        approval.validate_acceptance_payload(
            acceptance, casebook, expected_batch=args.expected_batch,
            require_accepted=args.require_accepted))
    errors.extend(acceptance_errors)
    warnings.extend(acceptance_warnings)

    ledger_stats = None
    if args.ledger:
        try:
            ledger = approval.read_json(args.ledger)
        except (OSError, ValueError) as error:
            print("FAIL 例外台账不可读: {}".format(error))
            return 2
        binding = None
        if args.manifest_binding:
            try:
                binding = approval.read_json(args.manifest_binding)
            except (OSError, ValueError) as error:
                print("FAIL manifest 绑定不可读: {}".format(error))
                return 2
        ledger_errors, ledger_warnings, ledger_stats = approval.validate_ledger_payload(
            ledger, casebook, expected_batch=args.expected_batch,
            require_signed=args.require_signed, manifest_binding=binding,
            legacy_origin=(os.path.abspath(os.path.expanduser(args.legacy_origin))
                           if args.legacy_origin else None),
            old_ledger_path=(os.path.abspath(os.path.expanduser(args.old_ledger))
                             if args.old_ledger else None))
        errors.extend(ledger_errors)
        warnings.extend(ledger_warnings)
    elif args.manifest_binding:
        try:
            binding = approval.read_json(args.manifest_binding)
        except (OSError, ValueError) as error:
            print("FAIL manifest 绑定不可读: {}".format(error))
            return 2
        errors.extend(approval.validate_manifest_binding(binding, casebook))

    for warning in warnings:
        print(warning)
    if errors:
        print("APPROVALS BLOCKED")
        for error in errors:
            print("  ✗ " + error)
        return 1
    print("APPROVALS OK batch={} acceptance={} ledger={}".format(
        args.expected_batch,
        acceptance_stats.get("formal", {}) if acceptance_stats else {},
        ledger_stats if ledger_stats else "not-checked"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
