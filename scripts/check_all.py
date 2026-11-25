#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_all.py — run every machine check in one command.

Usage: python scripts/check_all.py
Exit: 0 = all green; 1 = at least one check failed.
"""
import os
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 闸门跑自测会导入本地模块并启动子进程；禁止字节码落盘，避免源包被 __pycache__ 污染。
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

CHECKS = [
    ("skill structure", [sys.executable, "scripts/check_skill.py"]),
    ("skill scanner", [sys.executable, "scripts/check_skill.py", "--selftest"]),
    ("casebook ledger", [sys.executable, "scripts/check_casebook.py", "--selftest"]),
    ("ascii migration", [sys.executable, "scripts/migrate_casebook_ascii.py", "--selftest"]),
    ("draft auto-promotion", [sys.executable, "scripts/manage_casebook.py", "--selftest"]),
    ("cloud casebook", [sys.executable, "scripts/cloud_casebook.py", "--selftest"]),
    ("empty casebook seed", [sys.executable, "scripts/check_casebook.py", "--casebook", "assets/casebook_seed"]),
    ("report sediment", [sys.executable, "scripts/check_report_sediment.py", "--selftest"]),
    ("forbidden patterns", [sys.executable, "scripts/check_forbidden_patterns.py", "--selftest"]),
    ("stop hook pipe", [sys.executable, "scripts/stop_gate.py", "--selftest-pipe"]),
    ("install wiring dry-run", [sys.executable, "scripts/wire_install.py", "--project-root", ROOT, "--dry-run"]),
]


def main():
    failed = []
    for name, cmd in CHECKS:
        print("\n" + "=" * 64)
        print(f"RUN {name}: {' '.join(cmd[1:])}")
        print("=" * 64, flush=True)
        result = subprocess.run(cmd, cwd=ROOT)
        if result.returncode != 0:
            failed.append((name, result.returncode))
    print("\n" + "=" * 64)
    if failed:
        print("FAILED:")
        for name, code in failed:
            print(f"  - {name} (exit {code})")
        return 1
    print("✓ ALL CHECKS GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
