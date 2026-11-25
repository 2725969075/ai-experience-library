# Phase 0 · 架构差距分析（Architecture Gap Analysis）

> 对照基线：`ai-dev-gate2.0架构.md` 第十八章“最终架构决策记录”、第十五章验收标准（AC-01 ~ AC-18）、第七章模块职责。
> 当前实现：v1.5.0 的 12 个脚本 + `~/.ai-casebook` 真实数据。
> 结论：三层数据已经存在，但记忆闭环、可信度模型、作用域、检索、事件捕获、非阻塞同步与零维护均未达到 2.0 基线。

---

## 一、2.0 架构决策逐项对照

| 2.0 决策 | 当前状态 | 差距 | 严重度 | 建议阶段 |
|---|---|---|---|---|
| 记忆模式 AB（事件驱动 + 任务结束轻量反思） | A 未实现；B 退化为“三节汇报 + 事故触发清单” | 无事件捕获/自动提取；无轻量反思脚本 | 阻碍 | Phase 1-2 |
| 记忆范围 Global + Project | 无 scope/project 字段 | 无法隔离；§H 4 条项目特例无项目名 | 阻碍 | Phase 1 |
| 日常维护 Zero | 人工三节、账目、转正、草稿数、手册对账 | 多处人工账本 | 冲突 | Phase 1-2 |
| 检索 Hybrid | 模型读全文索引 + grep；无检索脚本/阈值 | 无 `search_memory.py`；无 200 条阈值；无候选上限 | 阻碍 | Phase 1 |
| 记忆内容 All Filtered | 以失败/事故为主；成功方法主要在 Playbook | 成功方法未系统化为案例；过滤规则靠人工 | 部分 | Phase 2 |
| 云端同步 Immediate | 受管写命令内同步 `backup`；最长 300 秒 | 非后台、非增量、无重试调度、无冲突副本 | 部分 | Phase 3 |
| 知识架构 Index/Cases/Playbooks | 三层存在 | 索引无 status/scope；草稿不可检索；历史链膨胀 | 部分 | Phase 1 |
| 新案例立即可检索 | 草稿被刻意排除在索引外；第 3 次才转正 | 与 2.0 直接冲突 | 冲突 | Phase 1 |
| 可信度 provisional/verified/superseded/archived | 只有草稿/正式 | 无 confidence；无状态迁移 | 阻碍 | Phase 1 |
| 命中次数仅统计 | 第 3 次自动转正是核心门槛 | 机制冲突 | 冲突 | Phase 1 |
| 语义判断由 AI | 写正文/查重由模型；脚本做结构校验 | `ensure_no_duplicate_shape` 只做标题规范化精确匹配；无 AI 语义复核接口 | 部分 | Phase 1-2 |
| 确定性操作用脚本 | 事务/编号/索引/校验/回滚较完整 | 无并发锁、无索引重建、无事件日志 | 部分 | Phase 1-3 |
| 本地数据优先 | 本地写成功即保留；云失败返回 2 | 满足；需继续保护 | 满足 | 保持 |
| 云端故障不阻塞任务 | 本地保留，但命令等待最多 300 秒 | 命令级阻塞；任务级可继续 | 部分 | Phase 3 |
| 平台 Adapter | 只有 `wire_install` + 两个 hook 脚本 | 无 `adapters/`；无能力分级；无 Qoder/Claude Code 适配器 | 缺失 | Phase 4 |

---

## 二、2.0 验收标准（AC-01 ~ AC-18）对照

| 编号 | 验收项 | 当前状态 | 证据/差距 |
|---|---|---|---|
| AC-01 | 任务开始检索 | 部分 | 模型手工读索引/草稿/手册；无自动检索脚本；无 hook 注入（本机） |
| AC-02 | 普通聊天隔离 | 部分 | 依赖模型判断；`trigger_hint` 只看关键词；无机械隔离 |
| AC-03 | 索引与正文分离 | 满足 | 索引 31 行；详情按需打开；但无“最多 5 条”限制 |
| AC-04 | Hybrid 检索 | 缺失 | 无阈值、无检索脚本、无自动切换 |
| AC-05 | 错误记忆 | 部分 | 三节/触发清单 + `manage create/hit`；无事件捕获 |
| AC-06 | 成功经验记忆 | 缺失 | 成功方法主要在 Playbook；无成功案例类型/提取流程 |
| AC-07 | 无价值过滤 | 部分 | 文档规则 + 人工判断；`create` 只做结构校验 |
| AC-08 | 自动查重 | 部分 | `ensure_no_duplicate_shape` 精确标题匹配；`--dedup-checked` 是自证；无语义查重 |
| AC-09 | 立即可检索 | 冲突 | 草稿不进索引，必须 3 次命中或人工转正 |
| AC-10 | 可信度管理 | 缺失 | 只有草稿/正式；无 provisional/verified/superseded/archived |
| AC-11 | 双作用域 | 缺失 | 无 scope/project 字段；§H 项目特例无法自动判定 |
| AC-12 | Playbook 分层 | 满足 | 5 本手册 + 37 资产，独立于 Cases |
| AC-13 | 即时同步 | 部分 | 受管写命令内同步备份；非后台 |
| AC-14 | 同步失败保护 | 满足 | 本地保留；退出 2 + `LOCAL WRITE PASS; CLOUD BACKUP PENDING` |
| AC-15 | 冲突保护 | 部分 | 检测到冲突停止，不强推；不生成冲突副本 |
| AC-16 | 历史兼容 | 部分 | C-/D- 编号与转正链保留；但 36/47 无法通过现行写入校验器；真实库规则过期 |
| AC-17 | 平台适配 | 部分 | 文档声明能力边界；无适配器；本机 hook 未接线 |
| AC-18 | 零日常维护 | 冲突 | 三节、账目、转正、草稿数、手册对账都需要人工 |

