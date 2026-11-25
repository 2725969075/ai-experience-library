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
  4. --with-observe-hook：向 settings.json 追加 Stop 事件非阻断观察 hook
     （hook_observe.py 只提醒/记录事实，不阻断、不写案例/索引/同步状态/配置）。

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
OBSERVE_HOOK = os.path.join(HERE, "hook_observe.py")
HOOK_TARGETS = {
    "Stop": ("stop_gate.py", STOP_GATE),
    "UserPromptSubmit": ("trigger_hint.py", TRIGGER_HINT),
}
OBSERVE_TARGETS = {
    "Stop": ("hook_observe.py", OBSERVE_HOOK),
}

BEGIN = "<!-- ai-dev-gate:begin（wire_install.py 生成，勿手改块内；重跑脚本更新） -->"
END = "<!-- ai-dev-gate:end -->"

BLOCK = BEGIN + """
## 触发判定（双入口，ai-dev-gate）

斜杠命令不是唯一入口。命中条件时必须主动调用 Skill `ai-dev-gate`，不得等待用户提醒。只写「应该使用 Skill」不算加载。

## 开工查库（ai-dev-gate）

1. 有 v2 索引时运行 `python scripts/search_memory.py --casebook <库路径> --query "<任务关键词>" --limit 5`：小索引返回精简 entries，大索引返回候选 ≤5；默认排除 superseded/archived。
2. 真实 legacy 库在 Phase 5 迁移前按旧索引只读，不强行 rebuild；再查 `playbooks/00_playbooks_index.md`（若存在）。
3. 命中后只打开候选详情（默认 ≤5 条）或手册，再定方案；方案写明命中编号/手册名，没命中写「已查，无匹配」。
4. 调试中踩环境/工具坑，先回索引对形状再继续。

## 调试强制加载（ai-dev-gate）

同一问题累计调试超过两轮、修复结论被推翻、用户报障且首判不成立、或已给出诊断式结论但未验证时，在下一次修复前必须调用 Skill 并写触发回执；不得无记录重复试错。

## 收尾（ai-dev-gate）

1. 调用 Skill 补真实验证：目标操作真跑、退出码 0、解析出独立期望；关键闸门先种坏值见红；无法验证写「未验证」。
2. 逐条过触发清单；命中项落到案例或手册。
3. 同形状 v2 C- 用 `manage_casebook.py update --note` 追加证据；新形状用 `create --casebook <库路径> --source <正文> --origin <source枚举> --dedup-checked` 新建 C- provisional；旧 D-/legacy C- 在 Phase 5 前只读。
4. 可信度/生命周期用 `status C-xxx --to verified/superseded/archived --reason`；不再使用三次命中。
5. 产出可复用操作知识时固化到 `playbooks/<项目名>/`，结论标【实测】/【推算】/【未决】。
6. 运行 `python scripts/check_casebook.py --casebook <库路径> --mode auto`，退出码必须为 0；报告三节改为按用户/项目要求可选，不再强制。
7. Phase 3：配置启用时本地写成功触发分离同步；本地写成功不等于同步成功，状态用 `sync_memory.py status` 查看；同步失败不回滚本地。
8. Phase 4：真实遵循度记录在 Skill 仓库的 `docs/test/real-adherence-log.md`，每条样本附证据，`query=0`/`B=0` 不设改善目标、不做承诺，记录缺口不惩罚；不作门禁。

## 可选 hook（Phase 4 测试路径）

`wire_install.py --with-prompt-hook`（触发卡）与 `--with-observe-hook`（非阻断会话结束观察）只触发、不改变语义；`--with-hooks` 是 legacy 阻断闸门，不进入 Phase 4 记忆触发路径。改 `settings.json` 必须使用者明确同意；真实库 hook 启用需产品负责人单独确认；测试只在临时项目/测试配置进行。hook 不能代替模型调用 Skill；没有 hook 时 SKILL-only 仍可工作。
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


def wire_hooks(scope, project_root, dry_run, events, targets=HOOK_TARGETS):
    path = settings_path(scope, project_root)
    data = {}
    if os.path.isfile(path):
        data = json.load(io.open(path, encoding="utf-8"))
    hooks = data.setdefault("hooks", {})
    changed = False
    for event in events:
        marker, script = targets[event]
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
                    help="装 UserPromptSubmit 触发 hook（改 settings.json，须使用者明确同意）")
    ap.add_argument("--with-observe-hook", action="store_true",
                    help="装 Stop 非阻断观察 hook（改 settings.json，须使用者明确同意）")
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
    if args.with_hooks and args.with_observe_hook:
        print("Stop 事件只能选一种：--with-hooks（legacy 阻断）或 --with-observe-hook（只触发）")
        return 1
    wire_agents(root, args.dry_run)
    events = []
    targets = HOOK_TARGETS
    if args.with_hooks:
        events.append("Stop")
    if args.with_prompt_hook:
        events.append("UserPromptSubmit")
    if args.with_observe_hook:
        events.append("Stop")
        targets = OBSERVE_TARGETS
    if events:
        missing = [name for name in events if not os.path.isfile(targets[name][1])]
        if missing:
            print(f"缺少 hook 脚本：{missing}")
            return 1
        wire_hooks(args.scope, root, args.dry_run, events, targets)
    else:
        print("[hooks] 未装（默认不碰 settings.json）。"
              "使用者明确同意后加 --with-hooks / --with-prompt-hook / --with-observe-hook。")
    return 0


if __name__ == "__main__":
    sys.exit(main())