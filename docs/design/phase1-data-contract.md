# Phase 1 数据契约（Draft 0.1）

> 阶段：Phase 1 —— 最小记忆闭环
> 状态：**DRAFT，等待产品负责人确认；确认前不得修改任何实现代码**
> 依据：`ai-dev-gate2.0架构.md`、`docs/audit-v2/` 七份审计文档、Phase 1 实施主控提示词中的冻结决策
> 范围：只覆盖 Phase 1 的数据格式、索引、检索、案例管理、校验与检查分层
> 数据安全：真实库 `~/.ai-casebook` **不在 Phase 1 的读写范围**；全部开发与测试使用 `~/.ai-casebook-test/` 或产品负责人指定的副本。

---

## 0. 决策摘要（契约选择，待确认）

| 决策项 | 本契约选择 | 理由 | 影响 |
|---|---|---|---|
| 元数据载体 | 兼容式 `>` 块，不引入 YAML Front Matter | 47 条历史案例已用 `>` 块；零正文重写；无需 YAML 解析依赖；与旧解析器同源 | 列表字段用逗号分隔；未来若需嵌套再单独迁移 |
| 新案例编号 | 新案例一律分配 `C-`；`D-` 冻结为历史草稿命名空间 | 三击门槛删除后不再需要“草稿区转正”；`status` 表达可信度；编号不随状态变化，链接稳定 | 不再新建 `D-`；旧 `D-005 ~ D-020` 保持原样 |
| 索引布局 | 单一扁平表，不再按家族分区 | 机器可读、插入/重建简单、provisional 与正式同一检索路径 | 旧家族分区在测试库重建时转为扁平表；家族信息保留在案例元数据 |
| provisional 位置 | 与 verified 同表，用 `status` 列标记 | 避免双索引/双检索路径；立即可检索；排序降权即可 | 旧草稿不进入 Phase 1 索引 |
| 索引账目 | 只保留轻量对账行 + 转正链；健康行退役 | 冻结决策要求零日常维护；历史链移出索引 | 旧健康行/历史链只进归档，不再参与日常读取 |
| `create` 的 hit_count | 0；每次 `update` 加 1 | 创建不是“复用命中”；命中次数只作统计 | 旧 `命中次数` 原样映射，不重算 |
| v2 写命令的云行为 | 不自动云备份；Phase 1 不调用 `cloud_casebook` | 冻结决策：Phase 1 不做云同步改造；避免测试库写入真实云端 | 云备份留到 Phase 3；旧云逻辑不被触发 |
| 旧命令 | `hit`/`promote`/`discard` 退出 v2 主线；旧草稿只读 | 三次命中机制完全删除；旧草稿分类推迟到 Phase 5 | 旧数据保留；不新建 D-；不自动转正 |
| 检索前提 | `search_memory.py` 要求索引 v2；旧索引先 `rebuild-index` | 统一检索路径，避免同时维护旧/新两套解析 | 测试库先用 `rebuild-index` 生成 v2 索引 |
| 写命令 casebook 参数 | v2 写命令必须显式 `--casebook`，不默认真实库 | 防止 Phase 1 误写 `~/.ai-casebook` | 测试统一传 `--casebook ~/.ai-casebook-test` |
| check 分层 | `check_core` 离线自测；`check_integration` 测试库/安装副本/trigger_hint | 冻结决策要求；日常不被真实库全检绑架 | 默认只跑 core；integration 显式运行 |
| 脚本口径 | Phase 0 基线 12 个脚本；Phase 1 新增 `search_memory.py` | 不再沿用旧的模糊数量口径 | 实际文件数以仓库为准 |
| 旧案例默认值 | 旧 C- 读取时默认 `scope=global`、`status=provisional`、`confidence=low`、`source=null` | 不默认宣称 verified；不编造来源；不持久化分类 | 仅用于读取/索引兼容；Phase 5 再正式分类 |

---

## 1. 案例文件 v2 格式

### 1.1 元数据位置与格式选择

**选择：标题后的兼容式 `>` 块。**

规范位置：

```markdown
# C-032 形状名

> schema：2
> id：C-032
> name：形状名
> scope：global
> project：null
> status：provisional
> confidence：low
> source：execution_failure
> created_at：2026-11-25T18:30:00+08:00
> updated_at：2026-11-25T18:30:00+08:00
> hit_count：0
> tags：environment, validation
> related：C-028, C-031
> playbook：null
> family：§X 家族名

**信号**：……
**事故**：……
**根因**：……
**红线**：……
**检查**：……
**迁移判据**：……
**操作知识**：……

---

*变体*：
- 2026-11-25：首次证据
```

**为什么不用 YAML Front Matter：**

1. 47 条真实案例已使用 `>` 块；Phase 1 不重写历史正文和元数据，避免迁移风险。
2. 不引入 PyYAML 等外部依赖；Python 标准库即可解析。
3. 不与 Markdown 正文中的 `---` 分隔线冲突。
4. 现有 `manage_casebook.py` 已有 `> key：value` 解析基础，兼容成本最低。
5. 列表字段（`tags`/`related`）用逗号分隔足够 Phase 1 使用；未来若需要嵌套结构，再单独做 YAML 迁移。

**代价与约束：**

- 列表只能是扁平逗号分隔；不允许嵌套。
- 值不能包含换行；`|` 会被索引转义。
- 元数据块只认已知键；其他 `>` 引用行（如案例里的提示语）原样保留，不当作元数据。

### 1.2 元数据语法与解析规则

- 规范写法：`> <key>：<value>`，使用全角冒号 `：`。
- 读取兼容：接受 `：` 或 `:`，冒号两侧允许空白。
- 元数据块：H1 标题之后、连续的 `>` 行；遇到第一个空行后继续的 `>` 行**不自动算元数据**（避免把正文引用误当元数据）；只接受下表已知键。
- 写入顺序：按 1.1 示例的固定顺序；缺失的可选字段不写（或写 `null`，见字段表）。
- 编码：UTF-8；换行：新写入统一 LF；旧文件保留原换行，不在 update 时无意改写。
- 标题：`# C-xxx 形状名`；`id` 必须等于标题编号；`name` 必须等于标题去掉编号后的名称。
- 旧文件没有 `schema` 时按 legacy 处理；有 `schema：2` 或同时存在英文 `scope`/`status` 键时按 v2 处理。

