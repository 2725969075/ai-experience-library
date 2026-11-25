# Phase 0 · 审计总结（Phase 0 Summary）

> 阶段：Phase 0 —— 旧系统全面审计
> 状态：**已完成，已停止，等待产品负责人确认后才进入 Phase 1**
> 审计日期：2026-11-25
> 审计对象：ai-dev-gate v1.5.0（HEAD `4f3ce02`）+ 本机 `~/.ai-casebook` 真实案例库
> 审计性质：只读审计；未修改任何核心脚本、案例、手册、配置或云端数据。

---

## 1. 本阶段目标

在不改写旧系统的前提下，回答五个问题：

1. 当前项目到底有哪些文件、脚本和数据？
2. 12/13 个脚本各自做什么、依赖谁、产生什么副作用？
3. 当前案例、草稿、索引、手册的真实数据结构是什么？
4. 真实执行链路是什么；哪些是文档声明、哪些是代码实现？
5. 迁移到 2.0 的主要风险、可保留资产、必须修改的模块和 Phase 1 最小计划是什么？

---

## 2. 已完成工作

### 2.1 交付文档

本次在 `docs/audit-v2/` 生成：

1. `project-inventory.md` —— 完整目录树、文件职责、冗余/错位、卫生问题。
2. `script-dependency-map.md` —— 全部脚本的职责/输入/输出/调用方/依赖/副作用/迁移建议 + 调用图 + 依赖矩阵。
3. `data-model-audit.md` —— 案例/草稿/索引/手册/账目/外部引用的真实格式与统计；2.0 字段映射。
4. `workflow-audit.md` —— 真实执行链路；文档 vs 代码；平台接线现状；闭环状态。
5. `migration-risk.md` —— 20 项迁移风险、31 C + 16 D 迁移方案、回滚方案、待确认问题。
6. `architecture-gap-analysis.md` —— 2.0 决策逐项对照、AC-01~AC-18 对照、模块对照、问题分类、脚本处置、Phase 1 最小计划。
7. `phase-0-summary.md` —— 本文件。

### 2.2 已阅读/检查

- 源包：SKILL、README、CHANGELOG、CONTRIBUTING、references 全部、assets 全部、12 个脚本全部（4,902 行）。
- 真实数据：31 个 C- 案例、16 个 D- 草稿、5 本手册、37 个资产、索引/Rules/草稿 README。
- 运行状态：`~/.ai-dev-gate/cloud.json`、`state.json`、sessions；`~/.qoder/settings.json`；安装副本。
- 实际运行（只读）：`check_all.py`、`check_casebook.py`、`check_skill.py --installed`、`trigger_hint.py --selftest`、`validate_case` 对 47 个真实案例的兼容性测试。

### 2.3 未做

- 未修改任何脚本/案例/手册/配置。
- 未执行迁移/重命名/删除。
- 未执行云端 backup/restore（避免触碰远端）。
- 未安装 hook、未写 `settings.json`、未写 `AGENTS.md`。
- 未提交、未推送。

---

## 3. 架构变化

**无。** Phase 0 只读审计；没有新增/删除/移动核心文件，没有改变数据格式，没有改变运行链路。

唯一新增的是本目录 `docs/audit-v2/` 下的 7 份审计文档。

---

## 4. 数据安全

| 项目 | 状态 |
|---|---|
| 历史 C-/D- 编号 | 未改；31 C + 16 D 全部存在 |
| 案例正文/变体 | 未改 |
| Playbook/资产 | 未改；5 本手册 + 37 资产存在 |
| 索引/Rules/草稿 README | 未改 |
| 云端仓库/分支 | 未访问；配置未改 |
| 安装副本 | 未覆盖；只读漂移检查 |
| hook/settings/AGENTS | 未写 |
| 备份 | 本次未新建备份（因为没有执行迁移）；迁移前必须补 |

发现的既有数据风险摘要：