---

## 三、2.0 模块对照

| 2.0 模块 | 当前对应 | 状态 | 差距 |
|---|---|---|---|
| Bootstrap | `init_casebook.py` + `wire_install.py` | 部分 | 没有 2.0 配置/目录初始化；`--force` 无备份；接线与初始化分离 |
| Trigger | `trigger_hint.py` + `stop_gate.py` + `AGENTS.md` 命令块 | 部分 | 只有用户 prompt/最终消息；无工具事件/退出码；本机未接线；hook 不能加载 Skill |
| Retrieval | 无 | 缺失 | 需要 `search_memory.py`：索引规模识别、关键词/标签/信号筛选、候选上限、排除非活跃状态 |
| Memory Engine | 模型 + `SKILL.md`/协议 | 部分 | 语义判断归模型；但没有事件评估/自动提取/成功方法/语义查重接口 |
| Case Manager | `manage_casebook.py` | 部分 | 事务/编号/索引好；但 3 次门槛、无 C- 更新、无 scope/status/confidence、无锁 |
| Playbook Manager | 无专用脚本；`check_casebook` 校验手册索引 | 部分 | 手册写入靠人工；无创建/更新命令；手册对账数字不校验 |
| Sync Manager | `cloud_casebook.py` | 部分 | 本地优先/隐私/冲突停止/恢复好；非后台、非增量、无重试调度、无冲突副本 |
| Integrity Manager | `check_casebook.py` + `check_skill.py` + `check_all.py` | 部分 | 校验强；无索引重建；`check_all` 不查真实库/安装副本；校验器与扫描库耦合 |
| Platform Adapter | 无 `adapters/` | 缺失 | 需要 Qoder/Claude Code/Generic 能力声明与安装器 |

---

## 四、问题清单（按主控提示词分类）

### 4.1 阻碍 2.0 的问题

1. 草稿必须 3 次命中或人工转正才进索引（`manage_casebook.py:477-512`、`515-519`）；与“立即可检索”直接冲突。
2. 没有 scope/project/status/confidence/source 字段（全部 47 条案例均无），无法实现双作用域与可信度。
3. 没有检索模块/阈值/候选上限；开工查库完全靠模型读全文。
4. 没有事件捕获（工具失败、退出码、用户纠正、自我纠错的机器事实）；只有 Stop/UserPromptSubmit 文本钩子。
5. 强制三节汇报与 3 次门槛是旧治理模型；2.0 要求移除，但当前脚本仍以它们为核心。
6. 同步是同步等待的全量快照；无后台、增量、重试调度、冲突副本。
7. 现行 `validate_case` 拒绝 36/47 历史案例；2.0 自动更新/迁移不能直接复用。
8. 没有 C- 案例 hit/update 命令；没有 superseded/archived 状态迁移。
9. 索引与账目历史耦合；历史链无限增长，索引不再“轻量”。

### 4.2 增加上下文成本的问题

1. `00_index.md` 6,104 字符，其中 1,600 字符是对账历史；手册索引 3,165 字符，其中 1,702 字符是历史。
2. 开工要读索引 + 草稿区（16 个文件）+ 手册索引；没有候选筛选，易读多。
3. 三节汇报/三问/账目检查占用输出与工具调用。
4. 案例正文平均较长（47 个案例约 94.6 KB），详情读取没有“最多 5 条”的硬限制。
5. `Rules_Structure.md`、`SKILL.md`、`protocol-v3.4.md`、`startup-prompt.md`、`wire_install` 命令块存在大量重复表述。

### 4.3 增加人工维护的问题

