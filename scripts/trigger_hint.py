#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trigger_hint.py — UserPromptSubmit hook：每轮注入 ai-experience-library 触发卡。

只注入上下文，不代替模型加载 Skill，也不阻断用户输入。
- 默认每轮注入一行触发卡，不依赖关键词决定是否加载。
- 同一工作目录累计出现失败/重试信号时，升级为强制加载提示。
- 状态只存 cwd 哈希与次数，不存 prompt 正文；24 小时无更新自动清零。
- 坏输入按 fail-open 放行，只在 stderr 留一行提示。

用法：
  python scripts/trigger_hint.py --selftest
  hook 模式：从 stdin 读 JSON，向 stdout 写 hookSpecificOutput。
"""
import datetime
import hashlib
import io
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

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_STATE_DIR = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "sessions")
STATE_TTL_HOURS = 24

BASE_CARD = (
    "【ai-experience-library】命中调试超两轮/结论被推翻/完成或根因宣称/"
    "文件损坏或产物不可用/复杂故障排查时，先加载 Skill"
    "（斜杠不是唯一入口），按 SKILL 的查库与 A/B 规则执行；"
    "纯问答与纯排版不触发。本 hook 只提醒，不替代模型判断。"
)
ESCALATED_CARD = (
    "【ai-experience-library 强制加载】本目录已记录 {n} 次失败/重试信号。"
    "下一次修复前必须先加载 Skill，按 SKILL 的查库与 A/B 规则评估，"
    "再继续；不得无记录重复试错。本 hook 只提醒，不替代模型判断。"
)
FAILURE_SIGNALS = (
    "还是不行", "又失败", "打不开", "损坏", "报错", "没解决", "未解决",
    "再试", "仍然", "不生效", "白屏", "崩溃", "失败", "不行",
)


def state_path(cwd, state_dir):
    key = hashlib.sha256(os.path.abspath(cwd).encode("utf-8")).hexdigest()[:16]
    return os.path.join(state_dir, key + ".json")


def bump_attempts(prompt, cwd, state_dir):
    """按工作目录累计失败/重试信号；换对话轮次或换方法都不清零。"""
    path = state_path(cwd, state_dir)
    now = datetime.datetime.now()
    data = {}
    try:
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    attempts = data.get("attempts") if isinstance(data.get("attempts"), int) else 0
    updated = data.get("updated_at")
    fresh = False
    if isinstance(updated, str):
        try:
            fresh = (now - datetime.datetime.fromisoformat(updated)).total_seconds() \
                < STATE_TTL_HOURS * 3600
        except ValueError:
            fresh = False
    if not fresh:
        attempts = 0
    if any(signal in prompt for signal in FAILURE_SIGNALS):
        attempts += 1
    try:
        os.makedirs(state_dir, exist_ok=True)
        with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
            json.dump({"cwd": os.path.abspath(cwd), "attempts": attempts,
                       "updated_at": now.isoformat(timespec="seconds")},
                      handle, ensure_ascii=False)
    except OSError as exc:
        sys.stderr.write(f"ai-experience-library: trigger_hint 状态写入失败（{exc}），本轮仍注入基础卡\n")
    return attempts


def build_context(prompt, cwd, state_dir):
    attempts = bump_attempts(prompt, cwd, state_dir)
    if attempts >= 2:
        return ESCALATED_CARD.format(n=attempts)
    return BASE_CARD


def selftest():
    with tempfile.TemporaryDirectory(prefix="trigger-hint-") as temp:
        failed = 0
        cwd_debug = os.path.join(temp, "debug")
        cwd_plain = os.path.join(temp, "plain")
        cases = [
            ("首轮故障提示→基础卡", "Word 文件打不开", cwd_debug, BASE_CARD, False),
            ("第二次失败→强制卡", "还是不行，换方法也失败", cwd_debug, "强制加载", True),
            ("换方法不重置→仍强制卡", "改用 python-docx 再试", cwd_debug, "强制加载", True),
            ("普通提问（新目录）→基础卡", "解释一下这个函数", cwd_plain, BASE_CARD, False),
        ]
        for name, prompt, cwd, needle, escalated in cases:
            text = build_context(prompt, cwd, temp)
            good = needle in text and (("强制加载" in text) == escalated)
            print(("PASS " if good else "FAIL ") + name)
            if not good:
                failed += 1
        payload = json.dumps({"prompt": "又失败了，还是打不开", "cwd": temp},
                             ensure_ascii=False).encode("utf-8")
        r = subprocess.run([sys.executable, os.path.abspath(__file__)], input=payload,
                           capture_output=True, env=dict(os.environ, AI_EXP_LIB_STATE_DIR=temp),
                           creationflags=CREATE_NO_WINDOW)
        good = r.returncode == 0 and b"hookSpecificOutput" in r.stdout and b"ai-experience-library" in r.stdout
        print(("PASS " if good else "FAIL ") + f"hook 模式输出 JSON (exit={r.returncode})")
        if not good:
            failed += 1
        bad = subprocess.run([sys.executable, os.path.abspath(__file__)], input=b"{not-json",
                             capture_output=True,
                             env=dict(os.environ, AI_EXP_LIB_STATE_DIR=temp),
                             creationflags=CREATE_NO_WINDOW)
        good = bad.returncode == 0 and b"fail-open" in bad.stderr
        print(("PASS " if good else "FAIL ") + f"坏输入放行并留痕 (exit={bad.returncode})")
        if not good:
            failed += 1
    if failed:
        print(f"\n{failed} 项失败")
        return 1
    print("\n✓ trigger_hint 自测全绿")
    return 0


def main():
    if "--selftest" in sys.argv:
        return selftest()
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("payload 不是对象")
        prompt = payload.get("prompt") or ""
        cwd = payload.get("cwd") or os.getcwd()
        if not isinstance(prompt, str) or not isinstance(cwd, str):
            raise ValueError("prompt/cwd 不是字符串")
    except (UnicodeDecodeError, ValueError) as exc:
        sys.stderr.write(f"ai-experience-library: trigger_hint 输入不可用（{exc}），已放行（fail-open）\n")
        return 0
    state_dir = os.environ.get("AI_EXP_LIB_STATE_DIR") or DEFAULT_STATE_DIR
    context = build_context(prompt, cwd, state_dir)
    output = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                     "additionalContext": context}}
    sys.stdout.write(json.dumps(output, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
