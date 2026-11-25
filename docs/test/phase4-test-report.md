# Phase 4 测试报告（平台触发、hook 与跨阶段 E2E）

> 阶段：Phase 4
> 日期：2026-11-25
> 契约基线：`docs/design/phase4-platform-contract.md` v1.0（含“hook 后同步先行”与“遵循度防美化”）
> 测试环境：临时项目设置 + 临时案例库 + 临时裸仓库；**真实库 hook 未启用、未写真实设置、未访问真实远端**
> 环境：Python 3.9.12 / Windows / Git Bash
> 范围：H1~H6、T16/T17 跨阶段 E2E、安装副本同步先行、真实遵循度记录、check_core/集成

---

## 一、结论摘要

- H1~H6 全部通过（`check_platform.py --selftest` 27 PASS）；hook 只触发，不写案例/索引/同步状态/配置，真实 settings/AGENTS 哈希不变。
- E2E 通过：T16 新进程 create → 自动同步 → synced → 新进程召回；T17 杀死 worker 后本地完整、状态有效、锁释放、下一次同步成功；`sync_memory --selftest` 53 PASS。
- **Hook 实现后的第一个运行动作是安装副本备份 → 同步 → 零漂移**：预同步源 52 / 安装 50（缺 2、变 8、多 0），post-sync `PASS [installed] 源包与安装副本一致（52 个文件）`、退出 0；之后才运行 H/E2E 与记录遵循度样本。
- Phase 4 报告/日志写入后再次同步，最终安装副本零漂移（53 文件）；硬验收材料见 `docs/test/phase4-install-sync.md`。
- 真实遵循度已有 2 条样本（均运维/开发元任务）：query 0/2、B 2/2；A 原始 1/2（第 2 条无 A 类事件，适用样本 1/1）。不作门禁，不设改善目标/承诺。
- `check_core` 13 项退出 0；`check_all --integration` 退出 0；真实库/测试库 manifest 未变。

---

## 二、按四分类的测试结果

### 2.1 已真实执行并通过

| 测试 | 证据 |
|---|---|
| `check_all.py`（core） | 退出码 0；13 项 core 检查全绿 |
| `check_platform.py --selftest` | **27 PASS**（H1~H6 + 日志 schema） |
| `sync_memory.py --selftest` | **53 PASS**（T1~T17，含跨阶段 E2E） |
| `trigger_hint.py --selftest` | 全绿（触发卡、升级、fail-open） |
| `hook_observe.py --selftest` | 5 PASS（合法事件、非阻断、坏输入） |
| `manage_casebook.py --selftest` | 15 PASS |
| `privacy_filter.py --selftest` | 47 PASS |
| `search_memory.py --selftest` | 14 PASS |
| `cloud_casebook.py --selftest` | 50/50 PASS |
| `check_all --integration --casebook ~/.ai-casebook-test` | 退出 0；测试库索引可重建；安装副本零漂移 |
| H1 prompt hook | 临时项目 settings 登记 trigger_hint；hook 退出 0、输出上下文；无案例/配置写入 |
| H2 observe hook | 临时项目 settings 登记 hook_observe；退出 0；不输出 block/decision；观察日志一行；不写案例库 |
| H3 坏输入 | 两个 hook 均退出 0 并 stderr fail-open；坏输入不写观察日志 |
| H4 双路径/无指令 | hook 输出无 C-编号/create/update/scope/verified 等语义文本；相同脚本任务在有无 hook 下落盘一致（脚本级） |
| H5 真实设置 | 真实 `~/.qoder/settings.json` 与 `~/AGENTS.md` 哈希前后一致 |
| H6 真实 hook | 真实 settings 无 ai-dev-gate/trigger_hint/hook_observe/stop_gate hook；未被修改 |
| T16 跨阶段 E2E | 新进程 create 成功；自动同步 `synced`；新进程 search 召回；案例数 1 |
| T17 会话结束杀 worker | worker 持锁运行后被杀死；状态 JSON 有效；本地案例/索引不变；无重复；下一次同步 `synced` |
| 安装副本同步先行 | 预同步 52/50（缺 2、变 8、多 0）；post-sync 52 文件零漂移、退出 0；备份含 `.git` |
| 最终安装同步 | 报告/日志写入后再同步；最终零漂移（53 文件），退出 0 |
| 真实库/测试库 | manifest 前后不变（真实库 93 文件 / 393,625 字节；测试库 100 文件 / 414,468 字节） |

### 2.2 已真实执行但失败

