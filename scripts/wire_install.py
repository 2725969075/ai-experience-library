#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wire_install.py — 安装后一键接线（ai-dev-gate 触发通道）。

skill 安装只注入名称+描述，平台不自动执行；本脚本把触发接成保证通道：
  1. 默认：向项目根 AGENTS.md 幂等写入「触发判定 + 开工查库 + 调试强制加载 + 收尾强制闸门」命令块（标记块，重复运行只更新块内）。
  2. --with-hooks：向 settings.json 追加 Stop 事件 hook（stop_gate.py 机械兜底）。
     改 settings.json 属敏感操作：必须使用者明确同意后由安装方加此标志；
     写入前自动备份 settings.json.bak-<时间戳>，只追加不覆盖既有 hooks。
  3. --with-prompt-hook：向 settings.json 追加 UserPromptSubmit 事件 hook
     （trigger_hint.py 每轮注入触发卡；只注入上下文，不阻断、不代替加载）。

用法：
  python scripts/wire_install.py                     # 只接 AGENTS.md（当前目录为项目根）
  python scripts/wire_install.py --project-root DIR  # 指定项目根
  python scripts/wire_install.py --with-hooks        # 同时装 Stop hook（用户级 settings）
  python scripts/wire_install.py --with-prompt-hook  # 装 UserPromptSubmit hook（用户级 settings）
  python scripts/wire_install.py --with-hooks --scope project  # hook 装项目级 .qoder/settings.json
  python scripts/wire_install.py --dry-run           # 只打印将做什么，不落盘
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import shutil
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_GATE = os.path.join(HERE, "stop_gate.py")
TRIGGER_HINT = os.path.join(HERE, "trigger_hint.py")
HOOK_TARGETS = {
    "Stop": ("stop_gate.py", STOP_GATE),
    "UserPromptSubmit": ("trigger_hint.py", TRIGGER_HINT),
}

BEGIN = "<!-- ai-dev-gate:begin（wire_install.py 生成，勿手改块内；重跑脚本更新） -->"
END = "<!-- ai-dev-gate:end -->"

