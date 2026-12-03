# ai-experience-library

让 AI 把踩过的坑变成可复用的经验库：记录故障现象、触发条件、根本原因、有效与无效解法，下次遇到相似问题先查库直接复用，不再重复试错——省 token、省时间。AI 自己犯错、自己沉淀、自己成长。同时覆盖编码与非编码故障排查，例如 Word/DOCX 打不开、文件损坏、脚本或流程反复失败。

**当前版本：v2.1.2（2026-12-03）**。版本记录见 [CHANGELOG.md](CHANGELOG.md)；完整安装步骤见 [AI_INSTALL_GUIDE.md](AI_INSTALL_GUIDE.md)。

## 它做什么

这个 Skill 只保留三条主线：

1. **真实验证**：没真跑、没解析结果、没证明关键闸门会红，就不许说“通过”。
2. **事故记忆**：开工先查案例库和操作手册，命中后先读详情再定方案。
3. **错误沉淀**：值得复用的错误、根因或有效方法必须经受控脚本写入；不值得记就明确写“本次无需沉淀”。

不覆盖架构设计、性能优化、成本控制、安全分发、批量内容生成或通用开发方法论。

## 已交付能力

| 阶段 | 当前能力 | 主要组件 |
|---|---|---|
| P0 | 真实 Legacy 案例库保持只读；迁移、staging 与审批边界受控 | `casebook_manifest.py`、`create_staging.py`、`casebook_approval.py`、`check_approvals.py`、`switch_casebook.py` |
| P1 | `UserPromptSubmit` 自动检索历史经验，注入少量候选、信号与详情路径 | `recall_hook.py`、`search_memory.py` |
| P2 | `Stop` 在任务边界提醒收尾反思；确定性管线负责查重、写入和写后复验 | `sediment_hook.py`、`sediment.py`、`manage_casebook.py` |
| P3 | 记录“检索、读取、适用、采用、结果”的使用反馈 | `usage_feedback.py` |
| P4 | 测试/生产反馈日志分区与路径隔离，防止个人日志混入案例库 | `usage_feedback.py`、`privacy_filter.py` |
| P5 | 基于真实反馈做经验质量评估、受控修正与回滚 | `experience_quality.py` |

P1/P2 已具备完整记忆闭环，但边界必须保留：

- P1 对真实案例库只读。
- P2 的 Stop hook **只提醒，不自动写案例**；是否值得记仍由模型判断。
- `sediment.py create/append` 只接受测试根下的 v2 测试库；真实库和 Legacy 库拒绝写入。
- 生产反馈与质量评估需要独立配置和显式授权；生产 Legacy 修正保持 `evaluation_only`。

## 安装：固定发布 Tag

默认从发布平台的 **`v2.1.2` Tag** 获取完整仓库，不从 `master`/`main` 安装，也不只复制 `SKILL.md`。

支持双平台安装源（内容同 Tag、同版本，任选其一）：

- Gitee：<https://gitee.com/lucze/ai-experience-library.git>
- GitHub：<https://github.com/2725969075/ai-experience-library.git>

可以把下面这段发给 AI 编程助手：

```text
请安装 ai-experience-library v2.1.2：只从 https://github.com/2725969075/ai-experience-library.git（或 Gitee 镜像 https://gitee.com/lucze/ai-experience-library.git）的 v2.1.2 Tag 获取完整仓库，安装到 ~/.qoder/skills/ai-experience-library。先读 AI_INSTALL_GUIDE.md；已有 Skill、settings.json 或配置不得覆盖，变更前先备份并征求我确认。完整接线 P1 recall_hook.py 和 P2 sediment_hook.py；案例写入只使用 ~/.ai-casebook-test/default，真实 ~/.ai-casebook 保持只读。完成后报告实际路径、Tag、Hook 注册和验证结果。
```

手动安装（Git Bash）：