| 问题 | 现象 | 处理 | 结果 |
|---|---|---|---|
| 契约编辑脚本编码 | 一次 Python heredoc 写入中文时被解释为非法 UTF-8 | 改用 Edit 逐条编辑 | 契约内容正确；非产品失败 |
| 备份脚本日志复制 | 首次备份脚本用 `/tmp/...` 路径，Windows Python 无法解析 | 改为 Python 直接捕获 check_skill 输出并写备份目录 | 备份成功；非产品失败 |
| 安装报告初值 | 报告初稿使用“预计 23/17”，未填实测 | 同步前实测 23/17 后改为实测值 | 报告已更新；非产品失败 |

说明：本轮未发现 Phase 4 产品行为失败；H/E2E 首跑通过。上表是开发/编排问题，不与产品通过项混算。

### 2.3 仅静态检查

- H1/H2 只验证了临时 `.qoder/settings.json` 登记与脚本直接调用；**未验证 Qoder 应用实际派发 hook**，也未改真实设置。
- H4 的“相同 A/B 决策”只做到脚本级落盘一致与 hook 无写库/无语义文本；**模型级语义一致性未测**，不能据此宣称模型必然同判。
- 真实库 hook 未启用；真实 settings 当前无 ai-dev-gate hook，真实设置/AGENTS 哈希未变（H5/H6）。
- 真实遵循度只有 2 条运维/开发元任务样本；没有代表性编码任务样本，不能外推日常遵循度。
- 安装副本同步是 Skill 包镜像，不是案例库/云端同步；`.git` 保留，未提交安装副本工作区。
- 旧 `stop_gate.py`/三节阻断属于 legacy，未进入 Phase 4 触发路径；未改动其实现。
- Claude Code、Generic 等平台未验证；不套用 Qoder 结论。

### 2.4 尚未测试

- 真实库 hook 启用（需产品负责人 H1~H5 证据后单独确认）。
- Qoder 真实会话中 hook 的实际派发与顺序（测试只到临时设置+脚本调用）。
- Claude Code/Generic 的 hook 或自动加载能力。
- 模型级 H4 A/B 语义一致性（需要真实模型会话）。
- 真实远端的 hook/同步组合、真实库迁移、POSIX 分支、多设备并发。
- 长时间运行、真实用户任务的遵循度样本累积（当前 n=2，均为元任务）。
- 断电/内核崩溃级状态持久性（T17 是进程级杀死 worker）。

---

## 三、关键证据

### 3.1 安装副本同步先行（补充①）

- 时序：hook/E2E 代码与 SKILL 变更完成后，**第一个运行动作**是备份与同步；H/E2E 与遵循度样本在此之后。
- 备份：`~/.qoder/backups/ai-dev-gate-hook-sync-20261125-212154/old-installed`（含 `.git`）。
- 预同步：源 52 文件 / 安装 50 文件；缺少 2（`check_platform.py`、`hook_observe.py`）；内容不同 8；多出 0。
- 同步后：

```text
PASS [installed] 源包与安装副本一致（52 个文件）
✓ SKILL 结构检查全绿
退出码 0
```

- Phase 4 报告与日志写入后再次同步，最终：

```text
PASS [installed] 源包与安装副本一致（53 个文件）
退出码 0
```

- 硬验收：任何安装内容变更后必须重跑“备份 → 同步 → 零漂移”；不满足即 Phase 4 失败。

### 3.2 H1~H6

- H1：临时项目 settings 登记 `trigger_hint.py`；hook 输出 `hookSpecificOutput`；无 C-编号/create/update 等语义文本；案例库/同步配置哈希不变。
- H2：临时项目 settings 登记 `hook_observe.py`；Stop 事件退出 0；stdout 无 block/decision；观察日志一行；案例库不变。
- H3：两 hook 坏输入均退出 0 + stderr fail-open；不写观察日志。
- H4：hook 输出无语义决定；相同脚本任务在有无 hook 下落盘案例一致；**模型级判定未测**。
- H5：真实 settings 与真实 AGENTS 哈希前后一致（AGENTS 当前不存在，哈希为 absent）。
- H6：真实 settings 无 ai-dev-gate hook；哈希不变；真实库 hook 继续挂起。

### 3.3 T16/T17 跨阶段 E2E

```text
PASS T16 新进程 create 成功
PASS T16 自动同步达到 synced
PASS T16 新进程能召回新案例
PASS T16 无重复案例
PASS T17 本地写入成功
PASS T17 worker 已持锁运行
PASS T17 状态文件存在
PASS T17 杀死后状态有效
PASS T17 本地案例/索引不变
PASS T17 无重复案例
PASS T17 下一次同步成功（锁已释放）
```