1. 真实库 `Rules_Structure.md` 写“丢弃不回退 Y”，而脚本 `discard` 执行 `Y-1`；真实库文档落后一天。
2. 36/47 历史案例无法通过现行 `validate_case`（21 条红线 >30 字；15 条 `**事故**（日期）` 标签不被解析）。
3. 索引/手册索引的对账历史链分别为 1,600 / 1,702 字符，持续增长。
4. 草稿 D-005 ~ D-015 共 11 条无命中计数；受管草稿 D-016 ~ D-020 有 1~2 次。
5. 混合换行：真实库 Rules、D-010 为 CRLF；索引、C-001 为 LF。
6. 安装副本包含 `.git`（265 个文件）；源包跟踪文件 27 个。
7. 本机 `settings.json` hooks 为空，工作区无 `AGENTS.md`，自动触发/Stop 闸门未生效。

---

## 5. 测试结果

### 5.1 已真实执行并通过

| 测试 | 结果 |
|---|---|
| `python scripts/check_all.py` | 退出码 0；11 项检查全绿 |
| `python scripts/check_casebook.py`（真实库） | 退出码 0；索引 31/文件 31；X=39 Y=20 Z=4；5 本手册/5 目录 |
| `python scripts/trigger_hint.py --selftest` | 退出码 0；6/6 PASS（该自测不在 `check_all` 中） |
| `python scripts/check_skill.py`（源包） | 通过（由 `check_all` 执行） |
| `python scripts/manage_casebook.py --selftest` | 通过（由 `check_all` 执行） |
| `python scripts/cloud_casebook.py --selftest` | 通过（由 `check_all` 执行；仅临时裸仓库） |
| `python scripts/migrate_casebook_ascii.py --selftest` | 通过（由 `check_all` 执行） |
| `python scripts/stop_gate.py --selftest-pipe` | 通过（由 `check_all` 执行） |
| `python scripts/check_report_sediment.py --selftest` | 通过（由 `check_all` 执行） |
| `python scripts/check_forbidden_patterns.py --selftest` | 通过（由 `check_all` 执行） |
| `python scripts/wire_install.py --project-root <repo> --dry-run` | 退出码 0；未落盘 |
| `python scripts/check_skill.py --installed ~/.qoder/skills/ai-dev-gate` | 退出码 1；仅因安装副本缺两份未跟踪的 2.0 设计文档；其余文件一致 |

### 5.2 已真实执行但失败/不通过

| 测试 | 结果 |
|---|---|
| `manage_casebook.validate_case` 对 47 个真实案例 | 36 个拒绝：21 个红线 >30 字；15 个 `**事故**（日期）` 不被解析；11 个通过 |
| `check_skill --installed` | 因安装副本缺 2 份 2.0 设计文档而退出 1（不是运行故障，但说明发布/同步口径需明确） |

### 5.3 仅静态检查

- 12 个脚本的职责、调用关系、副作用：静态阅读源码。
- 云端 backup/restore 真实远端：未执行；只读配置/状态。
- 平台 hook 的真实 payload/阻断语义：未在本机接线；只读代码与官方能力边界。
- 新会话跨会话召回：未执行（Phase 1 才做）。
- 1000 条上下文经济性：未构造；当前 31 条。

### 5.4 尚未测试

- 迁移后的真实召回/跨项目复用。
- 迁移后的云端恢复。
- 2.0 索引 v2 与旧校验器兼容。
- 多 Agent 并发写。
- Qoder Stop/UserPromptSubmit hook 在本机的真实登记与触发。

---

## 6. 遗留问题

### 6.1 阻碍 2.0 的问题

1. 3 次命中才转正；草稿不可检索。
2. 无 scope/project/status/confidence/source。
3. 无检索模块（`search_memory.py`）与阈值。
4. 无事件捕获/工具失败事实。
5. 强制三节 + 3 次门槛与 2.0 原则冲突。
6. 同步为同步等待的全量快照；无后台/增量/重试调度/冲突副本。
7. 36/47 历史案例不被现行写入校验器接受。
8. 无 C- 案例更新命令；无 superseded/archived 状态。
9. 索引历史链膨胀。