BLOCK = BEGIN + """
## 触发判定（双入口，ai-dev-gate）

斜杠命令不是唯一入口。以下两条等价，命中任一条件必须主动调用 Skill `ai-dev-gate`，不得等待用户提醒：

- 显式入口：用户输入 `/ai-dev-gate`。
- 自动入口：任务命中本项目开工查库、调试强制加载或收尾强制闸门中的任一条件。

命中后先加载 Skill，再查案例库、总结已尝试方法、明确风险、制定可验证的完成标准，然后继续操作。只写「应该使用 Skill」或只提醒用户输入斜杠命令，都不算加载。

## 开工强制查库（ai-dev-gate）

任何任务动手前（对齐阶段、写码前）：

1. 读 `~/.ai-casebook/00_index.md` 全文一次，按项目名/关键词检索 `cases/` 与 `_drafts/`，命中的详情文件读完再定方案。
2. 查 `~/.ai-casebook/playbooks/00_playbooks_index.md`（若存在）有无本项目操作手册，命中先读手册再定方案——形状层管「认出坑」，手册层管「怎么做」。
3. 方案里写明「查库命中哪些编号/哪本手册、据此跳过/修正哪些步骤」；一个都没命中也要写「已查，无匹配」。
4. 调试中每踩一个环境/工具坑，先回索引对形状再继续试错——已录的坑不许试错第二轮。

## 调试强制加载（ai-dev-gate）

非编码故障排查同样适用（Word/DOCX 打不开、文件损坏、产物不可用、脚本或流程反复失败）。出现以下任一情况，在下一次修复尝试前必须调用 Skill `ai-dev-gate`，不得等到收尾：

1. 同一问题累计调试超过两轮（含换方案、改文件、反复失败；跨对话轮次、跨方法累计；换方法不重置计数）。
2. 先前的修复结论被测试推翻，或用户报障且首判不成立。
3. 已给出诊断式结论（根因/原因找到/问题解决）但尚未验证。

只读索引不算加载；必须调用 Skill，并在回复中写一行触发回执。

## 收尾强制闸门（ai-dev-gate）

任何任务在准备说「已修复 / 验证通过 / 全绿 / 完成 / 找到根因 / 问题解决」之前，必须先执行 ai-dev-gate 收尾流程，缺一即视为未收尾：

1. 调用 Skill `ai-dev-gate`，先补真实验证证据：目标操作真跑、退出码 0、解析出独立期望；关键闸门先种坏值见红。操作成功不等于问题解决：命令退出 0、文件写入成功、文件存在、修改无报错都不是验收标准；复杂故障必须验证最终交付物本身（Word 故障至少验证最终文件能正常打开、核心内容完整、无意外损坏，且验证对象就是最终交付文件）。无法验证就写“未验证”，不许宣称通过。
2. 逐条过触发清单：同一问题调试超两轮 / 推翻自己结论 / 用户报障首判不成立 / 验证通过后被推翻 / 修复耗时超预估两倍 / 产物或最终交付物可疑 / 已给出诊断式结论 / 上下文压缩导致计数无法核对（按命中处理）。
3. 命中项落到 `~/.ai-casebook/` 的 D- 草稿或既有 C- 案例变体；新草稿用 `manage_casebook.py create --source <正文> --family <族名> --dedup-checked`，次数从 1 开始。后续同形状命中用 `hit D-xxx --note <日期+一句话>`；第 2 次仍为草稿，第 3 次自动转正。不足 3 次由人工 `promote --reason --dedup-checked` 或 `discard --reason`。未命中写“无新坑、不建草稿”。
4. 产出可复用操作知识（格式规格/密钥链/工具路线/脚本）的，固化到 `~/.ai-casebook/playbooks/<项目名>/`（手册+assets 拷贝）并登记手册索引，结论逐条标【实测】/【推算】/【未决】（S10；协议 3.7）。只留工作目录不算。
5. 汇报带三节：新坑（D- 编号或“无”）/ 旧线（红线或 C- 编号，差点违反还是被挡住）/ 资产（脚本、断言或手册路径），并回答三问。
6. 跑 `python ~/.qoder/skills/ai-dev-gate/scripts/check_casebook.py`（项目级安装则用项目内路径），核对索引对账行、健康行、转正链和草稿数；退出码必须为 0。
7. 交付报告落盘后跑 `python ~/.qoder/skills/ai-dev-gate/scripts/check_report_sediment.py <报告.md>`，本轮改动的代码跑 `python ~/.qoder/skills/ai-dev-gate/scripts/check_forbidden_patterns.py <改动路径>`；两者退出码必须为 0（项目级安装则用项目内路径）。
8. 若已启用云端备份，直接修改 `playbooks/` 或 `assets/` 后运行 `python ~/.qoder/skills/ai-dev-gate/scripts/cloud_casebook.py backup`（项目级安装则用项目内路径）；受管写命令会自动触发。出现 `CLOUD BACKUP PENDING` 或退出码 2 时，只报告“本地已写入、云端待备份”。
9. 安装/更新 ai-dev-gate 后必须向使用者提供云端备份选项（不启用/GitHub/Gitee）并记录选择：不启用运行 `python ~/.qoder/skills/ai-dev-gate/scripts/cloud_casebook.py choose local`，启用由使用者提供专用私有仓库链接后运行 setup；不得代替使用者选择。未记录选择时 Stop hook 会拦截完成宣称。
10. 用户要求跳过时，流程可豁免、事实不可豁免：可跳过查库/三节/起草/手册，但未验证必须写“未验证”，不得把没跑过的检查说成通过；回复写明 `用户要求跳过：<项>；验证状态=<已验证/未验证>`。
11. 会话经历过上下文压缩时：先重读 skill 启动词与 `~/.ai-casebook/00_index.md`，判据计数无法核对按命中处理。

依据：skill 安装不等于自动执行（平台只注入名称+描述）；本块是项目内保证注入的触发通道，读侧（开工查库+查手册）、调试侧（第 3 轮强制加载）与写侧（收尾沉淀+操作知识固化）都接。斜杠命令不是唯一入口。
""" + END


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wire_agents(project_root, dry_run):
    path = os.path.join(project_root, "AGENTS.md")
    old = ""
    if os.path.isfile(path):
        old = io.open(path, encoding="utf-8").read()
    if BEGIN in old and END in old:
        pre, rest = old.split(BEGIN, 1)
        _, post = rest.split(END, 1)
        new = pre + BLOCK + post
        action = "更新已有命令块"
    elif old.strip():
        new = old.rstrip() + "\n\n" + BLOCK + "\n"
        action = "追加命令块（保留原内容）"
    else:
        new = "# 项目常设指令\n\n" + BLOCK + "\n"
        action = "新建 AGENTS.md"
    if new == old:
        print(f"[AGENTS.md] 已是最新，无需改动：{path}")
        return
    print(f"[AGENTS.md] {action}：{path}")
    if not dry_run:
        io.open(path, "w", encoding="utf-8", newline="\n").write(new)


