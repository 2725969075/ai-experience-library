#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stop_gate.py — Stop 事件机械兜底（ai-experience-library 第三层接线）。

由 settings.json 的 hooks.Stop 调用，stdin 收事件 JSON。
最后一条助手消息含完成宣称（已修复/验证通过/全绿/修复完成/完成）却缺
「新坑/旧线/资产」三节，或本机尚未记录案例库云端备份选择时：
退出码 2 阻止停止，stderr 注入提醒让 AI 补收尾。
stop_hook_active=true 时直接放行，防无限循环。

只验骨架不验真伪；纯问答/无宣称的停止一律放行。
宣称判定只看本轮自己的陈述：引用/代码块里的词不算宣称，引用里的讨论标记也不能豁免外部宣称。
坏输入（非 JSON / 非对象事件）一律放行不阻塞主流程（fail-open），只在 stderr 留一行提示。
选择记录读 ~/.ai-exp-lib/cloud.json（AI_EXP_LIB_CONFIG 环境变量可隔离自测）；
choose local 或 setup 任一记录后，选择闸门不再拦截。
自测：python scripts/stop_gate.py --selftest
"""
import json
import os
import re
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

CLAIM_WORDS = ("已修复", "验证通过", "测试全绿", "全绿", "修复完成", "修改完成",
               "修好了", "已经修好", "搞定了", "问题解决了", "修复完毕",
               "根因是", "根因找到", "找到原因", "已解决")
# 诊断式结论也是完成宣称：复杂故障排查给出「根因/原因找到/已解决」时，
# 同样要求验证状态和三节，防止把「命令跑通」当成问题解决。
# 明确声明本轮非完成汇报的讨论语境；与强宣称词同时出现时不排除（防借讨论语境夹带宣称）。
DISCUSSION_MARKERS = ("只是解释", "只是讨论", "只是审查", "没有改动文件", "未改动文件",
                      "不修改文件", "没有修改文件", "本轮没有改动", "纯问答")
SECTIONS = ("新坑", "旧线", "资产")
DEFAULT_CONFIG = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "cloud.json")
SECTION_REMINDER = (
    "检测到完成宣称，但汇报缺少三节中的 {missing}。"
    "请先调用 ai-experience-library 完成收尾：补真实命令、退出码和解析结果；"
    "值得记时先用 sediment.py probe 查重并读详情，再用 create/append 写入测试库；"
    "不值得记写“本次无需沉淀”；真实库保持只读；"
    "本 legacy 闸门仍要求补齐「新坑/旧线/资产」三节；跑 check_casebook.py 核对账目。"
)
CHOICE_REMINDER = (
    "本机尚未记录案例库云端备份选择：必须向使用者提供选项（不启用/GitHub/Gitee），"
    "不启用运行 cloud_casebook.py choose local，启用由使用者提供专用私有仓库链接后运行 setup；"
    "不得代替使用者选择。"
)


def choice_recorded():
    path = os.environ.get("AI_EXP_LIB_CONFIG") or DEFAULT_CONFIG
    try:
        with open(path, encoding="utf-8") as handle:
            config = json.load(handle)
    except (OSError, ValueError):
        return False
    if not isinstance(config, dict):
        return False
    return bool(config.get("repo")) or config.get("choice") in ("local", "github", "gitee")


STRONG_CLAIMS = ("已修复", "验证通过", "修复完成", "修改完成", "修好了", "已经修好",
                 "搞定了", "问题解决了", "修复完毕")

# 文档（SKILL.md:3/22、protocol-v3.4.md:16、README.md:215/260）把裸「完成」列为受约束宣称：
# 已完成/完成了/任务完成必须拦截。否定式（未完成/没完成/无法完成）与时序用法
#（完成后/完成前/完成时/完成中）不是完成宣称，排除掉以压低误报。
COMPLETION_CLAIM = re.compile(
    r"(?<!未)(?<!没)(?<!不)(?<!无法)(?<!没有)(?<!未能)(?<!难以)(?<!不能)完成(?![后前时中率])")

# 引用、代码块、行内代码与整行引用里的讨论标记不构成本轮声明，不得豁免弱宣称（F-12-02）。
QUOTED_SEGMENTS = re.compile(
    r"```.*?```|~~~.*?~~~|`[^`\n]*`|(?m:^[ \t]*>[^\n]*$)|"
    r"\"[^\"\n]*\"|“[^”\n]*”|「[^」\n]*」|『[^』\n]*』",
    re.S)


def strip_quoted(message):
    """移除引用/代码语境，只留本轮自己的陈述。"""
    return QUOTED_SEGMENTS.sub(" ", message)


# 引用段里的宣称只有在本轮陈述里出现引用/示例语境词时才按转述处理；
# 单纯把宣称包进代码或引号不构成豁免（防「状态：`已完成`」式绕过）。
QUOTE_CONTEXT_CUES = ("示例", "引用", "原话", "含义", "意思", "解释", "讨论",
                      "文档", "规则", "格式", "枚举", "这句话")


def _claim_present(text):
    if any(w in text for w in STRONG_CLAIMS):
        return True
    if COMPLETION_CLAIM.search(text):
        return True
    if any(w in text for w in CLAIM_WORDS) and not any(m in text for m in DISCUSSION_MARKERS):
        return True
    return False


def has_completion_claim(msg):
    """两道闸共用：判定分两层。

    1. 本轮自己的陈述（剥离引用/代码块后）里出现宣称 → 直接命中；
    2. 宣称只出现在引用/代码块里时，本轮陈述必须明确带引用/示例语境词才按转述放行；
       没有语境词就把宣称包进代码或引号，仍按宣称处理。
    引用里的讨论标记不能豁免引用外的宣称（判定始终先剥引用）。
    """
    own = strip_quoted(msg)
    if _claim_present(own):
        return True
    if _claim_present(msg) and not any(cue in own for cue in QUOTE_CONTEXT_CUES):
        return True
    return False


def evaluate(payload, choice=None):
    """返回 (exit_code, stderr_text)。choice=None 时读本机选择记录。"""
    if payload.get("stop_hook_active"):
        return 0, ""
    msg = payload.get("last_assistant_message") or ""
    if not has_completion_claim(msg):
        return 0, ""
    if choice is None:
        choice = choice_recorded()
    missing = [s for s in SECTIONS if s not in msg]
    if not missing and choice:
        return 0, ""
    parts = []
    if missing:
        parts.append(SECTION_REMINDER.format(missing="、".join(missing)))
    if not choice:
        parts.append(CHOICE_REMINDER)
    return 2, "ai-experience-library 收尾闸门拦截：" + " ".join(parts) + " 完成后再结束。"


def selftest():
    full = "已修复。新坑：无 旧线：C-029 资产：scripts/x.py"
    cases = [
        ("宣称缺三节→拦截", {"last_assistant_message": "已修复，闸门绿。"}, True, 2, "资产"),
        ("宣称带三节→放行", {"last_assistant_message": full}, True, 0, None),
        ("无宣称→放行", {"last_assistant_message": "这个函数的作用是排序。"}, True, 0, None),
        ("stop_hook_active→放行防循环", {"stop_hook_active": True, "last_assistant_message": "已修复。"}, False, 0, None),
        ("空消息→放行", {}, False, 0, None),
        ("缺部分节→拦截并点名", {"last_assistant_message": "验证通过。新坑：无"}, True, 2, "旧线"),
        ("带三节但无选择记录→拦截", {"last_assistant_message": full}, False, 2, "云端备份选择"),
        ("无宣称且无选择→放行", {"last_assistant_message": "这个函数的作用是排序。"}, False, 0, None),
        ("缺三节且无选择→双问题拦截", {"last_assistant_message": "已修复，闸门绿。"}, False, 2, "云端备份选择"),
        ("口语宣称缺三节→拦截", {"last_assistant_message": "已经修好了，测试都过了。"}, True, 2, "新坑"),
        ("搞定式宣称缺三节→拦截", {"last_assistant_message": "问题搞定了，跑了一遍没报错。"}, True, 2, "新坑"),
        ("讨论语境弱宣称→放行", {"last_assistant_message": "本轮只是解释代码：check_all 自测全绿，没有改动文件。"}, True, 0, None),
        ("讨论语境夹带强宣称→仍拦截", {"last_assistant_message": "只是解释一下：已修复。"}, True, 2, "新坑"),
        ("完成宣称（已完成）缺三节→拦截", {"last_assistant_message": "任务已完成。"}, True, 2, "新坑"),
        ("完成宣称（完成了）缺三节→拦截", {"last_assistant_message": "完成了。"}, True, 2, "新坑"),
        ("完成宣称（裸完成）缺三节→拦截", {"last_assistant_message": "收尾完成。"}, True, 2, "新坑"),
        ("否定式未完成→放行", {"last_assistant_message": "尚未完成分析，下一步继续。"}, True, 0, None),
        ("完成宣称带三节→放行", {"last_assistant_message": full + " 已完成。"}, True, 0, None),
        ("代码块里的讨论标记→不豁免弱宣称", {"last_assistant_message": "```\n纯问答\n```\n检查全绿。"}, True, 2, "新坑"),
        ("引号里的讨论标记→不豁免弱宣称", {"last_assistant_message": "用户说“只是解释”，但测试全绿。"}, True, 2, "新坑"),
        ("引用里的完成词→不误拦", {"last_assistant_message": "文档要求：说「任务已完成」时必须带三节，这里在解释规则。"}, True, 0, None),
        ("代码块里的完成词→不误拦", {"last_assistant_message": "示例：\n```\n已修复。\n```\n只是格式示例。"}, True, 0, None),
        ("代码块标记不豁免外部完成宣称", {"last_assistant_message": "```\n纯问答\n```\n任务已完成。"}, True, 2, "新坑"),
        ("讨论标记不豁免完成宣称", {"last_assistant_message": "本轮只是解释代码：任务已完成。"}, True, 2, "新坑"),
        ("行内代码包装的完成宣称→仍拦截", {"last_assistant_message": "状态：`已完成`"}, True, 2, "新坑"),
        ("无语境说明的代码块宣称→仍拦截", {"last_assistant_message": "```\n已修复\n```"}, True, 2, "新坑"),
        ("诊断式结论（根因是）缺三节→拦截", {"last_assistant_message": "根因是 Word 的恢复提示。"}, True, 2, "新坑"),
        ("诊断式结论（找到原因）缺三节→拦截", {"last_assistant_message": "找到原因了，是恢复提示。"}, True, 2, "新坑"),
        ("诊断式结论（已解决）缺三节→拦截", {"last_assistant_message": "已解决。"}, True, 2, "新坑"),
        ("诊断式结论带三节→放行", {"last_assistant_message": "根因是 X。新坑：无 旧线：无 资产：无"}, True, 0, None),
        ("讨论语境诊断式→放行", {"last_assistant_message": "本轮只是解释：根因是历史遗留注释。"}, True, 0, None),
    ]
    failed = 0
    for name, payload, choice, want, needle in cases:
        code, text = evaluate(payload, choice=choice)
        good = code == want and (needle is None or needle in text)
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
    env_base = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="")
    full = "已修复。新坑：无 旧线：C-029 资产：a.py"
    with tempfile.TemporaryDirectory(prefix="stop-gate-selftest-") as temp:
        recorded = os.path.join(temp, "recorded.json")
        with open(recorded, "w", encoding="utf-8") as handle:
            json.dump({"version": 1, "enabled": False, "choice": "local"}, handle)
        absent = os.path.join(temp, "absent.json")
        cases = [
            ("管道·宣称缺节→exit2", {"last_assistant_message": "已修复，全部通过。"}, recorded, 2, "新坑"),
            ("管道·完成宣称缺节→exit2", {"last_assistant_message": "任务已完成。"}, recorded, 2, "新坑"),
            ("管道·诊断式结论缺节→exit2", {"last_assistant_message": "根因是恢复提示。"}, recorded, 2, "新坑"),
            ("管道·引用里的完成词→exit0", {"last_assistant_message": "用户原话是「已完成」，我在核对含义。"}, recorded, 0, None),
            ("管道·带三节→exit0", {"last_assistant_message": full}, recorded, 0, None),
            ("管道·防循环→exit0", {"stop_hook_active": True, "last_assistant_message": "已修复。"}, absent, 0, None),
            ("管道·带三节无选择→exit2", {"last_assistant_message": full}, absent, 2, "云端备份选择"),
        ]
        failed = 0
        for name, payload, config, want, needle in cases:
            env = dict(env_base, AI_EXP_LIB_CONFIG=config)
            r = subprocess.run([sys.executable, os.path.abspath(__file__)],
                               input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                               capture_output=True, env=env,
                               creationflags=CREATE_NO_WINDOW)
            good = r.returncode == want and (needle is None or needle.encode("utf-8") in r.stderr)
            print(("PASS " if good else "FAIL ") + name + f" (exit={r.returncode})")
            if not good:
                failed += 1
        r = subprocess.run([sys.executable, os.path.abspath(__file__)],
                           input=b"{not-json", capture_output=True,
                           env=dict(env_base, AI_EXP_LIB_CONFIG=absent),
                           creationflags=CREATE_NO_WINDOW)
        good = r.returncode == 0 and b"fail-open" in r.stderr
        print(("PASS " if good else "FAIL ") + f"管道·坏输入放行并留痕 (exit={r.returncode})")
        if not good:
            failed += 1
    if failed:
        print(f"\n{failed} 项失败")
        return 1
    print("\n✓ stop_gate 管道自测全绿（GBK 默认环境下 UTF-8 宣称仍命中）")
    return 0


def note_fail_open(reason):
    sys.stderr.write(f"ai-experience-library: 事件输入不可用（{reason}），已放行（fail-open）\n")


def main():
    if "--selftest" in sys.argv:
        return selftest()
    if "--selftest-pipe" in sys.argv:
        return selftest_pipe()
    try:
        # Windows 重定向 stdin 默认按 GBK 解码，UTF-8 中文宣称会变乱码永不命中；
        # 必须读原始字节显式按 UTF-8 解码（宿主事件 JSON 为 UTF-8）。
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception as error:
        note_fail_open(type(error).__name__)
        return 0
    if not isinstance(payload, dict):
        note_fail_open("非对象 JSON")
        return 0
    code, text = evaluate(payload)
    if code == 2:
        sys.stderr.write(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())