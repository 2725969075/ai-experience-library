# ai-experience-library v2.1.0 · AI 完整安装指南

本指南供替用户安装 ai-experience-library 的 AI 助手执行。默认发布源是固定 Tag **`v2.1.0`**（GitHub 主仓与 Gitee 镜像同 Tag 同内容），不是 `master` 或 `main`。

## 1. 不可越过的授权边界

开始前先读取用户现有安装和配置。不得擅自：

- 覆盖、删除或替换已有 `~/.qoder/skills/ai-experience-library`、`settings.json`、`AGENTS.md` 或其他配置；
- 修改真实案例库 `~/.ai-casebook`，或 `AI_EXP_LIB_REAL_CASEBOOK` 指向的任何库；
- 删除用户数据、使用 `--force` 重建案例库、执行 `git clean/reset` 或清理用户工作区；
- 上传真实案例、个人日志、设备信息、测试数据、密钥或令牌；
- 代替用户选择云端备份，或把测试库当生产库。

确需变更时，先备份并展示差异，取得用户明确同意后再写。发现隐私泄露、数据破坏风险、远程历史冲突或核心组件缺失，立即停止并报告。

## 2. 前置条件

- Git 可用；
- Python 3.9+ 可用；
- Qoder 的 Skill 与 Hook 配置路径可写；
- 用户级默认安装目录：`~/.qoder/skills/ai-experience-library`；
- Windows 上也可使用 `%USERPROFILE%\.qoder\skills\ai-experience-library`。

下文使用三个占位值，执行前必须替换为实际值：

- `<PYTHON_ABS>`：实际运行检查的 Python 解释器绝对路径；
- `<SKILL_ROOT_ABS>`：完整 Skill 仓库的绝对路径；
- `<PROJECT_ROOT>`：需要写入项目 `AGENTS.md` 的项目根目录。

Python 路径可用 `python -c "import sys; print(sys.executable)"` 获取；若平台不支持该命令，用 `where python` 或 `command -v python3` 定位后再确认版本。不要引用会漂移的 shim 作为唯一保障。

## 3. 从固定 Tag 获取完整仓库

```bash
RELEASE_TAG=v2.1.0
# 双平台任选其一：GitHub（主）或 Gitee（镜像），同 Tag 同内容
REPO_URL=https://github.com/2725969075/ai-experience-library.git
# REPO_URL=https://gitee.com/lucze/ai-experience-library.git
SKILL_ROOT="$HOME/.qoder/skills/ai-experience-library"

if [ -e "$SKILL_ROOT" ]; then
  printf '目标已存在，停止安装：%s\n' "$SKILL_ROOT"
  exit 1
fi

mkdir -p "$(dirname "$SKILL_ROOT")"
git clone --branch "$RELEASE_TAG" --depth 1 "$REPO_URL" "$SKILL_ROOT"
git -C "$SKILL_ROOT" describe --tags --exact-match
```

最后一条命令必须输出 `v2.1.0`。不得改用 `master`/`main`，不得用 `git pull` 或文件覆盖升级已有安装。

已有旧版时：先确认用户是否保留；得到确认后把旧目录移到 Skill 加载目录之外备份，再执行上面的全新安装。不得在两个加载目录留下同名 Skill。

## 4. 核对完整发布包

安装目标必须包含以下内容，不能只复制 `SKILL.md`：

```text
SKILL.md
README.md
AI_INSTALL_GUIDE.md
CHANGELOG.md
CONTRIBUTING.md
LICENSE
references/protocol-v3.4.md
references/startup-prompt.md
references/examples.md
assets/casebook_seed/
assets/reflection_draft_template.md
assets/incident_ledger_template.md
assets/external_case_ids.txt
scripts/
.gitignore
```

`scripts/` 中与安装核心直接相关的组件：

