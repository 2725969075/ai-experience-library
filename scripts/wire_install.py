#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wire_install.py — 安装后一键接线（ai-dev-gate 触发通道）。

skill 安装只注入名称+描述，平台不自动执行；本脚本把触发接成保证通道：
  1. 默认：向项目根 AGENTS.md 幂等写入「开工查库 + 收尾强制闸门」命令块（标记块，重复运行只更新块内）。
  2. --with-hooks：向 settings.json 追加 Stop 事件 hook（stop_gate.py 机械兜底）。
     改 settings.json 属敏感操作：必须使用者明确同意后由安装方加此标志；
     写入前自动备份 settings.json.bak-<时间戳>，只追加不覆盖既有 hooks。

用法：
  python scripts/wire_install.py                     # 只接 AGENTS.md（当前目录为项目根）
  python scripts/wire_install.py --project-root DIR  # 指定项目根
  python scripts/wire_install.py --with-hooks        # 同时装 Stop hook（用户级 settings）
  python scripts/wire_install.py --with-hooks --scope project  # hook 装项目级 .qoder/settings.json
  python scripts/wire_install.py --dry-run           # 只打印将做什么，不落盘
"""
import argparse
import datetime
import io
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_GATE = os.path.join(HERE, "stop_gate.py")

BEGIN = "<!-- ai-dev-gate:begin（wire_install.py 生成，勿手改块内；重跑脚本更新） -->"
END = "<!-- ai-dev-gate:end -->"

BLOCK = BEGIN + """
## 开工强制查库（ai-dev-gate）

任何任务动手前（对齐阶段、写码前）：

1. 读 `~/.ai-casebook/00_index.md` 全文一次，按项目名/关键词检索 `cases/` 与 `_drafts/`，命中的详情文件读完再定方案。
2. 查 `~/.ai-casebook/playbooks/00_playbooks_index.md`（若存在）有无本项目操作手册，命中先读手册再定方案——形状层管「认出坑」，手册层管「怎么做」。
3. 方案里写明「查库命中哪些编号/哪本手册、据此跳过/修正哪些步骤」；一个都没命中也要写「已查，无匹配」。
4. 调试中每踩一个环境/工具坑，先回索引对形状再继续试错——已录的坑不许试错第二轮。

## 收尾强制闸门（ai-dev-gate）

任何任务在准备说「已修复 / 验证通过 / 全绿 / 完成」之前，必须先执行 ai-dev-gate 收尾流程，缺一即视为未收尾：

1. 调用 Skill `ai-dev-gate`，先补真实验证证据：目标操作真跑、退出码 0、解析出独立期望；关键闸门先种坏值见红。无法验证就写“未验证”，不许宣称通过。
2. 逐条过触发清单：同一问题调试超两轮 / 推翻自己结论 / 用户报障首判不成立 / 验证通过后被推翻 / 修复耗时超预估两倍 / 上下文压缩导致计数无法核对。
3. 命中项落到 `~/.ai-casebook/` 的 D- 草稿或既有 C- 案例变体；新草稿用 `manage_casebook.py create --source <正文> --family <族名> --dedup-checked`，次数从 1 开始。后续同形状命中用 `hit D-xxx --note <日期+一句话>`；第 2 次仍为草稿，第 3 次自动转正。不足 3 次由人工 `promote --reason --dedup-checked` 或 `discard --reason`。未命中写“无新坑、不建草稿”。
4. 产出可复用操作知识（格式规格/密钥链/工具路线/脚本）的，固化到 `~/.ai-casebook/playbooks/<项目名>/`（手册+assets 拷贝）并登记手册索引，结论逐条标【实测】/【推算】/【未决】（S10；协议 3.7）。只留工作目录不算。
5. 汇报带三节：新坑（D- 编号或“无”）/ 旧线（红线或 C- 编号，差点违反还是被挡住）/ 资产（脚本、断言或手册路径），并回答三问。
6. 跑 `python ~/.qoder/skills/ai-dev-gate/scripts/check_casebook.py`（项目级安装则用项目内路径），核对索引对账行、健康行、转正链和草稿数；退出码必须为 0。
7. 交付报告落盘后跑 `python ~/.qoder/skills/ai-dev-gate/scripts/check_report_sediment.py <报告.md>`，本轮改动的代码跑 `python ~/.qoder/skills/ai-dev-gate/scripts/check_forbidden_patterns.py <改动路径>`；两者退出码必须为 0（项目级安装则用项目内路径）。
8. 若已启用云端备份，直接修改 `playbooks/` 或 `assets/` 后运行 `python ~/.qoder/skills/ai-dev-gate/scripts/cloud_casebook.py backup`（项目级安装则用项目内路径）；受管写命令会自动触发。出现 `CLOUD BACKUP PENDING` 或退出码 2 时，只报告“本地已写入、云端待备份”。
9. 安装/更新 ai-dev-gate 后必须向使用者提供云端备份选项（不启用/GitHub/Gitee）并记录选择：不启用运行 `python ~/.qoder/skills/ai-dev-gate/scripts/cloud_casebook.py choose local`，启用由使用者提供专用私有仓库链接后运行 setup；不得代替使用者选择。未记录选择时 Stop hook 会拦截完成宣称。
10. 会话经历过上下文压缩时：先重读 skill 启动词与 `~/.ai-casebook/00_index.md`，判据计数无法核对按命中处理。

依据：skill 安装不等于自动执行（平台只注入名称+描述）；本块是项目内保证注入的触发通道，读侧（开工查库+查手册）与写侧（收尾沉淀+操作知识固化）都接。
""" + END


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


def wire_hooks(scope, project_root, dry_run):
    path = settings_path(scope, project_root)
    data = {}
    if os.path.isfile(path):
        data = json.load(io.open(path, encoding="utf-8"))
    hooks = data.setdefault("hooks", {})
    stop_list = hooks.setdefault("Stop", [])
    cmd = f'"{sys.executable}" "{STOP_GATE}"'
    for group in stop_list:
        for h in group.get("hooks", []):
            if "stop_gate.py" in h.get("command", ""):
                print(f"[hooks] Stop hook 已存在，跳过：{path}")
                return
    stop_list.append({"hooks": [{"type": "command", "command": cmd}]})
    print(f"[hooks] 将向 {path} 的 hooks.Stop 追加：{cmd}")
    if dry_run:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.isfile(path):
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bak = path + f".bak-{stamp}"
        io.open(bak, "w", encoding="utf-8").write(io.open(path, encoding="utf-8").read())
        print(f"[hooks] 已备份原配置：{bak}")
    io.open(path, "w", encoding="utf-8", newline="\n").write(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print("[hooks] 写入完成。请在 设置 → Integrations → Hooks 确认 Stop 事件已登记；"
          "登记≠已触发，实际拦截效果见 stop_gate.py --selftest 与下次收尾。")


def main():
    ap = argparse.ArgumentParser(description="ai-dev-gate 安装接线")
    ap.add_argument("--project-root", default=os.getcwd())
    ap.add_argument("--with-hooks", action="store_true",
                    help="装 Stop hook（改 settings.json，须使用者明确同意）")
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
    if args.with_hooks:
        wire_hooks(args.scope, root, args.dry_run)
    else:
        print("[hooks] 未装（默认不碰 settings.json）。使用者明确同意后加 --with-hooks。")
    return 0


if __name__ == "__main__":
    sys.exit(main())