### 1.3 字段定义

| 字段 | 必需 | 类型/取值 | 约束 | 旧字段来源 |
|---|---|---|---|---|
| `schema` | v2 写入必写 | `2` | 格式判别；legacy 无 | 无 |
| `id` | 是 | `C-\d{3,}` 或历史 `D-\d{3,}` | 唯一；不可变；与标题一致 | 标题/文件名 |
| `name` | 是 | 字符串 | 非空；不含换行和 `|`；与标题一致 | 标题去编号 |
| `scope` | 是 | `global` / `project` | `project` 时 `project` 必填；`global` 时 `project=null` | 无；legacy 默认 `global` |
| `project` | 条件 | `null` 或项目短名 | 建议小写 ASCII：字母/数字开头，可含 `.` `_` `-`；不得含路径分隔符 | 无；legacy 默认 `null` |
| `status` | 是 | `provisional` / `verified` / `superseded` / `archived` | 新案例默认 `provisional`；状态迁移见 4.4 | `状态：草稿` → `provisional`；`状态：正式` → `verified`；缺失 → `provisional` |
| `confidence` | 是 | `low` / `medium` / `high` | 新案例默认 `low`；`verified` 不接受 `low`（见 4.4） | 无；legacy 默认 `low` |
| `source` | 是（v2） | `user_correction` / `self_detected` / `execution_failure` / `successful_method` / `task_retrospective` / `knowledge_update` | 不表示可信度；只表示来源 | 无；legacy 为 `null` |
| `created_at` | 是（v2） | ISO 日期或日期时间 | v2 写 `YYYY-MM-DDTHH:MM:SS+08:00`（允许可选微秒）；legacy 可为 `YYYY-MM-DD`；不得晚于 `updated_at` | `创建日期` |
| `updated_at` | 是（v2） | 同上 | v2 写当前时间；必须严格大于旧 `updated_at`（同一秒内用微秒递增）；legacy 缺失为 `null` | 无；legacy 的 `转正日期` 保留为 `verified_at`，不冒充 updated_at |
| `hit_count` | 可选 | 非负整数 | v2 创建为 0；每次 update +1；只统计，不作门槛 | `命中次数` |
| `tags` | 可选 | 逗号分隔字符串 | 去空白；不允许逗号出现在单个标签内；空值写 `null` 或省略 | 无 |
| `related` | 可选 | 逗号分隔 ID | `C-xxx` / `D-xxx` 形式；不存在时输出 `WARN: <id> related -> <target> not found`，不阻断检索、退出码不变 | `参见` 不自动解析，保持正文 |
| `playbook` | 可选 | `null` 或相对路径 | 形如 `playbooks/<project>/manual.md`；存在时才有效 | `**操作知识**` 行 |
| `family` | 可选 | 字符串 | 兼容旧索引分组；v2 索引不再按家族分区 | `家族` |
| `verified_at` | 可选（legacy） | 日期/日期时间 | 旧 `转正日期` 原样保留；v2 不自动写 | `转正日期` |
| `promotion_mode` | 可选（legacy） | 字符串 | 旧 `转正方式` 原样保留；不作为 v2 机制 | `转正方式` |

### 1.4 状态与来源枚举

**status：**

| 值 | 含义 | 默认可检索 | 允许的操作 |
|---|---|---|---|
| `provisional` | 初步经验，证据尚不充分 | 是 | update、status→verified/superseded/archived |
| `verified` | 已有足够证据支持 | 是 | update、status→superseded/archived |
| `superseded` | 已被更新经验替代 | 默认否 | status→archived；update 仅追加历史变体 |
| `archived` | 不再适用/不再需要 | 默认否 | 无状态迁出；仍可读取 |

**source：** `user_correction`、`self_detected`、`execution_failure`、`successful_method`、`task_retrospective`、`knowledge_update`。来源只说明经验如何产生，不决定 status/confidence。

### 1.5 旧字段兼容映射

| 旧字段 | 读取映射 | 写入策略 |
|---|---|---|
| `家族` | `family` | 旧文件原样；v2 新案例可选写入；不参与 v2 索引分区 |
| `命中次数` | `hit_count`（整数） | 旧文件原样；v2 新案例从 0 开始；不猜缺失值 |
| `状态：草稿` | `status=provisional` | 旧文件不改写；v2 不再写 `状态` 中文键 |
| `状态：正式` | `status=verified`（仅读取解释） | 旧文件不改写；Phase 5 再正式分类 |
| `状态` 缺失 | `status=provisional`（仅读取默认） | 不自动写入旧文件 |
| `创建日期` | `created_at`（日期精度保留） | 旧文件原样；缺失时为 `null`，不编造 |
| `转正日期` | `verified_at` | 旧文件原样；v2 不自动生成 |
| `转正方式` | `promotion_mode` | 旧文件原样；不作为 v2 机制 |
| `**操作知识**` | `playbook`（能解析时） | 旧文件原样；v2 可用 `--playbook` 写入元数据；两处都存在时必须一致 |
| `参见` | 不自动映射 | 保留正文；`related` 需显式字段或人工补 |

**关键约束：**

- 旧 C- 无 `status` 时读取为 `provisional`，**不默认 verified**；这是读取默认，不是 Phase 5 分类。
- 旧 D- 继续留在 `cases/_drafts/`；Phase 1 不索引、不分类、不改写；`D-001 ~ D-004` 的转正链保留。
- 旧格式字段不会被批量重写；只有在显式迁移/显式转换时才可新增 v2 元数据。

### 1.6 正文结构与解析兼容

正文结构保持：

- `**信号**`：必需（v2）。
- `**事故**`：必需（v2）；必须兼容 `**事故**（日期）：` 形式。
- `**根因**`：必需（v2）。
- `**红线**`：必需（v2）；v2 新写入按“去首尾空白后的完整字符串长度（含空格标点）”≤30；超长报错必须给出实际长度；旧文件超长只告警，不截断。
- `**检查**`：可选；2.0 允许省略，不强迫编造。
- `**迁移判据**`：可选。
- `**操作知识**`：可选；与 `playbook` 元数据对应。
- `*变体*`：必需小节头；更新只追加条目，不重写事故/根因/红线。

**字段解析规则：**

1. 标签行形如 `**信号**：内容`；`事故` 标签可带括号说明：
   ```markdown
   **事故**（2026-10-25，某项目）：
   正文……
   ```