| 用途 | 必需文件 |
|---|---|
| Skill/结构检查 | `check_skill.py`、`check_all.py`、`check_forbidden_patterns.py` |
| 案例库初始化与管理 | `init_casebook.py`、`manage_casebook.py`、`casebook_model.py` |
| 检索与隐私 | `search_memory.py`、`privacy_filter.py` |
| P1 自动检索 | `recall_hook.py` |
| P2 收尾提醒与写入 | `sediment_hook.py`、`sediment.py` |
| P3/P4 使用反馈 | `usage_feedback.py` |
| P5 质量闭环 | `experience_quality.py` |
| 账目与迁移 | `check_casebook.py`、`casebook_manifest.py`、`create_staging.py`、`casebook_approval.py`、`check_approvals.py`、`switch_casebook.py`、`migrate_casebook_v2.py`、`migrate_casebook_ascii.py` |
| 可选云同步 | `sync_memory.py`、`cloud_casebook.py` |

`wire_install.py`、`stop_gate.py`、`trigger_hint.py`、`hook_observe.py` 是旧接线/兼容组件，不是 P1/P2 默认安装路径。测试脚本 `test_*.py` 随包提供，但运行时测试数据不得进入仓库。

## 5. 初始化独立测试库

P1/P2 默认闭环使用测试库，不触碰真实案例库：

```bash
TEST_ROOT="$HOME/.ai-casebook-test"
TEST_BOOK="$TEST_ROOT/default"

if [ ! -e "$TEST_BOOK" ]; then
  python "$SKILL_ROOT/scripts/init_casebook.py" --target "$TEST_BOOK"
fi

python "$SKILL_ROOT/scripts/check_casebook.py" --casebook "$TEST_BOOK" --mode auto
```

要求：

- `TEST_BOOK` 必须是测试根下的子目录，不能等于测试根本身；
- 已有测试库先检查，不使用 `--force`；
- 不在真实 `~/.ai-casebook` 中创建示例案例；
- 测试库内容属于本地运行数据，不提交到 Skill 仓库。

## 6. 新建 P1/P2 配置文件

配置根目录为 `~/.ai-exp-lib/`。文件不存在时才可新建；已存在时必须先读取、备份，经用户确认后只合并缺省键，保留未知键和原值。

### P1：`~/.ai-exp-lib/recall.json`

```json
{
  "enabled": true,
  "casebook": "~/.ai-casebook-test/default",
  "top_n": 3,
  "cooldown_minutes": 10,
  "max_per_session": 3
}
```

`casebook` 也可省略：Hook 从项目向上查找 `.ai-casebook`，再回退测试根下 `default` 库（即上例 P2 写入库），最后回退 `~/.ai-casebook`（真实库，只读）。显式指向真实库时仍只读。建议 `casebook` 始终与 `sediment.json` 的 `casebook` 保持同值；两处不一致或自动回退到真实库时，注入卡会给出提示（有命中注入时可见）。

### P2：`~/.ai-exp-lib/sediment.json`

```json
{
  "enabled": true,
  "casebook": "~/.ai-casebook-test/default",
  "cooldown_minutes": 20,
  "max_per_session": 3,
  "min_reply_chars": 80
}
```

P2 Hook 只提醒，不写案例。实际写入由模型按 SKILL 判断后调用 `sediment.py`；`create/append` 仍会拒绝真实库、Legacy 库和测试根外的路径。

## 7. 注册 P1/P2 Hook

Qoder 用户级配置文件为 `~/.qoder/settings.json`。Windows 上为 `%USERPROFILE%\.qoder\settings.json`。

### 7.1 先备份，再合并

1. 读取现有 JSON；不存在时也先确认允许创建。
2. 写入前做字节级备份，并记录备份的 SHA-256。
3. 只向现有 `hooks.UserPromptSubmit` 和 `hooks.Stop` 数组追加缺失项。
4. 保留所有其他字段、Hook、顺序和未知配置；不得用示例 JSON 整体覆盖。
5. 写入后重新解析 JSON，并确认备份字节与备份哈希一致。

### 7.2 需要追加的结构