### 6.2 待产品负责人确认

1. “13 个脚本”的统计口径（当前实际 12 个）。
2. 3 次命中是否保留为统计，还是完全移除。
3. 三节汇报/Stop 闸门是保留可选，还是退出默认接线。
4. §H C-024 ~ C-027 的项目名与 scope。
5. D-005 ~ D-015 的逐条处置（provisional/verified/archived）。
6. 2.0 数据根目录是否继续用 `~/.ai-casebook`。
7. 云端目标是否保持现有专用私有仓库/分支。
8. 两份 2.0 设计文档是否纳入 `docs/` 与发布流程。
9. 安装副本 `.git` 是否清理（需授权）。
10. Phase 1 是否严格只做最小记忆闭环。

### 6.3 可以暂时保留

- S1-S10、`check_forbidden_patterns.py`、`check_report_sediment.py` 作为可选质量工具。
- `migrate_casebook_ascii.py` 作为历史工具。
- `incident_ledger_template.md` 作为可选人工模板。
- `external_case_ids.txt` 作为空库协议引用放行。
- `scripts/__pycache__` 发布前排除即可。

---

## 7. 下一阶段计划（等待确认）

**不要现在开始 Phase 1。** 以下只是建议计划，需产品负责人确认后执行。

### Phase 1 最小闭环（建议）

1. 冻结/备份 `~/.ai-casebook` 与源包；记录 31/16/5/37、X/Y/Z、云端 commit。
2. 建立兼容数据层：新增 scope/project/status/confidence/source/created_at/updated_at/hit_count/tags/related/playbook；旧格式可读；正文不改。
3. 索引 v2：保留旧五列 + 增加 scope/status；草稿以 provisional 立即进索引；历史链移到 `archive/ledger-history.md`。
4. `manage` 改造：去掉 3 次门槛；支持 C-/D- 追加证据；状态迁移；并发锁；保留事务/编号/回滚。
5. 新增 `search_memory.py`：索引规模识别、关键词/标签/信号筛选、候选 ≤5、排除非活跃状态；阈值可配置。
6. 校验器 v2：兼容旧案例；校验新字段/索引；索引可重建。
7. 真实文件系统闭环测试（写入→索引→新会话召回→使用→追加证据→更新原案例）。
8. 测试报告；不通过不进入 Phase 2。

### Phase 1 明确不做

- 不装 hook。
- 不改云同步（保留现有 backup/restore 为可选）。
- 不做平台适配器。
- 不做大规模历史迁移（先副本验证）。
- 不改原案例库；在副本/测试库验证后再谈正式迁移。

### 进入 Phase 2 的条件

- 闭环测试真实通过（跨会话召回、使用经验、更新原案例，不重复创建）。
- 索引正确性、上下文经济性（详情 ≤5）通过。
- 历史数据兼容性验证通过（旧编号可查、旧正文未变）。

---

## 8. 审计结论（给产品负责人的摘要）

### 8.1 现有系统真实架构

- 定位：AI 协作质量闸门 + 事故记忆；不是 2.0 的 AI Experience Library。
- 结构：Skill 规则（SKILL/protocol）+ 12 个脚本 + 包外 `~/.ai-casebook` 三层数据（索引/案例/手册）+ 可选 Git 云备份。
- 数据：31 C、16 D、5 手册、37 资产；账目全绿；云端已同步。
- 工作流：模型手工查库 → 修复 → 三节汇报 → 建/命中草稿 → 3 次转正 → 账目校验 → 云备份；本机 hook 未接线。

### 8.2 13 个脚本的职责与依赖

- 实际 12 个；全部已建表。核心依赖：`check_skill` 被 `manage`/`cloud`/`migrate` 导入，是事实上的共享库；`check_casebook` 在导入时执行；`manage` 写后调用 `check_casebook` + `cloud backup`。
- 第 13 个脚本无当前证据；待确认。

### 8.3 当前工作流实际执行过程