2. 标签后内容可以跨多行；遇到下一个 `**标签**`、`---` 或 `*变体*` 结束当前字段。
3. `信号`/`红线` 用于索引时，取该字段第一个非空段落并折叠为单行；正文保持原样。
4. `**事故**（日期）` 的括号内容只作旧格式兼容，不写入新元数据；v2 新案例推荐 `**事故**：`。
5. 不强制重写旧正文；解析器兼容旧标签即可。

### 1.7 编号与命名

- 历史编号：`C-001 ~ C-031`、`D-005 ~ D-020` 原样保留；`D-001 ~ D-004` 只存在于转正链。
- Phase 1 新建案例：**只分配 `C-`**，从现有最大 C 编号 +1，三位数字起步；超过 999 自然扩展位数。
- 编号分配必须扫描：
  - `cases/C-*.md`；索引中的 C- 编号；`archive/ledger-history.md`；转正链；旧案例正文中的 C- 引用。
  - 任一处出现过的编号都不得复用。
- `D-` 不再新建；旧 D- 保持目录与编号。
- 新文件名：`<id>_<safe_name>.md`；`safe_name` 去掉路径分隔符、控制字符、`|`、`(`、`)`、`[`、`]`，空白折叠为 `_`，长度上限 80；空名用 `unnamed`。
- 标题：`# <id> <name>`；元数据 `id`/`name` 与标题必须一致。

### 1.8 更新不变量

`update` 只允许改变：

- `updated_at`
- `hit_count`
- `*变体*` 小节追加条目

`update` 不得改变：

- `id`、`name`、`scope`、`project`、`status`、`confidence`、`source`、`created_at`
- 信号、事故、根因、红线、检查、迁移判据、操作知识正文
- 标题、文件名

实现必须在写入前比较受保护字段/段落的规范化文本哈希；变化则拒绝并回滚。legacy C-/D- 在 Phase 1 一律拒绝 `update`；不伪造 `updated_at`/`hit_count`。只有 v2 C- 支持 update。

### 1.9 严格/旧格式校验差异

| 规则 | v2 strict | legacy |
|---|---|---|
| 必需元数据 | schema/id/name/scope/project/status/confidence/source/created_at/updated_at | 无 v2 必需字段；用旧字段/标题/默认值 |
| 红线长度 | 去首尾空白后的完整长度（含空格标点）>30 报错，错误含实际长度 | >30 只告警，保留全文 |
| `**事故**（日期）` | 接受；新写入推荐标准形式 | 接受 |
| 缺少 v2 字段 | 报错 | 用默认值读取；不写回 |
| 索引行 | 必须在 v2 索引中，status/scope 一致 | 旧索引允许五列/健康行；v2 索引允许 legacy 案例行使默认值 |
| 正文真实性 | 不校验 | 不校验 |

---

## 2. 索引 v2

### 2.1 文件与表头

文件：`<casebook>/00_index.md`

标题：`# CASEBOOK v2 · 00_index`

表头固定为：

```markdown
| 编号 | 形状名 | 信号（什么现象=踩了这个坑） | 红线（新案≤30字） | scope | status | 详情 |
|---|---|---|---|---|---|---|
```

- 保留旧五列：编号、形状名、信号、红线、详情。
- 新增 `scope`、`status` 两列，放在红线与详情之间。
- 单一扁平表；不再使用 `## §A ...` 家族分区。
- 行按 C- 数值升序；不按家族/状态重排，保证可重建、可 diff。
- `status` 为 `superseded`/`archived` 的行仍保留在索引中（可查询、可追溯），但检索默认排除。

### 2.2 行规则

- 详情链接：`[C-xxx](cases/<文件名>)`，相对路径、POSIX 分隔符。
- 单元格内 `|` 写成 `\|`；换行折叠为空格；信号/红线取正文第一个非空段落。
- 红线保留全文，不因 legacy 超长而截断；索引的“新案≤30字”表头只约束新写入。
- 不允许 D- 行；旧 D- 在 Phase 1 不索引。
- 每行必须对应真实存在的 C- 文件；无孤儿、无断链、无重复编号。

### 2.3 provisional 索引策略

**选择：同表 + status 列。**

- 新建案例默认 `provisional`，写入后立即出现在索引表。
- 检索默认包含 provisional（低权重排序），不把草稿放进不可见区域。
- superseded/archived 同行保留但检索默认排除。
- 不采用“独立 provisional 分区”：避免双表同步、双检索路径、迁移后链接漂移。
- 旧 D-005 ~ D-020 不进入 Phase 1 索引；它们保留为历史草稿，Phase 5 再处理。

### 2.4 尾部账目

索引尾部只保留两行：

```markdown
**对账行**：索引条目数 = N = 详情文件数（不含 _drafts/）= N。最后核对：2026-11-25T18:30:00+08:00（说明）
**转正链**：D-001→C-028（2026-10-26）；D-004→C-029（2026-10-27）；D-002→C-030（2026-10-27）；D-003→C-031（2026-10-27）
```

- 不再有 `**健康行**`；X/Y/Z 退役。
- `N` 统计 `cases/C-*.md`（含 provisional/verified/superseded/archived），不含 `_drafts/`。
- 对账行不再追加“此前 ...”历史；历史进归档文件。
- `**转正链**` 原样保留旧 D→C 链；新 v2 案例的状态迁移不产生新链，不做 ID 替换。
- 若没有链，写 `**转正链**：无`。

### 2.5 历史链归档

目标文件：`<casebook>/archive/ledger-history.md`

格式：

```markdown
# Ledger History

> 由 rebuild-index --migrate-history 生成；原始条目按时间顺序保存，不编辑。
> 生成时间：2026-11-25T18:30:00+08:00

## 旧对账历史

- 2026-11-25（P0-1 专项修复轮收尾）：……
- 2026-11-25（评审缺陷修复批收尾）：……
- ……

## 旧健康行

建库以来识别事故 X 次 / 起草 Y 条 / 转正 Z 条……当前：X=39 / Y=20 / Z=4
```

- 迁移函数把旧 `**对账行**` 按 `此前` 分段，旧段按原顺序写入 `archive/ledger-history.md`。
- 当前段保留在新索引的 `**对账行**`；旧的 `**健康行**` 原文进归档。
- 归档文件不参与检索、不计入索引条目、不参与对账。
- 归档文件缺失是合法的（新库/空库）；存在时只要求可读。