1. 健康行 X/Y/Z、对账历史、转正链、草稿 README 名单、手册对账链都需要维护。
2. C- 案例变体只能人工追加；C 案例没有 hit_count。
3. 不足 3 次的人工 `promote`/`discard`；旧草稿无计数需人工裁决。
4. 直接改手册/资产后必须手动 `cloud_casebook backup`。
5. 安装/接线/AGENTS.md/hook 需要人工执行与授权。
6. 真实库 `Rules_Structure.md` 与脚本语义不一致，需要人工判断以哪个为准。

### 4.4 数据安全风险

1. **Y 语义冲突**：脚本 discard 时 Y-1；真实库文档说“丢弃不回退 Y”；人工维护会与脚本打架。
2. **混合换行/编码**：真实库 Rules、D-010 为 CRLF；索引/部分案例为 LF；重写可能造成大 diff。
3. **`init_casebook --force` 无自动备份**：可能一次删除整个案例库。
4. **安装副本含 `.git`**：整目录复制会分发仓库历史；发布口径不清。
5. **无并发写锁**：多 Agent 同时写案例可能互相覆盖；`Transaction` 只保证进程内回滚。
6. **隐私扫描有边界**：加密/压缩/超大文件不保证识别；机器路径/令牌可能随云备份外泄。
7. **云端冲突不生成副本**：虽然不强推，但冲突时没有双方副本，恢复依赖人工。
8. **旧案例可能含机器绝对路径/敏感信息**：迁移/公开前必须重新扫描（真实库历史上做过模板化，但不能假设全部干净）。

### 4.5 平台兼容问题

1. Skill 自动加载无平台保证；hook 不能代替模型调用 Skill（Qoder 官方能力边界）。
2. 本机 `settings.json` 无 hooks，工作区无 `AGENTS.md`；Stop/UserPromptSubmit 均未生效。
3. `stop_gate` 依赖 `last_assistant_message` 字段；`trigger_hint` 依赖 `prompt`/`cwd`；未在本机真实平台事件中验证。
4. `wire_install` 将解释器绝对路径写入 hook 命令；Python 升级/移动会使 hook 失效。
5. 无 `adapters/`；Claude Code 或其他平台的触发方式未实现。
6. 不同平台的 Stop 阻断语义（exit 2 vs decision/reason）未抽象。

### 4.6 可以暂时保留的问题

1. S1-S10 质量红线、`check_forbidden_patterns.py`、`check_report_sediment.py` 可以作为可选质量工具；不作为记忆主线。
2. `migrate_casebook_ascii.py` 作为一次性历史工具保留。
3. `incident_ledger_template.md` 作为可选人工模板保留。
4. `assets/external_case_ids.txt` 作为空库/协议引用放行机制保留。
5. 旧 CHANGELOG 的“未发布”历史段不影响运行，可后置整理。
6. `scripts/__pycache__` 是本地缓存，发布前排除即可。

---

## 五、12 个脚本的架构处置建议

| 脚本 | 处置 | 具体理由 |
|---|---|---|
| `check_all.py` | 修改 | 保留总入口；拆离线/集成检查；补真实库、安装副本、trigger_hint、hook 登记检查 |
| `check_casebook.py` | 修改（核心保留） | 账目完整性是资产；扩展 2.0 字段；加 legacy 兼容；函数化入口；索引重建 |
| `manage_casebook.py` | 修改（核心保留） | 事务/编号/索引/回滚可复用；改生命周期、C 更新、scope/status/confidence、锁 |
| `cloud_casebook.py` | 修改 + 拆分 | 本地优先/隐私/配置/恢复保留；拆 Sync/Git/Privacy；补非阻塞/增量/重试/冲突副本 |
| `init_casebook.py` | 修改 | 2.0 种子与目录；`--force` 前备份；默认目标保持 `~/.ai-casebook`（待确认） |
| `migrate_casebook_ascii.py` | 保留（历史工具） | 当前库已 ASCII；2.0 迁移另建工具；不删除 |
| `check_report_sediment.py` | 废弃主线 / 保留可选 | 2.0 取消强制三节；是否保留待确认 |
| `check_forbidden_patterns.py` | 保留 | 独立质量工具；不接入记忆主流程 |
| `check_skill.py` | 修改 + 拆分 | 包校验保留；共享扫描库拆出；补 2.0 必需文件/适配器校验 |
| `wire_install.py` | 修改 | 改造为平台适配器安装器；保留幂等命令块/备份/SHA-256 |
| `stop_gate.py` | 修改 / 待确认 | 2.0 不要强制三节；可改为轻量反思提醒或云端选择提醒；待确认 |
| `trigger_hint.py` | 保留 / 修改 | 平台提示组件；补 `check_all` 自测；未来改用工具事件 |

**合并/拆分结论**：