把占位值替换为实际绝对路径。Windows 路径在 JSON 中使用正斜杠，避免反斜杠转义问题。

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "\"<PYTHON_ABS>\" \"<SKILL_ROOT_ABS>/scripts/recall_hook.py\""
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "\"<PYTHON_ABS>\" \"<SKILL_ROOT_ABS>/scripts/sediment_hook.py\""
          }
        ]
      }
    ]
  }
}
```

如果对应事件已有数组，追加上述 group；已有同一脚本命令时去重，不重复注册。不要删除旧 Hook 来“简化”配置。

`wire_install.py` 不会注册这两个 P1/P2 Hook。除非用户单独授权，不运行它的 `--with-hooks`、`--with-prompt-hook` 或 `--with-observe-hook`。

### 7.3 WorkBuddy 平台接线（实测可用）

WorkBuddy 5.6+ 的 hooks 配置在 `~/.workbuddy/settings.json` 的 `hooks` 键，格式与 Claude Code 兼容，配置实时生效。7.2 的结构与追加规则原样适用，仅两处平台差异：

- 配置文件是 `%USERPROFILE%\.workbuddy\settings.json`（顶层已有 `sandbox` 等键时只追加 `hooks` 键，不得整体覆盖）。
- `Stop` 事件不保证携带 `last_assistant_message`；`sediment_hook.py` 对缺失字段 fail-open 跳过，不会阻断任务。

实测记录（2026-12-01，WorkBuddy 桌面版）：`UserPromptSubmit` → `recall_hook.py` 注入候选卡成功；`Stop` → `sediment_hook.py` 输出 `{"decision": "block", "reason": ...}` 收尾提醒成功；hook 脚本对 WorkBuddy 的 payload 字段（`prompt`/`cwd`/`session_id`）无需适配。

### 7.4 legacy_redline 案例与例外台账位置

`docs/design/phase5-redline-exceptions.json` 是**安装机器本地的数据**，不属于发布包（v2.0.0 起从仓库移除，避免绑定具体案例哈希）。案例库含 `legacy_redline: true` 案例时（Phase 5 迁移产物），`check_casebook.py` 与写入管线会要求该文件存在于 Skill 安装目录的 `docs/design/` 下，否则账目校验报「例外台账不可用」并阻止写入。

典型来源是迁移工作区（如 `~/.ai-casebook-migration-work/phase5-redline-exceptions.json`）。台账条目的审批字段允许留空（pending 状态只产生 WARN）；补签批准由产品负责人执行。

## 8. 项目 AGENTS.md 接线（可选）

需要项目级动作口令时，先 dry-run：

```bash
python "$SKILL_ROOT/scripts/wire_install.py" --project-root "<PROJECT_ROOT>" --dry-run
```

展示变更并取得同意后，去掉 `--dry-run` 执行。该脚本只幂等更新标记块，不应整体覆盖 `AGENTS.md`；已有冲突内容时停止并交用户处理。

## 9. 重载并做最小验证

```bash
python "$SKILL_ROOT/scripts/check_skill.py"
python "$SKILL_ROOT/scripts/recall_hook.py" --selftest
python "$SKILL_ROOT/scripts/sediment_hook.py" --selftest
python "$SKILL_ROOT/scripts/sediment.py" --selftest
```

然后重启会话或重载 Skill/Hook，用 `/skills list` 确认只加载一个 `ai-experience-library`。

必须区分三层结果：

1. **脚本自测通过**：只证明脚本可运行；
2. **Hook 已注册**：只证明配置已写入；
3. **真实会话生效**：新会话中实际出现 P1 注入块或 P2 提醒，并有对应事件记录。

只有第 3 层得到证据，才能报告“自动检索/自动收尾提醒已生效”。Hook 失败或坏输入会 fail-open，不阻断任务，因此“任务能继续”不等于 Hook 已触发。

## 10. P1/P2 记忆闭环怎么用

### P1：会话首轮自动检索

`recall_hook.py` 读取任务描述，调用 `search_memory.py`，注入不超过 3 条候选、信号摘要和详情路径。模型仍必须：

- 读取候选详情；
- 判断是否适用；
- 不适用时不得照搬；
- 在方案中写明命中编号或“已查，无匹配”。

状态与事件只写 `~/.ai-exp-lib/recall/`，不保存任务正文、查询词或本机路径。

### P2：任务边界提醒与受控写入

`sediment_hook.py` 在 Stop 事件中按回复长度、任务信号、结论标记、冷却和会话上限判断是否提醒一次。它不判断经验价值，也不写库。

值得记时：

```bash
python "$SKILL_ROOT/scripts/sediment.py" probe \
  --casebook "$TEST_BOOK" --query "<经验摘要>"