def settings_path(scope, project_root):
    if scope == "project":
        return os.path.join(project_root, ".qoder", "settings.json")
    return os.path.join(os.path.expanduser("~"), ".qoder", "settings.json")


def wire_hooks(scope, project_root, dry_run, events):
    path = settings_path(scope, project_root)
    data = {}
    if os.path.isfile(path):
        data = json.load(io.open(path, encoding="utf-8"))
    hooks = data.setdefault("hooks", {})
    changed = False
    for event in events:
        marker, script = HOOK_TARGETS[event]
        groups = hooks.setdefault(event, [])
        exists = any(marker in h.get("command", "")
                     for group in groups for h in group.get("hooks", []))
        if exists:
            print(f"[hooks] {event} hook 已存在，跳过：{path}")
            continue
        cmd = f'"{sys.executable}" "{script}"'
        groups.append({"hooks": [{"type": "command", "command": cmd}]})
        print(f"[hooks] 将向 {path} 的 hooks.{event} 追加：{cmd}")
        changed = True
    if not changed or dry_run:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.isfile(path):
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bak = path + f".bak-{stamp}"
        # 字节复制：文本读+写会把 LF 展开成 CRLF，备份就不再是原文件的忠实副本。
        before = file_sha256(path)
        shutil.copy2(path, bak)
        after = file_sha256(bak)
        if before != after:
            raise SystemExit(
                f"[hooks] 备份校验失败：{bak} 与 {path} 的 SHA-256 不一致，已停止写入配置")
        print(f"[hooks] 已备份原配置：{bak}（SHA-256 {before[:12]}… 已核对）")
    io.open(path, "w", encoding="utf-8", newline="\n").write(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print("[hooks] 写入完成。请在 设置 → Integrations → Hooks 确认 " +
          "、".join(events) + " 事件已登记；登记≠已触发，实际效果见对应脚本的 --selftest。")


def main():
    ap = argparse.ArgumentParser(description="ai-dev-gate 安装接线")
    ap.add_argument("--project-root", default=os.getcwd())
    ap.add_argument("--with-hooks", action="store_true",
                    help="装 Stop hook（改 settings.json，须使用者明确同意）")
    ap.add_argument("--with-prompt-hook", action="store_true",
                    help="装 UserPromptSubmit hook（改 settings.json，须使用者明确同意）")
    ap.add_argument("--scope", choices=("user", "project"), default="user")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    root = os.path.abspath(args.project_root)
    if not os.path.isdir(root):
        print(f"项目根不存在：{root}")
        return 1
    if not os.path.isfile(STOP_GATE):
        print(f"缺少 stop_gate.py：{STOP_GATE}")
        return 1
    wire_agents(root, args.dry_run)
    events = []
    if args.with_hooks:
        events.append("Stop")
    if args.with_prompt_hook:
        events.append("UserPromptSubmit")
    if events:
        missing = [name for name in events if not os.path.isfile(HOOK_TARGETS[name][1])]
        if missing:
            print(f"缺少 hook 脚本：{missing}")
            return 1
        wire_hooks(args.scope, root, args.dry_run, events)
    else:
        print("[hooks] 未装（默认不碰 settings.json）。"
              "使用者明确同意后加 --with-hooks 或 --with-prompt-hook。")
    return 0


if __name__ == "__main__":
    sys.exit(main())