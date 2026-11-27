#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_all.py — two-layer checker.

  core         offline selftests + empty v2 seed; never writes a real casebook
  integration  a specified casebook (default ~/.ai-casebook-test), trigger_hint,
               and an optional read-only installed-copy drift report

Usage:
  python scripts/check_all.py
  python scripts/check_all.py --integration --casebook ~/.ai-casebook-test
"""
import argparse
import os
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_TEST_CASEBOOK = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
DEFAULT_INSTALLED = os.path.join(os.path.expanduser("~"), ".qoder", "skills", "ai-experience-library")
CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

CORE_CHECKS = [
    ("skill structure", [sys.executable, "scripts/check_skill.py"]),
    ("skill scanner", [sys.executable, "scripts/check_skill.py", "--selftest"]),
    ("casebook checker", [sys.executable, "scripts/check_casebook.py", "--selftest"]),
    ("manage v2", [sys.executable, "scripts/manage_casebook.py", "--selftest"]),
    ("redline exceptions", [sys.executable, "scripts/test_redline_rules.py"]),
    ("approval gates", [sys.executable, "scripts/test_approval_gates.py"]),
    ("privacy filter", [sys.executable, "scripts/privacy_filter.py", "--selftest"]),
    ("sync memory", [sys.executable, "scripts/sync_memory.py", "--selftest"]),
    ("platform hooks", [sys.executable, "scripts/check_platform.py", "--selftest"]),
    ("search v2", [sys.executable, "scripts/search_memory.py", "--selftest"]),
    ("experience quality P5", [sys.executable, "scripts/test_p5_quality.py"]),
    ("ascii migration", [sys.executable, "scripts/migrate_casebook_ascii.py", "--selftest"]),
    ("cloud casebook", [sys.executable, "scripts/cloud_casebook.py", "--selftest"]),
    ("empty v2 seed", [sys.executable, "scripts/check_casebook.py",
                       "--casebook", "assets/casebook_seed", "--mode", "strict"]),
    ("forbidden patterns", [sys.executable, "scripts/check_forbidden_patterns.py", "--selftest"]),
    ("install wiring dry-run", [sys.executable, "scripts/wire_install.py",
                                "--project-root", ROOT, "--dry-run"]),
]


def run_check(name, cmd, cwd=ROOT):
    print("\n" + "=" * 64)
    print("RUN {}: {}".format(name, " ".join(cmd[1:])))
    print("=" * 64, flush=True)
    result = subprocess.run(cmd, cwd=cwd, stdout=sys.stdout, stderr=sys.stderr,
                            creationflags=CREATE_NO_WINDOW)
    return result.returncode


def core_layer():
    failed = []
    for name, cmd in CORE_CHECKS:
        code = run_check(name, cmd)
        if code != 0:
            failed.append((name, code))
    return failed


def integration_layer(casebook, installed, strict_installed, skip_installed, baseline="auto"):
    failed = []
    if not os.path.isdir(casebook):
        print("FAIL 测试案例库不存在: {}".format(casebook))
        return [("casebook missing", 1)]
    if baseline == "legacy":
        casebook_check = ("casebook legacy", [sys.executable, "scripts/check_casebook.py",
                                              "--casebook", casebook, "--mode", "legacy"])
    else:
        casebook_check = ("casebook v2 auto", [sys.executable, "scripts/check_casebook.py",
                                               "--casebook", casebook, "--mode", "auto",
                                               "--index-rebuild-check"])
    checks = [
        casebook_check,
        ("trigger hint", [sys.executable, "scripts/trigger_hint.py", "--selftest"]),
    ]
    for name, cmd in checks:
        code = run_check(name, cmd)
        if code != 0:
            failed.append((name, code))
    if not skip_installed:
        if os.path.isdir(installed):
            code = run_check("installed drift (read-only)",
                             [sys.executable, "scripts/check_skill.py",
                              "--installed", installed])
            if code != 0:
                print("WARN: 安装副本与源包不一致；同步需要使用者明确授权。")
                if strict_installed:
                    failed.append(("installed drift", code))
        else:
            print("WARN: 安装副本不存在: {}".format(installed))
            if strict_installed:
                failed.append(("installed missing", 1))
    return failed


def main():
    parser = argparse.ArgumentParser(description="ai-experience-library Phase 1 checker")
    parser.add_argument("--integration", action="store_true",
                        help="also check a test casebook, trigger_hint and installed copy")
    parser.add_argument("--casebook", default=DEFAULT_TEST_CASEBOOK)
    parser.add_argument("--installed", default=DEFAULT_INSTALLED)
    parser.add_argument("--strict-installed", action="store_true")
    parser.add_argument("--skip-installed", action="store_true")
    parser.add_argument("--baseline", choices=("auto", "legacy"), default="auto",
                        help="integration casebook baseline: auto=v2 rebuild, legacy=legacy check only")
    args = parser.parse_args()
    failed = core_layer()
    if args.integration:
        failed.extend(integration_layer(args.casebook, args.installed,
                                        args.strict_installed, args.skip_installed,
                                        args.baseline))
    print("\n" + "=" * 64)
    if failed:
        print("FAILED:")
        for name, code in failed:
            print("  - {} (exit {})".format(name, code))
        return 1
    print("✓ CHECKS GREEN (core{})".format(" + integration" if args.integration else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