### 2.6 索引重建

命令：`manage_casebook.py rebuild-index`。

参数：

```text
--casebook <path>      必填
--check                只比较，不写；发现差异退出 1
--write                生成并原子替换索引
--migrate-history      把旧对账历史/健康行移入 archive/ledger-history.md（需 --write）
--dry-run              打印将生成的摘要，不落盘
```

行为：

1. 扫描 `cases/C-*.md`；旧 `_drafts/` 不扫描。
2. 对每个案例解析 id/name/信号/红线/scope/status；legacy 用兼容默认值。
3. 生成扁平行、对账行、转正链；不写健康行、不写历史链。
4. `--check` 比较表行（id/name/信号/红线/scope/status/链接）与尾部结构；**不比较对账日期/说明文本**（避免时间戳误报）。
5. `--write` 先把当前索引备份到 `archive/index-backup-<timestamp>.md`，再原子替换；失败回滚。
6. 写后运行 `check_casebook`；失败回滚索引。
7. `--check` 是“索引可重建校验”：能重建且与现有行一致，才通过。

### 2.7 索引规模与 active 数量

- `active` = status 为 provisional 或 verified 的行。
- `inactive` = superseded 或 archived。
- 检索阈值按 **active 行数** 判断；inactive 不影响全文/过滤模式切换。
- 索引文件仍包含 inactive 行；检索默认排除。

---

## 3. `search_memory.py` 接口契约

### 3.1 CLI

```text
python scripts/search_memory.py \
  --casebook <path> \
  --query "<自然语言/关键词>" \
  [--scope all|global|project] \
  [--project <name>] \
  [--limit 5] \
  [--threshold 200] \
  [--include-inactive] \
  [--format json|text] \
  [--config <path>]
```

- `--casebook` 必填（Phase 1 不默认真实库；测试统一 `~/.ai-casebook-test`）。
- `--query` 可选；省略/空字符串时返回全文精简索引（小索引模式）；大索引模式要求非空 query。
- `--limit` 默认 5，范围 1~20；对应“默认详情读取不超过 5 条”。
- `--threshold` 默认 200；可被 `<casebook>/config/settings.json` 的 `index_full_read_threshold` 覆盖；CLI 优先。
- `--scope` 默认 `all`；但 `--project` 未提供时，作用域规则见 3.4。
- `--include-inactive`：把 superseded/archived 纳入候选（默认不纳入）。
- `--format` 默认 `json`；`text` 为人类可读摘要。
- 只读；不加写锁，可并发运行。

### 3.2 配置文件

可选文件：`<casebook>/config/settings.json`

```json
{
  "index_full_read_threshold": 200,
  "max_case_details": 5
}
```

- 文件不存在时使用默认值；不自动创建。
- 只读阈值/详情上限；不保存凭据、不同步。

### 3.3 检索行为

1. 读取 `<casebook>/00_index.md`。
2. 若索引不是 v2（没有 `scope`/`status` 表头），报错并提示先运行 `rebuild-index --write`；不静默回退到旧索引。
3. 统计 active 行数。
4. `active < threshold` → **full_index 模式**：
   - `entries` 返回全部 active 精简行；
   - 同时对 query 打分，`candidates` 返回 score>0 的前 `limit` 条；
   - query 为空时 `candidates=[]`。
5. `active >= threshold` → **filtered 模式**：
   - 不返回 `entries`；
   - 按 3.4 打分，`candidates` 返回 score>0 的前 `limit` 条；
   - query 为空时报错（退出 2）。
6. 默认排除 superseded/archived；`--include-inactive` 时纳入，但仍按 status 降权。
7. 只返回索引字段和相对路径；不读取案例正文。

### 3.4 作用域与排序

**作用域规则：**

| 参数 | 返回 |
|---|---|
| 无 `--project`，`--scope all` | 只返回 global 行（默认安全隔离） |
| `--project <name>` | global + 该 project 的行 |
| `--scope global` | 只返回 global |
| `--scope project` | 必须同时给 `--project`；只返回该 project 的行 |
| `--scope all` + `--project` | global + 该 project |
| 显式 `--scope all` 且要求跨项目审计 | 允许返回所有 project；默认不这样做 |

**打分（确定性，非语义）：**

| 匹配 | 分值 |
|---|---|
| 信号字段包含完整 query 或关键词 | 10 |
| 形状名包含完整 query | 8 |
| 标签命中 | 6 |
| 红线命中 | 4 |
| 编号精确命中 | 5 |
| scope=project 且与 `--project` 匹配 | +3 |
| status=verified | +2 |
| status=provisional | 0 |
| status=superseded/archived（仅 include 时） | -5 |
| 文件 mtime 在最近 30 天（仅同分排序） | +1 |

排序：总分降序 → verified 优先 → project 优先 → 文件 mtime 降序 → 编号升序。

**中文匹配规则（确定性，不是语义）：**

- 先把 query 转小写；按空白/标点切出 ASCII 词；对连续中文串生成 2-gram 与 3-gram。
- 字段匹配分三层：完整 query 子串 > 3-gram > 2-gram。
- 候选资格：完整 query/短语命中，或至少 1 个 3-gram 命中，或至少 2 个不同的 2-gram 命中；否则不进入 `candidates`。这避免单个常见 2-gram 造成大量误召回。
- 例：`构建产物旧` 可通过 `旧产` + `产物` 命中 C-014 的“184块变45块旧产物”；`环境检测假阳性` 直接命中 C-001 名称；`退出码` 直接命中 C-008 名称。
- 字段权重：信号 10、形状名 8、标签 6、红线 4；完整短语取字段权重，n-gram 得分按 3-gram=2、2-gram=1 累加并按字段权重封顶。
- 只做关键词/标签/信号匹配；语义判断由模型完成。
- 不引入向量数据库、Embedding、外部检索服务。
- 无关 query 的 `candidates` 为空；full_index 模式的 `entries` 仍可包含全部 active 行（供模型语义筛选），这是两种字段的职责差异。

### 3.5 返回格式

JSON（默认）：