- 开工查库：模型手工读 `00_index.md` + `cases/_drafts/` + 手册索引；无检索脚本。
- 事件捕获：仅 `trigger_hint` 的用户 prompt 关键词 + `stop_gate` 的最后消息；无工具事件。
- 沉淀：模型写正文；`manage` 管结构；草稿不可检索；C 案例只能人工更新。
- 校验：`check_casebook` 真实库全绿；`check_all` 全绿但不查真实库/安装副本。
- 同步：受管写命令内同步 Git 快照；失败本地保留；冲突停止不强推。

### 8.4 主要问题和技术债

- 3 次门槛/草稿不可检索；无 scope/status/confidence/source；无检索/事件捕获；同步阻塞/全量/无重试/无冲突副本；36/47 校验不兼容；真实库 Rules 与脚本 Y 语义冲突；索引历史链膨胀；hook 未接线；无并发锁；无索引重建。

### 8.5 哪些代码可以直接保留

- `init_casebook.py`（修改种子/备份后）
- `check_forbidden_patterns.py`（可选质量工具）
- `migrate_casebook_ascii.py`（历史工具）
- `manage_casebook.py` 的事务/编号/索引更新/回滚核心
- `cloud_casebook.py` 的本地优先/隐私扫描/配置外置/冲突停止/显式恢复核心
- `check_casebook.py` 的账目完整性校验
- `check_skill.py` 的包校验（拆出共享库后）
- 5 本手册与 37 个资产、31 C/16 D 正文与编号。

### 8.6 哪些代码必须修改

- `manage_casebook.py`：生命周期、字段、C- 更新、状态、锁。
- `check_casebook.py`：索引 v2、字段、legacy 兼容、函数化入口。
- `cloud_casebook.py`：同步模型、非阻塞、增量、重试、冲突副本。
- `check_skill.py`：拆共享扫描库；补 2.0 校验。
- `stop_gate.py` / `check_report_sediment.py`：三节强制退出默认主线（待确认）。
- `check_all.py`：真实库/安装副本/trigger_hint/hook 检查。
- `wire_install.py` / `trigger_hint.py`：平台适配器化。
- `init_casebook.py`：2.0 种子、`--force` 备份。

### 8.7 哪些模块建议合并或拆分

- **不建议合并** init/manage/check/cloud；职责不同。
- **建议拆分** `check_skill`（校验器/扫描库）、`cloud_casebook`（Sync/Git/Privacy）、`check_casebook`（内部函数分组）。
- 最终脚本数量由职责边界决定，不以数量为目标。

### 8.8 历史数据迁移方案

- 先备份；保留 C-/D- 编号与正文；兼容旧格式；新增元数据；索引 v2；草稿 provisional 可检索；历史链移出索引；Rules 合并更新；全量校验；新会话召回；云端副本恢复；验收后才整理旧目录。
- 不能自动判定：scope/project、status/confidence、source、语义查重、成功方法案例化、缺失日期。详见 `migration-risk.md`。

### 8.9 Phase 1 最小实现计划

- 只做：写入 → 索引 → 新会话召回 → 使用 → 更新。
- 不做：hook、云同步改造、平台适配器、大规模迁移。
- 验收：真实文件系统闭环测试通过，才进入 Phase 2。

### 8.10 主要风险和回滚方案

- 最大风险：格式/语义不兼容（36/47 校验失败、Y 语义冲突、草稿不可检索、3 次门槛）。
- 回滚：案例库整目录备份 + 云端旧 commit + 源包 tag/HEAD；迁移失败先停止、不覆盖原库；恢复后重跑 `check_casebook`；不强推云端。

---

## 9. 停止声明

**Phase 0 到此结束。**

- 未进入 Phase 1。
- 未修改任何核心脚本、案例、手册、配置或云端数据。
- 未执行迁移、未删除文件、未移动历史数据。
- 未创建 2.0 新架构目录，未重写 `SKILL.md`。

等待产品负责人确认审计结果、风险与推荐方案后，再决定是否进入 Phase 1。