```bash
RELEASE_TAG=v2.1.2
# 双平台任选其一：GitHub（主）或 Gitee（镜像）
REPO_URL=https://github.com/2725969075/ai-experience-library.git
# REPO_URL=https://gitee.com/lucze/ai-experience-library.git
SKILL_ROOT="$HOME/.qoder/skills/ai-experience-library"

if [ -e "$SKILL_ROOT" ]; then
  printf '目标已存在，停止安装：%s\n' "$SKILL_ROOT"
  exit 1
fi

mkdir -p "$(dirname "$SKILL_ROOT")"
git clone --branch "$RELEASE_TAG" --depth 1 \
  https://gitee.com/lucze/ai-experience-library.git "$SKILL_ROOT"
git -C "$SKILL_ROOT" describe --tags --exact-match
```

最后一条命令必须输出 `v2.1.2`。Windows 用户级目录也可写作 `%USERPROFILE%\.qoder\skills\ai-experience-library`。

已有旧版时，不要在加载目录里留下同名副本，也不要直接覆盖。先移出加载目录备份，再按固定 Tag 全新安装；删除或替换旧版前必须得到使用者明确确认。

## 完整安装清单

只复制文件不算完成安装。AI 安装方必须按 [AI_INSTALL_GUIDE.md](AI_INSTALL_GUIDE.md) 完成以下项目：

1. 从 `v2.1.2` 获取完整仓库并确认 Tag。
2. 保留 `SKILL.md`、`references/`、`assets/`、`scripts/` 和根文档。
3. 初始化独立测试库 `~/.ai-casebook-test/default`，不初始化或改写真实 `~/.ai-casebook`。
4. 在备份并合并后，向用户级 `~/.qoder/settings.json` 注册：
   - `UserPromptSubmit` → `scripts/recall_hook.py`；
   - `Stop` → `scripts/sediment_hook.py`。
5. 新建或经确认合并 `~/.ai-exp-lib/recall.json` 与 `sediment.json`，指向测试库。
6. 重启会话或重载 Skill/Hook，并在新会话确认真实注入与提醒。

`wire_install.py` 默认只写项目 `AGENTS.md` 命令块。它的 `--with-hooks`、`--with-prompt-hook`、`--with-observe-hook` 属于旧接线路径，**不会注册 2.0 的 P1/P2 Hook**；没有单独授权不得启用。

## 授权边界

AI 安装或使用本 Skill 时，不得擅自：

- 覆盖用户已有 Skill、`settings.json`、`AGENTS.md` 或任何配置文件；
- 修改真实案例库，包括 `~/.ai-casebook` 和 `AI_EXP_LIB_REAL_CASEBOOK` 指定的库；
- 删除用户数据、使用 `--force` 重建案例库、清理或重置用户工作区；
- 把真实案例、个人日志、设备信息、测试数据、密钥或令牌上传到任何远端；
- 代替用户选择云端备份，或把测试库当作生产库。

需要变更时，先读取现状、备份、展示差异并取得明确同意。发现隐私泄露、数据破坏风险、远程冲突或安装核心组件缺失时，停止并报告，不绕过保护继续执行。

## 使用流程

### 1. 加载

重启会话，或运行 `/skills reload`；用 `/skills list` 确认只加载一个 `ai-experience-library`。显式 `/ai-experience-library` 和命中条件后的主动加载等价。

### 2. 开工查库

优先调用：

```bash
python scripts/search_memory.py --casebook <库路径> --query "<任务关键词>" --limit 5
```

同时读操作手册索引。陌生机器或环境可疑时，先查本机环境文档 `~/.ai-casebook/env.md`（模板见 `assets/env_doc_template.md`），核对编译器位置、版本与已装 Skill 是否漂移；文档缺失就先写一份最小版再干活。命中候选后先读详情，再判断是否适用；方案写明案例编号或“已查，无匹配”。P1 Hook 只提供候选，不替模型判断适用性。

### 3. 定义并执行验证

修改前明确目标操作、独立期望、结果解析方式、坏输入和最终产物检查。修改后真跑目标操作，解析输出，并验证最终交付物本身。

禁止用 `|| true`、`catch { return true }`、`except: pass` 等方式制造静默成功。入口、路由或全局注册有改动时，还必须真启动应用检查首屏和未捕获错误。

### 4. 收尾与沉淀

实质任务结束时执行 B 收尾三问：是否有新知识、旧知识要修正、形成稳定操作方法。