```json
{
  "schema": "ai-dev-gate-search-v1",
  "casebook": "<casebook 路径>",
  "query": "环境检测假阳性",
  "mode": "full_index",
  "threshold": 200,
  "index_total": 32,
  "active_total": 32,
  "returned": 1,
  "entries": [
    {
      "id": "C-001",
      "name": "环境检测假阳性",
      "scope": "global",
      "status": "provisional",
      "path": "cases/C-001_环境检测假阳性.md",
      "signal": "探测/校验逻辑给出成功；通过率高得反常",
      "redline": "判定成功只有一条路：真跑+退出码0+解析出结果，禁降级兜底"
    }
  ],
  "candidates": [
    {
      "id": "C-001",
      "name": "环境检测假阳性",
      "scope": "global",
      "status": "provisional",
      "path": "cases/C-001_环境检测假阳性.md",
      "score": 18,
      "matched": ["name", "signal", "redline"]
    }
  ]
}
```

- `entries` 仅 full_index 模式返回；filtered 模式为 `[]` 或省略（契约选择：始终返回 `entries: []`，便于消费方统一）。
- `candidates` 始终 ≤ `limit`。
- `path` 为相对 casebook 的 POSIX 路径，便于跨平台。
- 不返回案例正文、不返回元数据长文本。

### 3.6 退出码与错误

| 退出码 | 含义 |
|---|---|
| 0 | 成功；即使 0 候选也算成功 |
| 1 | casebook/索引缺失、索引损坏、索引不是 v2 |
| 2 | 参数错误；大索引模式缺少 query |

- 错误输出到 stderr；stdout 只输出 JSON/text 结果。
- 不自动重建索引；提示用户运行 `manage_casebook.py rebuild-index --write`。

---

## 4. `manage_casebook.py` 新命令契约

### 4.1 命令矩阵

| 命令 | 作用 | 作用对象 | 是否写索引 | Phase 1 主线 |
|---|---|---|---|---|
| `create` | 新建 provisional 案例并立即进索引 | 新 C- | 是 | 是 |
| `update` | 追加证据/变体，更新 hit_count/updated_at | 仅 v2 C- | 否 | 是 |
| `status` | 状态迁移 | v2 C- | 是（status 列） | 是 |
| `list` | 列出案例/状态 | 全部 | 否 | 辅助 |
| `rebuild-index` | 重建索引/迁移历史 | 索引 | 是 | 是 |
| `hit` | — | — | — | **移除** |
| `promote` / `discard` | — | — | — | **退出主线**，不新建 D- |

### 4.2 `create`

```text
python scripts/manage_casebook.py create \
  --casebook <path> \
  --source <草稿正文.md> \
  --origin execution_failure \
  --scope global \
  --confidence low \
  [--project <name>] \
  [--family <name>] \
  [--short-name <name>] \
  [--tags "a, b"] \
  [--related "C-001, C-002"] \
  [--playbook playbooks/<project>/manual.md] \
  --dedup-checked
```

- `--casebook` 必填；不默认真实库。
- 写命令要求索引已是 v2；若索引为 legacy，先运行 `rebuild-index --write --migrate-history`，否则拒绝写入并给出提示。
- `--source` 是正文文件；`--origin` 是 source 枚举（避免与文件参数重名）。
- 新案例状态固定 `provisional`；不接受 `--status verified`。
- `hit_count=0`；`created_at=updated_at=当前 ISO 时间`。
- 分配下一个 C- 编号（见 1.7）；文件名用 safe_name。
- 正文必须含 H1 标题、信号/事故/根因/红线、`*变体*`；`检查` 可省略。
- 红线按“去首尾空白后的完整字符串长度（含空格标点）”≤30（严格）；超长报错包含实际长度。旧式 `**事故**（日期）` 可被解析，但新写入推荐标准形式。
- `scope=project` 时 `--project` 必填；`scope=global` 时 project=null。
- `--dedup-checked` 必填：表示 AI 已查索引/草稿并做语义查重；脚本仍做精确规范化名称查重，发现同名拒绝并提示用 `update`。
- 写入顺序：案例文件 → 索引行 → 对账行；事务提交；新案例本身按 strict 校验，整库运行 `check_casebook --mode auto`（测试库可能同时含 legacy 案例）；失败回滚。
- 不调用 `cloud_casebook`；不联网。
- 输出示例：`CREATED C-032 status=provisional index=updated path=cases/C-032_xxx.md`。

### 4.3 `update`

```text
python scripts/manage_casebook.py update C-032 \
  --casebook <path> \
  --note "2026-11-25：新增同类证据……"
```

- `--casebook` 必填；ID 必须是 v2 C-。
- **legacy C-/D- 一律拒绝 update，Phase 5 后开放**；不递增旧 `命中次数`、不添加/修改任何元数据。
- `--note` 必填、非空；折成单行；若 note 自带前置日期，去掉后由脚本写入 `- YYYY-MM-DD：note`；同一案例中完全重复的 note 拒绝计数。
- v2 C-：
  - 追加 `- YYYY-MM-DD：note` 到 `*变体*`；
  - `hit_count += 1`；
  - `updated_at = now`（严格大于旧值）；
  - 其余字段/正文不变；
  - 索引不变（索引无 hit_count/updated_at 列），但运行 `check_casebook`。
- 更新前重新读取目标文件；比较受保护段落哈希；任何正文/元数据变化 → 拒绝并回滚。
- 不修改事故/根因/红线/标题/编号/文件名。
- 不调用云备份。

### 4.4 `status`

```text
python scripts/manage_casebook.py status C-032 \
  --casebook <path> \
  --to verified \
  --reason "复现两次，检查动作可机械执行" \
  [--confidence medium]
```

- 仅 v2 C-；legacy 文件拒绝，提示 Phase 5。
- `--to` 必填；`--reason` 必填、非空。
- 允许迁移：

| 当前 | 允许目标 |
|---|---|
| provisional | verified / superseded / archived |
| verified | superseded / archived |
| superseded | archived |
| archived | 无（终态） |

- 相同状态拒绝；不允许降级/复活。
- 目标 `verified` 时，最终 confidence 必须为 medium/high；若当前 low 且未给 `--confidence medium|high`，拒绝。
- 更新 `status`、`updated_at`、索引 status 列；不改正文、id/name/scope/project/source。
- 不增加 hit_count；不修改转正链。
- superseded/archived 行保留在索引；检索默认排除。
- 写后运行 `check_casebook`；失败回滚。

### 4.5 `list`

