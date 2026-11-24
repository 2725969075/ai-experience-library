#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stop_gate.py — Stop 事件机械兜底（ai-dev-gate 第三层接线）。

由 settings.json 的 hooks.Stop 调用，stdin 收事件 JSON。
最后一条助手消息含完成宣称（已修复/验证通过/全绿/修复完成）却缺
「新坑/旧线/资产」三节时：退出码 2 阻止停止，stderr 注入提醒让 AI 补收尾。
stop_hook_active=true 时直接放行，防无限循环。

只验骨架不验真伪；纯问答/无宣称的停止一律放行。
自测：python scripts/stop_gate.py --selftest
"""
import json
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CLAIM_WORDS = ("已修复", "验证通过", "测试全绿", "全绿", "修复完成", "修改完成")
SECTIONS = ("新坑", "旧线", "资产")


def evaluate(payload):
    """返回 (exit_code, stderr_text)。"""
    if payload.get("stop_hook_active"):
        return 0, ""
    msg = payload.get("last_assistant_message") or ""
    if not any(w in msg for w in CLAIM_WORDS):
        return 0, ""
    missing = [s for s in SECTIONS if s not in msg]
    if not missing:
        return 0, ""
    text = (
        "ai-dev-gate 收尾闸门拦截：检测到完成宣称，但汇报缺少三节中的 "
        + "、".join(missing)
        + "。请先调用 ai-dev-gate 完成收尾：补真实命令、退出码和解析结果；"
        "逐条过触发清单；新草稿用 manage_casebook.py create 计 1，后续命中用 hit 计次，"
        "第 3 次自动转正，不足 3 次人工 promote/discard；未命中写“无新坑、不建草稿”；"
        "汇报补齐「新坑/旧线/资产」三节并答三问；跑 check_casebook.py 核对账目。完成后再结束。"
    )
    return 2, text


def selftest():
    cases = [
        ("宣称缺三节→拦截", {"last_assistant_message": "已修复，闸门绿。"}, 2),
        ("宣称带三节→放行", {"last_assistant_message": "已修复。新坑：无 旧线：C-029 资产：scripts/x.py"}, 0),
        ("无宣称→放行", {"last_assistant_message": "这个函数的作用是排序。"}, 0),
        ("stop_hook_active→放行防循环", {"stop_hook_active": True, "last_assistant_message": "已修复。"}, 0),
        ("空消息→放行", {}, 0),
        ("缺部分节→拦截并点名", {"last_assistant_message": "验证通过。新坑：无"}, 2),
    ]
    failed = 0
    for name, payload, want in cases:
        code, text = evaluate(payload)
        good = code == want and (want != 2 or "资产" in text or "旧线" in text)
        print(("PASS " if good else "FAIL ") + name + f" (exit={code})")
        if not good:
            failed += 1
    if failed:
        print(f"\n{failed} 项失败")
        return 1
    print("\n✓ stop_gate 自测全绿")
    return 0


def selftest_pipe():
    """子进程走真实 stdin 管道；强制关 UTF-8 模式，复现 Windows GBK 默认解码。"""
    import os
    env = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="")
    cases = [
        ("管道·宣称缺节→exit2", {"last_assistant_message": "已修复，全部通过。"}, 2),
        ("管道·带三节→exit0", {"last_assistant_message": "已修复。新坑：无 旧线：C-029 资产：a.py"}, 0),
        ("管道·防循环→exit0", {"stop_hook_active": True, "last_assistant_message": "已修复。"}, 0),
    ]
    failed = 0
    for name, payload, want in cases:
        r = subprocess.run([sys.executable, os.path.abspath(__file__)],
                           input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                           capture_output=True, env=env)
        good = r.returncode == want and (want != 2 or "新坑".encode("utf-8") in r.stderr)
        print(("PASS " if good else "FAIL ") + name + f" (exit={r.returncode})")
        if not good:
            failed += 1
    if failed:
        print(f"\n{failed} 项失败")
        return 1
    print("\n✓ stop_gate 管道自测全绿（GBK 默认环境下 UTF-8 宣称仍命中）")
    return 0


def main():
    if "--selftest" in sys.argv:
        return selftest()
    if "--selftest-pipe" in sys.argv:
        return selftest_pipe()
    try:
        # Windows 重定向 stdin 默认按 GBK 解码，UTF-8 中文宣称会变乱码永不命中；
        # 必须读原始字节显式按 UTF-8 解码（宿主事件 JSON 为 UTF-8）。
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    code, text = evaluate(payload)
    if code == 2:
        sys.stderr.write(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())