- 值得记：先 `sediment.py probe` 查重并读候选；同根因用 `append`，新根因用 `create`。
- 不值得记：写“本次无需沉淀”，不建空记录。
- 写入失败：一行披露原因和草稿路径，不把口头总结当作已沉淀。
- 只有脚本返回 `ok=true` 才算写入成功。

完成回复至少写明真实验证证据、退出码/解析结果、无法验证的缺口，以及“已写入 / 本次无需沉淀 / 未沉淀及原因”。“新坑 / 旧线 / 资产”三节仅在用户或项目明确要求时使用，不再是默认强制格式。

## 案例库与隐私

真实案例库不随 Skill 分发，默认路径为 `~/.ai-casebook`。v2.0 中真实库继续只读；自动写入默认只允许测试根 `~/.ai-casebook-test` 下的独立 v2 库，例如 `~/.ai-casebook-test/default`。

运行时配置和状态位于 `~/.ai-exp-lib/`，不属于 Skill 仓库：

- `recall.json`：P1 检索配置；
- `sediment.json`：P2 收尾提醒配置；
- `usage.json`：P3/P4 使用反馈配置；
- `quality.json`：P5 质量评估配置；
- `cloud.json`：可选云端备份配置。

案例、手册和资产不得包含真实姓名、账号、订单号、表名、内部地址、密钥或机器绝对路径。脚本隐私扫描只拒绝已知敏感形态，不替代 AI 的语义脱敏判断。

## 云同步与备份（可选）

默认纯本地，不自动上传。使用者明确选择后，不启用可运行 `cloud_casebook.py choose local`；启用云备份时只连接用户提供的专用仓库，并由用户确认私有性。

```bash
python scripts/cloud_casebook.py status
python scripts/cloud_casebook.py backup
python scripts/sync_memory.py status --casebook <库路径> --format json
```

同步只做单向推送，不 pull、不 merge、不 rebase、不 force。远端是镜像而不是备份；本地删除会反映到远端。凭据只能来自系统 Git 凭据管理器或 SSH Agent，不得写入仓库、配置、日志或聊天。

## 目录结构

```text
ai-experience-library/
├── SKILL.md
├── README.md
├── AI_INSTALL_GUIDE.md
├── CONTRIBUTING.md
├── CHANGELOG.md
├── LICENSE
├── references/
│   ├── protocol-v3.4.md
│   ├── startup-prompt.md
│   └── examples.md
├── scripts/
│   ├── init_casebook.py
│   ├── manage_casebook.py
│   ├── casebook_model.py
│   ├── casebook_manifest.py
│   ├── search_memory.py
│   ├── privacy_filter.py
│   ├── recall_hook.py
│   ├── sediment_hook.py
│   ├── sediment.py
│   ├── usage_feedback.py
│   ├── experience_quality.py
│   ├── check_casebook.py
│   ├── check_skill.py
│   ├── check_all.py
│   ├── wire_install.py
│   └── ...
├── assets/
│   ├── casebook_seed/
│   ├── reflection_draft_template.md
│   ├── incident_ledger_template.md
│   ├── env_doc_template.md
│   └── external_case_ids.txt
└── .gitignore
```

`scripts/` 还包含受控迁移、staging、审批、云同步、旧 Hook 兼容和测试脚本。安装时必须保留完整目录，不能按上面的简表挑文件。

## 验证与边界

安装后的最小检查：

```bash
python scripts/check_skill.py
python scripts/recall_hook.py --selftest
python scripts/sediment_hook.py --selftest
python scripts/sediment.py --selftest
```

脚本自测只证明对应组件可运行，不证明 Hook 已在平台注册，也不证明目标项目已经修好。实际自动检索/收尾提醒必须在新会话中观察注入块或事件记录；目标项目仍须运行自己的测试、构建、操作和最终产物检查。

维护与发布检查见 [CONTRIBUTING.md](CONTRIBUTING.md)。协议文件名保留 `protocol-v3.4.md`，避免破坏现有引用；其 legacy 章节只用于读取历史数据，不指导 v2.0 新写入。

本项目使用 [MIT](LICENSE) 许可。