```text
python scripts/manage_casebook.py list --casebook <path> [--status ...] [--scope ...]
```

- 只读；打印 id、name、scope、status、hit_count、updated_at。
- 替代旧 `status` 的列表用途；旧 `status` 子命令已改作状态迁移。

### 4.6 `rebuild-index`

见 2.6。补充：

- 只扫描 C-；不扫描 D-。
- legacy C 使用读取默认值生成行；不写案例文件。
- `--migrate-history` 只在 `--write` 时生效；`--dry-run` 显示计划。
- 失败不留下半套索引；先备份旧索引。

### 4.7 事务、锁与重读

- 锁：`~/.ai-dev-gate/locks/<sha256(casebook_abs)[:16]>.lock`；不放进案例库，避免被索引/备份。
- 锁超时 10 秒；Windows `msvcrt.locking`，POSIX `fcntl.flock`；异常退出释放。
- 写流程：
  1. 获取锁；
  2. 重新读取目标案例/索引/版本（hash）；
  3. 在内存构造变更；
  4. 校验（strict 或 legacy）；
  5. 写 `.tmp` → 原子替换；
  6. 运行 `check_casebook`；
  7. 任一步失败 → 恢复原字节、清理 `.tmp`、退出 1。
- 写入前若目标文件/索引 hash 与初次读取不同 → 冲突错误，不覆盖。
- 索引重建额外备份到 `archive/index-backup-<timestamp>.md`。

### 4.8 无云、无真实库

- v2 命令不调用 `cloud_casebook.py`；不读写 `~/.ai-dev-gate/cloud.json` / `state.json`。
- 不访问网络。
- `--casebook` 必填；测试必须显式指向测试库。
- 不提供 `--no-cloud` 作为主要安全手段；默认就没有云行为。

### 4.9 旧命令与旧草稿

- `hit` 移除；`promote`/`discard` 退出 v2 主线，不再用于新案例。
- 旧 D-005 ~ D-020 保持文件、编号、正文；Phase 1 不分类、不迁移、不改写。
- legacy C-/D- 一律拒绝 `update` 与 `status`；Phase 5 后开放。
- `D-001 ~ D-004` 的转正链保留在索引尾部。
- 不新建 D-，不执行 D→C 改名。

### 4.10 退出码

| 退出码 | 含义 |
|---|---|
| 0 | 成功 |
| 1 | 校验失败、冲突、文件缺失、回滚 |
| 2 | 参数错误 |

Phase 1 不使用云待备份退出码。

---

## 5. 校验器 v2 行为

### 5.1 CLI 与模式

```text
python scripts/check_casebook.py \
  --casebook <path> \
  [--mode auto|strict|legacy] \
  [--protocol <file> ...] \
  [--index-rebuild-check] \
  [--selftest]
```

- `--mode auto`（默认）：索引格式决定索引校验；每个案例自动识别 v2/legacy。
- `--mode strict`：只接受 v2 案例与 v2 索引；用于新库/CI。
- `--mode legacy`：旧五列索引与旧案例；保留旧账目检查；用于真实库只读兼容。
- `--index-rebuild-check`：调用重建逻辑做内存比对，不写文件；有差异退出 1。

### 5.2 格式识别

- 索引 v2：表头含 `scope` 与 `status` 列；尾部无健康行。
- 索引 legacy：五列表头，尾部有对账/健康/转正链。
- 案例 v2：`schema：2`，或英文 `scope` + `status` 同时存在。
- 案例 legacy：无上述标记；用 1.5 默认值解析。

### 5.3 校验项

| 检查 | v2 strict | auto/legacy |
|---|---|---|
| 必需元数据/类型/枚举 | 全部检查 | v2 案例检查；legacy 用默认值 |
| scope/project 一致性 | 检查 | 同左（legacy 默认 global） |
| created/updated 顺序 | 检查 | v2 检查；legacy 可空 |
| id/name 与标题一致 | 检查 | 检查 |
| 红线 ≤30（去首尾空白后完整长度，含空格标点） | 错误，报实际长度 | legacy 告警；v2 错误 |
| `**事故**（日期）` | 接受 | 接受 |
| 信号/事故/根因/红线非空 | 检查 | 检查（legacy 兼容解析） |
| `*变体*` 小节 | 检查 | 检查 |
| 受保护段落未被 update 改写 | 由 manage 保证；校验器可比对 | 同左 |
| 案例编号唯一 | 检查 | 检查 |
| 索引行 = C 文件 | 检查 | 检查（v2 索引）；legacy 检查五列 |
| 索引行 status/scope 与案例一致 | 检查 | v2 索引检查；legacy 索引用默认 |
| D- 行不得出现在索引 | 检查 | 检查 |
| 断链/孤儿 | 检查 | 检查 |
| 对账行 | v2 格式；不得含“此前” | 旧格式允许“此前” |
| 健康行 | v2 不允许 | 旧索引允许 |
| 转正链 | 保留；目标存在 | 同左 |
| 旧 D- 文件 | 不要求索引；可解析 | 允许；草稿数/计数按 legacy 检查 |
| 手册索引/指针 | 存在时检查 | 同左 |
| 协议引用 | 按现有规则 | 同左 |
| 内容真伪 | **不校验** | **不校验** |

### 5.4 索引可重建校验

- `--index-rebuild-check`：按 2.6 生成内存索引，与现有索引比较：
  - 比较：行数、id、name、信号、红线、scope、status、详情链接、对账行结构、转正链。
  - 不比较：对账行日期/说明、文件 mtime。
- 不一致输出 diff 摘要并退出 1；不自动写。
- `rebuild-index --check` 是同一逻辑的显式命令。

### 5.5 边界声明

- 不验证经验内容真实、根因正确、红线条目合理。
- 不做语义查重；只做规范化名称精确查重。
- 不自动判定 scope/project/status/confidence/source；legacy 默认值不是分类结论。
- 不修改任何文件（`--selftest` 只写临时目录）。

### 5.6 旧草稿兼容

- `auto`/`legacy` 模式可解析旧 D-005 ~ D-020；只做结构可读性与编号唯一检查。
- 不要求旧 D- 进索引；不要求 3 次计数；不修改。
- 旧 `_drafts/README.md` 的草稿数若存在，可与实际 D- 数比对；不通过只告警（Phase 1 冻结旧草稿）。
- `D-001 ~ D-004` 链检查目标 C- 存在。