- **不建议合并**四个案例库相关脚本（init/manage/check/cloud）：职责边界清晰，合并会放大耦合。
- **建议拆分**：
  - `check_skill.py` → `package_validator.py` + `text_scan.py`（共享扫描库）；
  - `cloud_casebook.py` → `sync_manager.py` + `git_adapter.py` + `privacy_scan.py`（或保留单文件但内部模块化）；
  - `check_casebook.py` → `validate_index` / `validate_cases` / `validate_playbooks` 函数分组（不必拆文件）。
- **不建议**为了减少脚本数量而合并；2.0 架构也明确“最终脚本数量由职责边界决定”。

---

## 六、Phase 1 最小实现计划（建议，不执行）

目标：先证明“写入经验 → 更新索引 → 新会话召回 → 使用经验 → 再次更新经验”可靠工作，不先做 hook/复杂同步。

### 6.1 数据模型

1. 在案例元数据中增加：`scope`、`project`、`status`、`confidence`、`source`、`created_at`、`updated_at`、`hit_count`、`tags`、`related`、`playbook`。
2. 保持 C-/D- 编号与正文；兼容 `>` 块引用与旧式 `**事故**（日期）`。
3. 状态：provisional / verified / superseded / archived；新条目默认 provisional；不再需要 3 次。
4. 索引增加 `scope`/`status` 列（旧五列保留）；草稿/provisional 立即进入可检索索引（可单独分区）。
5. 把对账历史链移到 `archive/ledger-history.md`；索引只保留当前短账目。

### 6.2 案例管理

1. `create`：建案例即写索引（provisional），不再等 3 次。
2. `update`/`hit`：支持 D- 和 C-；追加证据/变体，更新 `updated_at`/`hit_count`，不重写事故。
3. `status`：provisional→verified/superseded/archived；需要证据理由。
4. 保留事务、编号、回滚、账目校验。
5. 增加并发锁/写入前重读。

### 6.3 检索

1. 新增 `search_memory.py`：
   - 读取索引规模；
   - 小于阈值（默认 200）全文返回精简索引；
   - 大于阈值按关键词/标签/信号/形状名筛选；
   - 返回少量候选（默认 ≤5）的 ID/路径/摘要；
   - 排除 superseded/archived（除非显式要求）。
2. 模型负责语义复核与是否读详情。
3. 不引入向量库/Embedding。

### 6.4 校验与测试

1. `check_casebook` 支持新字段/新索引/旧格式兼容；增加“索引可重建”校验。
2. 真实文件系统闭环测试：
   - 构造一个可复用问题；
   - 写入 provisional；
   - 检查索引自动更新；
   - 结束会话；
   - 新会话提出同类问题；
   - 验证命中并实际使用；
   - 追加新证据；
   - 验证更新原案例而非重复创建。
3. 测试报告必须区分真实执行/静态检查。

### 6.5 Phase 1 不做

- 不装 hook；
- 不改云同步（保留现有 backup/restore 作为可选）；
- 不做平台适配器；
- 不做大规模历史迁移；
- 不改 `~/.ai-casebook` 原数据；先在副本/测试库验证。

---

## 七、Phase 1 风险与回滚

| 风险 | 缓解 | 回滚 |
|---|---|---|
| 新索引格式打断旧校验器 | 双格式读取 + legacy 模式 | 切回旧索引/旧校验器 |
| 迁移 47 条案例时误改正文 | 只加元数据；正文哈希比对 | 从备份恢复 |
| 草稿立即进索引导致噪声 | 以 provisional 标记；检索排序降权 | 收回索引条目/恢复旧索引 |
| 新 `search_memory` 召回差 | 保留全文索引兜底；记录召回测试 | 停用脚本，回到手工读索引 |
| 多 Agent 并发写 | 文件锁 + 重读 + 冲突副本 | 从备份/冲突副本恢复 |
| 用户不接受三节取消 | 保留可选 legacy 开关 | 恢复旧默认 |

---

## 八、架构结论

1. **可保留的核心资产**：C-/D- 编号、案例正文、变体、5 本手册与 37 个资产、事务/编号/回滚、账目校验、隐私扫描、云端备份/恢复、初始化。
2. **必须改造的核心**：`manage_casebook.py` 的生命周期与字段模型；`check_casebook.py` 的索引/状态校验；`cloud_casebook.py` 的同步模型；`check_skill.py` 的共享库耦合；`stop_gate`/`check_report` 的三节强制。
3. **必须新增的模块**：检索（`search_memory.py`）、事件捕获（Phase 2）、平台适配器（Phase 4）、状态/作用域管理、索引重建、并发锁。
4. **不能直接复用旧数据校验器**：36/47 历史案例不兼容；必须先做 legacy 解析/迁移归一化。
5. **Phase 1 应最小化**：只做写入/索引/召回/更新；先不碰 hook 与云同步；用真实文件系统测试证明闭环。
