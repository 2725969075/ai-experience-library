#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hook_observe.py — Phase 4 non-blocking session-end/event observer.

Reads a hook event JSON from stdin, prints a short reminder to stderr, and
optionally appends one observation line to AI_EXP_LIB_OBSERVE_LOG.
It never writes the casebook, index, sync state or config, and never blocks.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

REMINDER = "ai-experience-library: 会话结束提醒 → 按 SKILL 执行 B 三问；本 hook 不阻断。\n"


def record_event(event, log_path):
    if not log_path:
        return
    try:
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
        with open(log_path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps({
                "at": datetime.datetime.now().isoformat(timespec="seconds"),
                "event": event[:64],
            }, ensure_ascii=False) + "\n")
    except OSError:
        pass


def handle(raw):
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        if not isinstance(payload, dict):
            raise ValueError("payload 不是对象")
        event = payload.get("hook_event_name") or payload.get("event") or "unknown"
        if not isinstance(event, str) or not event.strip():
            event = "unknown"
    except (UnicodeDecodeError, ValueError) as exc:
        sys.stderr.write(
            "ai-experience-library: hook_observe 输入不可用（{}），已放行（fail-open）\n".format(
                type(exc).__name__))
        return 0
    record_event(event.strip(), os.environ.get("AI_EXP_LIB_OBSERVE_LOG"))
    sys.stderr.write(REMINDER)
    return 0


def selftest():
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="hook-observe-") as temp:
        log = os.path.join(temp, "observe.log")
        env = dict(os.environ, AI_EXP_LIB_OBSERVE_LOG=log)
        valid = subprocess.run(
            [sys.executable, os.path.abspath(__file__)],
            input=json.dumps({"hook_event_name": "Stop"}).encode("utf-8"),
            capture_output=True, env=env, creationflags=CREATE_NO_WINDOW)
        check(valid.returncode == 0, "合法事件退出 0")
        check(b"block" not in valid.stdout.lower(), "不输出阻断决定")
        check(os.path.isfile(log) and len(open(log, encoding="utf-8").read().splitlines()) == 1,
              "观察日志写入一行")
        bad_log = os.path.join(temp, "bad.log")
        bad = subprocess.run(
            [sys.executable, os.path.abspath(__file__)], input=b"{not-json",
            capture_output=True,
            env=dict(os.environ, AI_EXP_LIB_OBSERVE_LOG=bad_log),
            creationflags=CREATE_NO_WINDOW)
        check(bad.returncode == 0 and b"fail-open" in bad.stderr, "坏输入放行并留痕")
        check(not os.path.exists(bad_log), "坏输入不写观察日志")
    print("RESULT: {} PASS".format(passed))
    return 0


def main():
    parser = argparse.ArgumentParser(description="ai-experience-library non-blocking observer")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    return handle(sys.stdin.buffer.read())


if __name__ == "__main__":
    sys.exit(main())