---

## 6. `check_all.py` 分层

### 6.1 `check_core`（默认）

只跑离线自测与空库模板，不碰真实库：

1. `check_skill.py`（结构）
2. `check_skill.py --selftest`（扫描器）
3. `check_casebook.py --selftest`（含 v2/legacy 自测）
4. `manage_casebook.py --selftest`（v2 create/update/status/rebuild/回滚）
5. `search_memory.py --selftest`
6. `migrate_casebook_ascii.py --selftest`（适配新 CLI）
7. `cloud_casebook.py --selftest`（只适配受管命令名；同步逻辑不改）
8. 空库 v2 种子账目检查
9. `check_forbidden_patterns.py --selftest`
10. `wire_install.py --project-root <repo> --dry-run`
11. 不运行 `check_report_sediment.py`、`stop_gate.py`（冻结决策：退出默认检查）

### 6.2 `check_integration`

```text
python scripts/check_all.py --integration --casebook ~/.ai-casebook-test
```

- 对指定 casebook 运行 `check_casebook --mode auto --index-rebuild-check`；
- 运行 `trigger_hint.py --selftest`；
- 读取安装副本与源包差异：默认只报告，不覆盖、不同步；`--strict-installed` 才把漂移作为失败；
- 不写任何文件、不访问真实库（除非显式把 `--casebook` 指向真实库，且仍只读）。
- 默认 casebook 为 `~/.ai-casebook-test`；真实库不作为默认值。

### 6.3 默认行为

- `python scripts/check_all.py` → 只跑 core。
- `python scripts/check_all.py --integration --casebook <path>` → core + integration。
- 退出 0/1；`check_core` 全绿不等于目标库或运行版通过。

---

## 7. 测试库与安全边界

### 7.1 路径

- 测试库：`~/.ai-casebook-test/`（或产品负责人指定）。
- 真实库：`~/.ai-casebook/`；Phase 1 不读不写（只允许在测试准备阶段做只读复制）。
- 锁：`~/.ai-dev-gate/locks/<hash>.lock`（不放进案例库）。
- 配置：`<casebook>/config/settings.json`（可选）。
- 归档：`<casebook>/archive/ledger-history.md`、`archive/index-backup-<timestamp>.md`。

### 7.2 测试库准备

1. 从真实库只读复制到 `~/.ai-casebook-test/`：`cases/`、`playbooks/`、`Rules_Structure.md`（可选）。
2. 不复制/不修改真实库；复制前后校验真实库哈希不变。
3. 在测试库运行 `manage_casebook.py rebuild-index --write --migrate-history`，生成 v2 索引与归档。
4. 旧 D- 原样保留在测试库 `_drafts/`，不修改、不分类。
5. 所有 v2 写命令显式 `--casebook ~/.ai-casebook-test`。
6. 不读取 `~/.ai-dev-gate/cloud.json`；不执行云备份。

### 7.3 测试数据

- 新造案例使用唯一形状名和合成内容，不复制真实敏感信息。
- 测试 A 的案例作为闭环样本；测试 B 用 31 条真实 C- 的副本做召回基准。
- 测试 C 更新测试 A 的案例；不更新真实旧草稿。
- 测试 C 必须比较受保护段落哈希，证明事故/根因/红线未变。
- 测试 D 的正文哈希比较只针对复制的 31 条 C-；允许索引/元数据变化。
- 测试 E 使用 `check_core` 与 `check_integration --casebook ~/.ai-casebook-test`。

### 7.4 回滚

- 测试库是可丢弃副本；失败可整体删除重建。
- 每次 `rebuild-index --write` 前有索引备份；每次写事务失败回滚原字节。
- 真实库不受影响；若发现任何真实库哈希变化，立即停止测试并报告。

---

## 8. 验收映射（Phase 1 测试 A~E）

| 测试 | 契约要素 | 通过证据 |
|---|---|---|
| A 写入与索引 | 1.x、2.x、4.2、4.7 | 新案例文件元数据完整；索引行出现；`search_memory` 可命中；人为校验失败无残留/回滚 |
| B 召回基准 | 2.x、3.x、7.2 | C-001/C-014/C-008 命中；无关 query 的 candidates 为空；候选 ≤5；inactive 被排除 |
| C 跨会话闭环 | 1.8、4.3、3.x | 新会话命中；update 后 hit_count/updated_at 变化；变体追加；事故/根因/红线哈希不变；无重复案例 |
| D 历史兼容 | 1.4、1.5、1.6、2.6、5.3 | legacy 解析通过；31 个 C- 可查询；路径有效；31 个 C- 正文哈希不变 |
| E check 分层 | 6.x | `check_core` 全绿；`check_integration --casebook ~/.ai-casebook-test` 全绿 |

---

## 9. 实施文件计划与回滚

> 本节只说明契约确认后预计改哪些文件；**现在不执行**。

预计修改/新增：

- `scripts/manage_casebook.py`：v2 create/update/status/list/rebuild-index；legacy 兼容；锁/重读；移除 hit/promote/discard 主线。
- `scripts/check_casebook.py`：v2/legacy 双模式；索引重建校验；函数化入口；旧草稿兼容。
- `scripts/search_memory.py`：新增；接口见第 3 节。
- `scripts/check_all.py`：core/integration 分层；移除 stop/report 默认检查。
- `assets/casebook_seed/00_index.md`：改为 v2 空索引（含 scope/status、对账、转正链；无健康行）。
- `assets/casebook_seed/Rules_Structure.md`：仅同步 v2 结构说明；不重写历史事实。
- `scripts/init_casebook.py`：种子 v2；创建 `archive/`/`config/`（如需要）；`--force` 前备份。
- `scripts/check_skill.py`：`REQUIRED` 增加 `search_memory.py`；不改扫描策略。
- `scripts/cloud_casebook.py`：只适配自测里对 `manage` 新命令的调用；同步逻辑不动。
- `scripts/migrate_casebook_ascii.py`：只适配自测对新 CLI 的调用；迁移逻辑不动。
- `SKILL.md` / `README.md` / `references/protocol-v3.4.md`：最小命令与流程对齐（create/update/status/search；移除三击/强制三节的默认表述）；不引入 hook/云改造。
- `docs/test/phase1-test-report.md`：测试完成后新增。

回滚：