- T16 的“新进程”是新的 CLI 进程/上下文；语义判断由测试执行者按契约完成，不是真实聊天会话遵循度证据。
- T17 杀死的是 worker 进程；验证本地数据、状态 JSON、锁释放与下一次同步；非断电/内核崩溃。

### 3.4 真实遵循度（单列，不作门禁）

原始记录：`docs/test/real-adherence-log.md`。

| 样本 | 类型 | query | A | B | 证据 |
|---|---|---|---|---|---|
| 2026-11-25 安装副本同步 | 运维/开发元任务 | 0 | 1 | 1 | 证据 1：预/后同步漂移、零漂移、B 三问 |
| 2026-11-25 Phase 4 hook/E2E 实施同步 | 运维/开发元任务 | 0 | 0 | 1 | 证据 2：H/E2E、check_core/集成、零漂移、B 三问 |

统计：

- 样本数 n=2；类型均为运维/开发元任务；**无代表性编码任务样本**。
- `query`：0/2（两次都没有查库；真实缺口，如实记录，不设改善目标、不做承诺）。
- `A`：原始 1/2；第 2 条备注“无 A 类事件”，适用样本 1/1。
- `B`：2/2（含“无需沉淀”结论）。

**防美化约束：** 每条样本必须附证据行；`query=0`/`B=0` 不设改善目标、不做承诺；记录缺口不惩罚；不得回改历史行，修正另起一行并说明原因。上述统计不作门禁，不能外推为总体遵循度。

---

## 四、契约补充与落地

| 补充 | 落地 | 证据 |
|---|---|---|
| Hook 后第一个动作同步先行 | 备份 → 同步 → 零漂移，之后才跑 H/E2E 与样本 | 3.1；预 52/50 → post 52 零漂移；最终 53 零漂移 |
| 遵循度防美化 | 日志每条样本附证据；query=0/B=0 不设目标/承诺；缺口不惩罚 | 日志约束、证据 1/2、3.4 |
| Hook 本地状态边界 | 允许临时触发计数/观察日志；不写案例/索引/同步状态/配置 | H1/H2 哈希检查；契约 3.2 |
| Hook 与 SKILL 并存 | hook 只触发、无语义；真实 hook 挂起 | H4/H5/H6 |

---

## 五、Phase 4 变更文件清单

### 新增

- `scripts/hook_observe.py`：非阻断会话结束观察器。
- `scripts/check_platform.py`：H1~H6 与遵循度日志 schema 自测。
- `docs/test/phase4-test-report.md`：本报告。

### 修改

- `scripts/trigger_hint.py`：触发卡改为 Phase 4 只提醒、不替代语义；保留 fail-open。
- `scripts/wire_install.py`：新增 `--with-observe-hook`；临时项目设置接线；AGENTS 块更新到 Phase 3/4。
- `scripts/sync_memory.py`：新增 T16/T17 跨阶段 E2E。
- `scripts/check_all.py`：core 增加 `check_platform.py --selftest`。
- `SKILL.md` / `references/startup-prompt.md`：hook/SKILL 并存、真实 hook 待确认、遵循度日志与防美化。
- `docs/design/phase4-platform-contract.md`：v1.0 基线 + 两条补充。
- `docs/test/real-adherence-log.md`：第 2 条样本与证据 2。
- `docs/test/phase4-install-sync.md`：hook 后同步先行记录。

### 未修改

- 真实 `~/.qoder/settings.json`、真实 AGENTS、真实案例库、测试库、云端配置、远端仓库。
- Phase 1~3 案例格式、索引/检索/同步语义；`stop_gate.py` 未进入 Phase 4 路径。

---

## 六、回滚说明

1. **源码**：Phase 4 新增文件可移除；`trigger_hint`/`wire_install`/`sync_memory`/`check_all`/`SKILL`/`startup-prompt` 可按提交回退。
2. **安装副本**：旧副本备份在 `~/.qoder/backups/ai-dev-gate-hook-sync-20261125-212154/old-installed`；可人工还原。
3. **测试数据**：H/E2E 全部临时目录/临时裸仓库；真实库/测试库 manifest 未变。
4. **真实设置**：未修改；真实 hook 未启用。

---

## 七、停止声明

Phase 4 交付完成：契约 v1.0、hook 触发与观察、H1~H6、T16/T17 E2E、安装副本同步先行与最终零漂移、四分类报告与“真实遵循度”单列。

- 真实库 hook 继续挂起；等待产品负责人 H1~H5 证据后单独确认。
- 未改真实设置/案例库/云端配置/远端。
- 等待验收；验收前不继续增强功能。