python "$SKILL_ROOT/scripts/sediment.py" append \
  --casebook "$TEST_BOOK" C-xxx --note "<日期 + 新证据>"

python "$SKILL_ROOT/scripts/sediment.py" create \
  --casebook "$TEST_BOOK" --draft "<草稿.md>" \
  --origin execution_failure --dedup-checked
```

- 同根因用 `append`；新根因才用 `create`；
- `create` 前必须先 `probe` 并读候选详情；
- 草稿可用 `assets/reflection_draft_template.md`；
- 只有 JSON `ok=true` 才算写入成功；
- 写入失败或复验回滚必须一行披露，不得绕过脚本手改案例或索引；
- 不值得记时写“本次无需沉淀”。

## 11. P3/P4/P5 可选配置

这三项不是 P1/P2 的前置条件。默认缺省关闭；只有用户明确要求时才创建配置。

### P3/P4 测试反馈：`~/.ai-exp-lib/usage.json`

```json
{
  "enabled": true,
  "mode": "test",
  "test_root": "~/.ai-casebook-test",
  "log_root": "~/.ai-casebook-test/usage-logs"
}
```

测试日志必须位于测试根下的独立目录。生产反馈必须使用 `mode=production`、独立 `log_root` 和显式 `allowed_production_roots`，不得与真实案例库或测试根重叠；未明确授权不启用。

### P5 测试质量闭环：`~/.ai-exp-lib/quality.json`

```json
{
  "enabled": true,
  "mode": "test",
  "test_root": "~/.ai-casebook-test",
  "store_root": "~/.ai-casebook-test/quality-store",
  "casebook_writes": true
}
```

测试修正只接受测试根下的 v2 库。生产配置必须 `mode=production` 且 `casebook_writes=false`，存储根要在用户目录下并列入 `allowed_production_stores`；真实 Legacy 修正保持 `evaluation_only`。

## 12. 云备份（默认不启用）

不得自动 `setup`、备份或推送。用户明确选择纯本地后，可运行：

```bash
python "$SKILL_ROOT/scripts/cloud_casebook.py" choose local
```

用户选择云备份时，只使用用户提供的专用仓库，由用户确认私有性；凭据交给系统 Git 凭据管理器或 SSH Agent，不索取、不保存令牌。上传前运行隐私检查，禁止强推。

## 13. 常见停止条件

- 目标 Skill 目录已存在：停止，先备份并取得替换确认。
- `settings.json` 不是合法 JSON：停止，不覆盖。
- Tag 不是 `v2.1.0`：停止，不安装。
- 必需脚本或参考文件缺失：停止，不挑文件安装。
- P1/P2 Hook 已写入但新会话无注入：报告“已注册、未实证”，不宣称自动生效。
- `sediment.py` 拒绝写入：检查是否为真实库、Legacy 库或测试根外路径；不得绕过守卫。
- 任何隐私扫描命中：停止写入/上传，不自动脱敏后继续。

## 14. 安装完成报告

向用户报告以下具体值，不留占位符：

- 版本与 Tag：`v2.1.0`；
- 实际 Skill 绝对路径；
- `git describe --tags --exact-match` 输出；
- P1/P2 Hook 是否注册及配置备份路径；
- 测试库实际路径；
- 各项检查的真实退出码和解析结果；
- 新会话是否实证 P1 注入与 P2 提醒；
- 未授权、未验证或未完成的项目。

已知限制：Qoder 没有“任务语义已结束”事件，P2 使用 Stop 加回复启发式，可能对少数纯问答提醒一次；Hook 和脚本自测不能替代真实会话验证；生产案例写入仍未开放。