- 所有改动在独立分支/提交中进行；不改旧 tag。
- 测试库可丢弃；真实库不动。
- 种子/索引改动可回退到 Phase 0 版本。
- 新增 `search_memory.py` 可移除；旧脚本仍可恢复。
- 若契约确认后实现失败，保留旧版 `manage`/`check` 行为作为回退，不在未验证时替换运行版。

---

## 10. Phase 1 不做什么

- 不接 hook。
- 不改云同步策略，不访问真实云端。
- 不做平台适配器。
- 不迁移真实库。
- 不分类/不迁移 16 条旧草稿。
- 不做事件驱动记忆/任务结束自动反思。
- 不做向量检索/Embedding。
- 不做语义查重自动化；语义仍归 AI。
- 不重写历史正文。
- 不引入新的强制审批/三节/三次门槛。

---

## 11. 契约确认清单（请产品负责人确认）

以下为本契约提出的设计选择；确认后冻结为 Phase 1 实现依据。若有不同意见，请在实现前指出：

1. 元数据继续用 `>` 块，不引入 YAML；列表用逗号分隔。
2. 新案例只分配 `C-`，`D-` 冻结为历史草稿；不新建 D-。
3. 索引 v2 用单一扁平表；provisional 同表可检索。
4. 健康行 X/Y/Z 退役；索引只保留对账行 + 转正链；历史进 `archive/ledger-history.md`。
5. `create` 的 hit_count 从 0 开始；`update` 每次 +1。
6. 旧 C- 读取默认 `provisional/global/low/source=null`，不默认 verified；Phase 5 再分类。
7. `hit`/`promote`/`discard` 退出 v2 主线；legacy C-/D- 只读；`update` 只接受 v2 C-。
8. v2 写命令必须显式 `--casebook`；Phase 1 不自动云备份、不访问网络。
9. `search_memory.py` 要求 v2 索引；测试库先用 `rebuild-index --write --migrate-history`。
10. `check_all` 默认只跑 core；`check_integration` 需显式指定测试库；`stop_gate`/`check_report` 不进默认检查。
11. 旧红线超 30 字只告警不截断；新写入按“去首尾空白后的完整长度（含空格标点）”严格 30。
12. `verified` 状态要求 confidence 为 medium/high；`status` 命令可显式设置 confidence。
13. legacy C-/D- 一律拒绝 update；不伪造 `updated_at`/`hit_count`；Phase 5 后开放。

**契约状态：DRAFT。未确认前不开始写实现代码。**

---

## 附录 A：v2 案例最小示例

```markdown
# C-032 环境检测假阳性

> schema：2
> id：C-032
> name：环境检测假阳性
> scope：global
> project：null
> status：provisional
> confidence：low
> source：execution_failure
> created_at：2026-11-25T18:30:00+08:00
> updated_at：2026-11-25T18:30:00+08:00
> hit_count：0
> tags：environment, validation
> related：null
> playbook：null

**信号**：探测/校验逻辑给出“成功”；通过率高得反常。

**事故**：测试环境返回成功，但真实执行不可用；用户复现原问题。

**根因**：把探测工具的返回值当成真实执行结果。

**红线**：真跑 + 退出码 0 + 解析结果，缺一不算通过。

**检查**：运行真实操作并解析输出；再种坏值确认检查会红。

---

*变体*：
- 2026-11-25：首次证据，单次复现。
```

## 附录 B：v2 空索引种子

```markdown
# CASEBOOK v2 · 00_index

> 索引 v2：单一扁平表；provisional 同表可检索；历史链在 archive/ledger-history.md。

| 编号 | 形状名 | 信号（什么现象=踩了这个坑） | 红线（新案≤30字） | scope | status | 详情 |
|---|---|---|---|---|---|---|

**对账行**：索引条目数 = 0 = 详情文件数（不含 _drafts/）= 0。最后核对：YYYY-MM-DDTHH:MM:SS+08:00（空库）
**转正链**：无
```

## 附录 C：检索输出（小索引模式）

```json
{
  "schema": "ai-dev-gate-search-v1",
  "casebook": "<casebook 路径>",
  "query": "退出码",
  "mode": "full_index",
  "threshold": 200,
  "index_total": 32,
  "active_total": 32,
  "returned": 1,
  "entries": [
    {
      "id": "C-008",
      "name": "退出码撒谎",
      "scope": "global",
      "status": "provisional",
      "path": "cases/C-008_退出码撒谎.md",
      "signal": "验收全绿但产物/行为可疑",
      "redline": "退出码是被验对象，先种坏值见它红"
    }
  ],
  "candidates": [
    {
      "id": "C-008",
      "name": "退出码撒谎",
      "scope": "global",
      "status": "provisional",
      "path": "cases/C-008_退出码撒谎.md",
      "score": 18,
      "matched": ["name", "signal", "redline"]
    }
  ]
}
```

说明：`entries` 在小索引模式返回全部 active 精简行；`candidates` 才是对 query 打分后的候选（≤5）。无关 query 时 `candidates` 为空，但 `entries` 仍可供模型语义筛选。

## 附录 D：历史归档格式

```markdown
# Ledger History

> 由 rebuild-index --migrate-history 生成；原文按顺序保存，不编辑。
> 生成时间：2026-11-25T18:30:00+08:00

## 旧对账历史

- 2026-11-25（P0-1 专项修复轮收尾）：……
- 2026-11-24（最严格模式评分评审收尾）：……

## 旧健康行

建库以来识别事故 X 次 / 起草 Y 条 / 转正 Z 条……当前：X=39 / Y=20 / Z=4
```

## 附录 E：legacy 案例读取默认值

| 字段 | 默认 |
|---|---|
| `schema` | 无（legacy） |
| `scope` | `global` |
| `project` | `null` |
| `status` | `provisional`（若显式 `状态：正式` 则 `verified`） |
| `confidence` | `low` |
| `source` | `null` |
| `created_at` | `创建日期` 或 `null` |
| `updated_at` | `null` |
| `hit_count` | `命中次数` 或 `null` |
| `tags` | `[]` |
| `related` | `[]`（正文 `参见` 保留不自动解析） |
| `playbook` | 从 `**操作知识**` 解析，否则 `null` |
| `family` | `家族`（保留，不参与 v2 索引分区） |

**这些默认值只用于读取/索引兼容，不写回旧文件，也不代表 Phase 5 的最终分类。**
