# Phase 5 旧库迁移与切换契约（Draft 0.1）

> 阶段：Phase 5 —— 旧案例迁移、16 条 D 分类、真实库切换
> 状态：**DRAFT，等待产品负责人确认；真实库切换执行前还需单独确认**
> 依据：`ai-dev-gate2.0架构.md`（4、13、15 章）、Phase 1~4 契约、2026-11-25 产品负责人 Phase 5 指示
> 数据安全：真实库 `~/.ai-casebook` 在本阶段只读；迁移只在 staging/临时副本进行；**不执行真实库切换、不接 hook、不同步云端、不删任何旧文件**。
>
> **本阶段硬要求：**
> 1. 迁移必须逐文件正文哈希零改动。
> 2. 16 条 D 分类判定规则具体、可复核。
> 3. 切换前后各有 manifest 与 `check_all` 双基线。
> 4. 切换失败回滚路径明确。
> 5. 真实库切换执行前单独经产品负责人确认；Phase 5 期间遵循度观察并行累积（元任务与编码任务分开统计）。
>
> **已确认补充（冻结）：**
> 1. 真实库与测试库编号独立；文档引用编号必须注明所属库；现有 C-032~C-036 均指测试库。
> 2. 31 条 C 迁移后 `updated_at` 统一为迁移时间且全部相同；C worksheet 逐条标注 `updated_at=migration_time`。
> 3. P5-6 写死对账恒等式：C=42（31 旧 + 11 新候选）、D 归档 16、索引行=42、_drafts 剩 0；复核后变化需重算并说明。
> 4. 切换二次确认先做三项人工检查：肉眼抽查 3~5 条 C 迁移后全文、核对 16 行 D 分类、验证 legacy 备份完整性；三项通过后才批准切换。

---

## 0. 决策摘要（待确认）

| 决策项 | 本契约选择 | 理由 | 影响 |
|---|---|---|---|
| 迁移方式 | 只读复制真实库到 staging；在 staging 迁移；真实库不动 | 防误写；可反复演练 | 真实库切换前仍保持 legacy |
| 正文零改动 | C 文件只替换元数据块，正文/标题/变体字节不变；D→C 只改标题/元数据，正文段字节不变 | 用户硬要求；避免迁移改写历史 | 迁移脚本必须字节级保留，不可用会重排空行的通用插入函数 |
| C 元数据 | 补 v2 元数据；状态默认 provisional；source/scope 按证据；created_at 有明确回退规则 | 31 条旧 C 只有 `家族`，无日期/状态 | 不伪造可信度；回退值在 worksheet 标注 |
| D 分类 | `new_case` / `link_archive` / `archive_only` / `blocked` 四类；同根因不合并进旧 C | 合并会改旧 C 正文/变体，违反零改动 | 同根因 D 只归档并记录 related；后续合并另批确认 |
| D 归档 | 移到 `archive/drafts/`，文件原样保留，不删除 | 保留历史证据 | `_drafts/README` 更新为指向归档 |
| 编号 | 新 C 从 staging 当前最大 C 编号 +1；D 编号不复用、不改名；真实库与测试库编号独立 | 保持历史引用；避免跨库误读 | 真实库 staging 新 C 从 C-032 起（以实际最大值为准）；文档引用必须注明所属库；现有 C-032~C-036 均指测试库 |
| 切换 | 备份真实库 → 原子换入 staging → 双基线复核；失败回滚 | 明确回滚路径 | 不换路径、不改默认路径；切换需二次确认 |
| 前置基线 | legacy 库新增 `check_all --baseline legacy`；当前 `check_all --integration` 在 legacy 上会因 v2 重建退出 1 | 实测发现；不能拿会红的基线做验收 | 实现前必须先补 legacy 基线模式 |
| cloud/hook | 不触碰云同步、真实库 hook 继续挂起 | Phase 3/4 冻结边界 | 切换后不同步、不启用 hook |
| 安装副本 | 继续执行 Phase 4 硬验收：变更后备份→同步→零漂移 | Phase 4 验收要求 | 契约/脚本变更都要同步安装副本 |
| 遵循度 | 继续累积；编码任务与元任务分开统计；不作门禁 | Phase 4 要求 | Phase 5 报告单列“真实遵循度”；本阶段元任务不计入代表样本 |

---

## 1. 现状（2026-11-25 只读盘点）

| 项 | 真实库 `~/.ai-casebook` | 测试库 `~/.ai-casebook-test` |
|---|---|---|
| C 数量 | 31（C-001~C-031） | 36（31 条旧 C + 5 条测试 C） |
| D 数量 | 16（D-005~D-020） | 16（同一批副本） |
| 索引 | legacy 家族分区（标题写 v2，但无 scope/status 列） | v2 扁平表 |
| C 元数据 | 仅 `> 家族：...`；**31 条均无创建日期/状态** | 旧 C 同真实库；测试 C 为 v2 |
| D 元数据 | D-005~D-015 多为 `家族`；D-016~D-020 有 `创建日期`/`状态：草稿`；D-016 命中 1 | 同真实库 |
| legacy 检查 | `check_casebook --mode legacy` 退出 0 | — |
| 集成基线 | `check_all --integration --casebook ~/.ai-casebook` **退出 1**：`--index-rebuild-check 需要 v2 索引` | 退出 0（v2） |
| 真实库 manifest | 93 文件 / 393,625 字节 / 摘要 `0fe1c61c…`（Phase 3 记录，本次只读盘点未改） | 100 文件 / 414,468 字节 / 摘要 `4cddba7a…` |

结论：

- 真实库是 legacy，不能直接套用 v2 的 `--index-rebuild-check`。Phase 5 必须先补 **legacy 基线模式**，否则“切换前 check_all”不可能全绿。
- 31 条旧 C 没有日期/状态字段；迁移必须定义回退，不得伪造“已验证”。
- D-005~D-020 共 16 条；分类工作表见 `docs/design/phase5-d-classification.md`（候选方向，非最终裁决）。

---

## 2. 正文哈希零改动（硬门禁）

### 2.1 哈希定义

| 哈希 | 对象 | 用途 | 要求 |
|---|---|---|---|
| `C_file_no_meta_hash` | 文件 UTF-8 字节，去掉元数据块（title 后连续 `>` 行），保留标题/空行/正文/变体与原始换行 | 31 条旧 C 迁移前后 | **必须完全相等** |
| `D_body_sections_hash` | 文件 UTF-8 字节，去掉标题行与元数据块，保留其余正文段/变体与原始换行 | D→新 C | D 与新 C **必须完全相等**（标题/编号可变） |
| `D_archive_hash` | D 文件完整字节 | D 归档前后 | **必须完全相等** |
| `C_full_hash` | C 文件完整字节 | 迁移前后差异审计 | 只允许元数据块变化；用于报告 diff 摘要 |

- “元数据块”指 title 后连续的 `>` 行（可隔一个空行）；不包含正文中的 `>` 引用。
- 保留原始换行（LF/CRLF）与空行；**不允许**在迁移时统一换行、重排空行、去尾随空格或重写正文。
- 迁移脚本必须用字节级替换元数据块；不得使用会重排空行/换行的通用 `insert_metadata` 作为最终写入路径。
- 每个文件输出一条记录：ID、before 哈希、after 哈希、是否相等、字节数、元数据字段变化摘要。31 条 C 与所有 D→新 C 的表格进入 Phase 5 报告。

### 2.2 允许的变化

- 仅允许：在 title 后插入/替换 v2 元数据块；C 的标题不变。
- 禁止：改标题、改信号/事故/根因/红线/检查/迁移判据/操作知识、改 `*变体*` 内容、重排正文、补写“迁移说明”到正文。
- 若某文件无法在不动正文的前提下完成迁移 → 该文件保持 legacy，报告中标注，不强行转换；不得以“只改一点点”为由破例。

---

## 3. 旧 C 迁移（31 条）

### 3.1 元数据规则

| 字段 | 规则 |
|---|---|
| `schema` | `2` |
| `id` / `name` | 沿用标题与文件名；不改名 |
| `scope` | 依赖具体项目目录/私有工具/项目约定 → `project` + 项目短名；否则 `global`；不确定 → `global` 并在 worksheet 标注待复核 |
| `status` | 默认 `provisional`；仅当有真实执行/复现证据且检查可机械执行时，才可由产品负责人确认 `verified`；不得批量 verified |
| `confidence` | 默认 `low`；有明确证据可 `medium`；`verified` 必须 `medium`/`high` |
| `source` | 按正文证据推断：用户纠正/自我发现/执行失败/成功方法/复盘；无法判断 → `task_retrospective`，worksheet 标注 `source_inferred` |
| `created_at` | ① `创建日期`（31 条 C 均无）；② 正文中最早明确日期（如 `**事故**（YYYY-MM-DD）` 或变体日期）；③ 无任何日期 → 迁移日期，worksheet 标注 `created_at_fallback=migration_date`；不写入正文 |
| `updated_at` | 迁移执行时间；31 条 C **统一为同一个迁移时间**；C worksheet 逐条标注 `updated_at=migration_time`。与 Phase 1“不伪造 updated_at”自洽：这是本次真实迁移操作时间，不是编造的历史更新时间 |
| `hit_count` | 旧 `命中次数` 有则沿用；无则 0；不猜 |
| `tags` | 2~5 个来自正文的关键词；不写项目内部编号/日期 |
| `related` | 从旧 `参见` 或正文识别有效 C-/D- 编号；目标缺失时 WARN，不阻断；正文不改 |
| `playbook` | `**操作知识**` 指向存在的手册时写入相对路径；否则 null |
| `family` | 沿用旧 `家族`，仅作元数据；v2 索引不分区 |

- 31 条 C 的逐条 scope/status/confidence/source/created_at 由 AI 填 **C 迁移工作表**（迁移实施时生成，产品负责人复核），脚本只校验枚举与证据字段，不做语义判断。
- 任何 `verified` 必须有 worksheet 证据行（真实执行/复现/用户确认），否则脚本拒绝。

### 3.1a 长红线迁移例外（实施发现，待 staging 复核确认）

- 旧 C/D 的原文红线超过 30 字时，“正文零改动”禁止改写红线；迁移元数据增加 `legacy_redline：true`。
- checker/model 对该标记只 WARN、不报错；`update`/`status` 保留该字段；新写案例（`create`）不生成该字段，仍按 ≤30 严格校验。
- 当前 staging：23 条旧 C + 真实 staging C-032/C-035/C-036/C-037 使用该标记；未改动任何红线原文。
- 若产品负责人不接受该例外，只能选择“改写红线”或“保持 legacy”，两者都与正文零改动/updated_at 补充冲突；需另行裁决后重建 staging。

### 3.2 迁移步骤（staging）

1. 只读复制真实库到 staging（临时目录/独立路径）；不修改真实库。
2. 对 31 条 C：字节级替换元数据块；计算 `C_file_no_meta_hash` 前后；不等即失败并保留原文件。
3. 按 worksheet 校验 status/confidence/source/scope；`verified` 缺证据 → 拒绝该文件迁移。
4. D 分类与归档（第 4 节）。
5. 重建 v2 索引（`rebuild-index --write --migrate-history`），更新 `Rules_Structure.md`（旧 Rules 归档到 `archive/Rules_Structure-legacy.md`），更新 `_drafts/README` 指向归档。
6. 运行 v2 `check_casebook --mode strict/auto`、`check_all --integration --casebook <staging>`。
7. 输出 manifest、逐文件哈希表、D 分类表、索引对账。

---

## 4. 16 条 D 分类规则

> 逐条工作表：`docs/design/phase5-d-classification.md`（16 行；候选方向需逐文件复核）。

### 4.1 证据分级

| 级别 | 含义 |
|---|---|
| E1 | 真实执行输出/用户确认/可复现实验，能支撑根因与红线 |
| E2 | 单次观察或部分证据；能说明现象，但复现不足 |
| E3 | 读码推断/猜测/无执行证据 |

### 4.2 判定顺序

1. **隐私闸**：`privacy_filter` BLOCK → `blocked`；不迁移内容、不改正文；D 留在隔离区，产品负责人决定。
2. **可成案**：正文能填出信号/事故/根因/红线；填不出 → `archive_only`。
3. **价值闸**：至少满足一条可复用标准（避免重复错误/缩短排查/改善决策/形成方法/揭示隐藏约束/修正旧知识/可迁移）；不满足 → `archive_only`。
4. **查重**：与现有 C 或另一条 D 比对根因（不是现象文字）：
   - 同根因 → `link_archive`：D 归档，记录 `related C-xxx`/主 D；**不改旧 C 正文/变体**；证据保留在归档 D。
   - 现象相似但根因不同 → `new_case`，并 `related` 相似项。
5. **新建**：满足 E1/E2（E3 仅限“推断冒充实测”这类元教训，且证据来自可复核的流程事实）→ `new_case`：
   - 新 C 状态默认 `provisional`；`confidence` 按证据 low/medium；E1 + 可复现检查可提议 `verified`，由产品负责人确认；不得自动 verified。
   - `source` 按证据推断；`created_at` 优先 `创建日期`/最早正文日期，否则迁移日期回退标注。
   - 新 C 正文段哈希必须等于 D 正文段哈希；标题/编号可新。
6. **D-D 重复**：选一条主 D；其余 `link_archive`；主 D 再走上述规则。
7. **归档**：`archive/drafts/<D-id>_<safe-name>.md`，D 原字节不变；`_drafts/README` 更新为“已归档 N 条，见 archive/drafts/”。不删除任何 D。
8. **blocked**：敏感/来源不明且无法安全抽象 → 不建 C、不归档到普通 archive；保留在 `_drafts/` 的隔离清单，等待人工。

### 4.3 动作枚举

| 动作 | 是否新建 C | 是否改旧 C | D 处理 | 允许条件 |
|---|---|---|---|---|
| `new_case` | 是（新编号） | 否 | 归档 | 有根因/红线 + 价值 + 无同根 C；E3 仅元教训 |
| `link_archive` | 否 | 否 | 归档，记录 related | 同根因 C/D；不改旧正文 |
| `archive_only` | 否 | 否 | 归档 | 无价值/无法成案/过期/纯猜测 |
| `blocked` | 否 | 否 | 隔离 | 隐私 BLOCK/来源不明 |

- **同根因不合并进旧 C**：这是本契约与架构“合并为变体”的差异；原因是用户要求正文零改动。后续如确需合并，另批确认，且只允许追加变体、不改受保护正文。
- 16 条 D 候选方向见工作表；候选不等于裁决，最终动作由逐文件证据复核后填写并由产品负责人确认。

---

## 5. 切换方案与双基线

### 5.1 基线与工具

- 新增 `scripts/casebook_manifest.py --casebook <path> --json`：文件数/字节数/总摘要 + 逐文件 SHA-256；只读。
- **前置 legacy 基线**：当前 `check_all --integration --casebook ~/.ai-casebook` 因 `--index-rebuild-check 需要 v2 索引` 退出 1；Phase 5 实现必须增加：
  - `python scripts/check_all.py --integration --casebook ~/.ai-casebook --baseline legacy` → 运行 core + `check_casebook --mode legacy` + manifest 核对，不要求 v2 重建，退出 0。
  - 该模式只读，不得 rebuild 真实库。
- **迁移后 v2 基线**：`check_all --integration --casebook <staging>` → 0；`check_all --integration --casebook ~/.ai-casebook`（切换后）→ 0。

### 5.2 切换前（真实库只读）

```text
casebook_manifest.py --casebook ~/.ai-casebook --json > pre-real.json
check_all.py --integration --casebook ~/.ai-casebook --baseline legacy  # 退出 0
check_casebook.py --casebook ~/.ai-casebook --mode legacy                 # 退出 0
```

- 记录 93 文件 / 393,625 字节 / 摘要 `0fe1c61c…`（以实际只读 manifest 为准）。
- 任何前置基线失败 → 不进入迁移。

### 5.3 迁移 staging 后

```text
casebook_manifest.py --casebook <staging> --json > staging.json
check_all.py --integration --casebook <staging>   # v2，退出 0
check_casebook.py --casebook <staging> --mode strict/auto
```

- 必附：31 条 C 的 `C_file_no_meta_hash` 前后表；D→新 C 的正文段哈希表；D 归档哈希表；D 分类 16 行；索引对账。
- staging manifest 成为切换后的期望基线；切换后真实库 manifest 必须与 staging 一致（排除路径/时间差异）。

### 5.4 切换执行（需二次确认）

1. 产品负责人审核 staging 的 manifest、双基线、body hash 表、D 分类表；**二次确认要求：肉眼抽查 3~5 条 C 迁移后全文、核对 16 行 D 分类、验证 legacy 备份完整性；三项全部通过后才批准切换。**
2. 获取切换锁；复核真实库 manifest 仍等于 pre-real.json；复核 staging manifest/check 仍通过。
3. 真实库整体备份到 `~/.ai-casebook-legacy-backup-<timestamp>`（含全部文件与目录权限；不删除）；写切换日志 `~/.ai-dev-gate/switch-journal.json`。
4. 原子换入：将真实库改名为备份（或备份后移走），将 staging 改名为 `~/.ai-casebook`；路径不变，不改默认配置。
5. 切换后运行：
   - `casebook_manifest.py --casebook ~/.ai-casebook --json > post-real.json`，与 staging.json 比对一致；
   - `check_all --integration --casebook ~/.ai-casebook`（v2）退出 0；
   - 抽样/全量 body hash 复核。
6. 全部通过 → 记录 `verified`；legacy 备份保留，删除需另行确认。
7. 失败 → 回滚（5.5）。

### 5.5 回滚路径

| 失败点 | 回滚动作 | 验证 |
|---|---|---|
| 切换前 manifest 不一致 | 不做任何改名；终止 | 真实库 / staging 均未变 |
| 备份失败 | 不换入；终止 | 真实库原样 |
| 换入前失败 | 把已移动的真实库移回；staging 保留 | pre-real manifest 一致 |
| 换入后 post-check 失败 | 把新真实库移回 staging-failed；把 legacy 备份移回 `~/.ai-casebook` | `check_all --baseline legacy` 退出 0；pre-real manifest 一致 |
| 进程中断 | 读切换日志状态：`prepared`→清理；`backed_up`→把备份移回；`swapped`→按 post-check 决定回滚或完成 | 日志状态明确，不出现两个真实路径 |

- 回滚不删除 staging/备份；失败证据保留。
- 任何回滚后必须重跑 legacy 前置基线，并在报告中记录。
- 切换脚本必须可重复执行恢复；不得出现“真实库缺失”或“两个库都叫真实库”的状态。

### 5.6 边界

- 不修改 `~/.ai-dev-gate/cloud.json`/`state.json`；不触发云同步；不访问远端。
- 不启用真实库 hook。
- 保持现有目录（`cases/`、`playbooks/`、`00_index.md`）；不做 global/projects 目录重构（另立阶段）。
- 旧 `Rules_Structure.md` 归档后替换为 v2 说明；playbooks 内容不改。
- 切换只在本机；多设备/远端协调不在本阶段。

---

## 6. 测试与验收（切换前）

| 测试 | 内容 | 通过标准 |
|---|---|---|
| P5-1 manifest | 对真实库只读 manifest + 副本 | 真实库不改；副本 manifest 一致 |
| P5-2 legacy 基线 | 真实库/副本 `check_all --baseline legacy` | 退出 0；真实库只读 |
| P5-3 C 正文零改动 | 31 条 C 在 staging 迁移前后 `C_file_no_meta_hash` | 31/31 相等；失败即中止 |
| P5-4 D 分类 | 16 行工作表；每行有证据、动作、目标、理由 | 16/16 有决定；无未分类；blocked 有隔离 |
| P5-5 D→C 哈希 | new_case 的 D 正文段 vs 新 C 正文段 | 全部相等；D 归档哈希不变 |
| P5-6 索引/规则 | staging v2 重建、对账、Rules 归档、_drafts README；**对账恒等式（写死）：C=42（31 旧 + 11 新候选）、D 归档 16、索引行=42、_drafts 剩 0** | check_casebook/check_all 退出 0；恒等式成立；若逐文件复核改变动作，必须重算并说明 |
| P5-7 切换演练 | 在临时副本上注入备份/换入/post-check 失败 | 每次回滚到 pre manifest；legacy 基线 0 |
| P5-8 中断恢复 | 在切换日志各状态模拟进程退出 | 可恢复/回滚；无半切换状态 |
| P5-9 隐私 | staging `privacy_filter` 扫描 | BLOCK 有隔离/人工决定记录；不自动改正文 |
| P5-10 安装副本 | Phase 4 硬验收 | 备份→同步→零漂移 |

- 以上测试只在真实库副本/staging/临时目录执行；**真实库切换不在这轮自动执行**。
- Phase 5 报告按四分类；真实库切换只有在产品负责人二次确认并执行后才可写“已切换”。

---

## 7. 遵循度观察（并行）

- 继续使用 `docs/test/real-adherence-log.md`；Phase 5 期间只追加真实编码任务样本，元任务与编码任务分开统计。
- 每条样本附证据；`query=0`/`B=0` 不设改善目标、不做承诺；记录缺口不惩罚；不作门禁。
- Phase 5 报告必须单列“真实遵循度”；本阶段开发/迁移元任务标为元任务，不计入代表编码样本，也不外推。
- 真实库 hook 继续挂起；等 3~5 次真实编码任务样本后由产品负责人凭数据决策。

---

## 8. 实施文件计划（确认后）

| 文件 | 变更 |
|---|---|
| `docs/design/phase5-migration-contract.md` | 本契约 |
| `docs/design/phase5-d-classification.md` | 16 条 D 分类工作表（候选方向） |
| `scripts/casebook_manifest.py` | 新增：确定性 manifest/逐文件哈希 |
| `scripts/migrate_casebook_v2.py` | 新增：staging 迁移、C 元数据、D 分类/归档、body hash、索引重建、校验 |
| `scripts/switch_casebook.py` | 新增：备份、原子换入、journal、post-check、回滚；需显式二次确认参数 |
| `scripts/check_all.py` | 新增 `--baseline legacy`（只读，不 v2 rebuild） |
| `scripts/check_casebook.py` / `casebook_model.py` | 仅按需补 legacy 基线输出；v2 新案例不放松；迁移长红线通过 `legacy_redline` 标记 WARN（3.1a，待确认） |
| `SKILL.md` / `references/startup-prompt.md` | 真实库在切换前 legacy 只读；切换后 v2；不自动切换 |
| `docs/test/phase5-test-report.md` | 实现后新增：四分类 + 真实遵循度 |

不改动：案件正文、旧 D 文件内容、真实库（切换前）、cloud/hook 配置、playbook 内容。

---

## 9. Phase 5 不做什么

- 不在本轮执行真实库切换；不在未确认前迁移真实库。
- 不修改任何案例正文/变体；不做 D→旧 C 合并；不删除 D/旧 C。
- 不做 global/projects 目录重构。
- 不接 hook、不改真实设置、不启用真实库 hook。
- 不触发云同步、不访问远端。
- 不把 staging 结果当作已切换；不把测试演练当真实切换证据。
- 不伪造 verified/created_at；缺失字段按回退规则并在 worksheet 标注。

---

## 10. 契约确认清单（请产品负责人确认）

1. 迁移只在 staging；真实库切换执行前单独确认；本轮不动真实库。
2. 31 条 C 正文/标题/变体零改动；D→新 C 正文段零改动；D 归档原字节不变。
3. C 元数据规则（created_at 回退、source 推断、status 默认 provisional）按 3.1。
4. 16 条 D 用四类动作；同根因只 `link_archive`，不改旧 C；D 归档不删除。
5. 切换前补 `check_all --baseline legacy`；切换前 legacy、迁移后 v2、切换后 v2 三组基线与 manifest。
6. 切换备份/原子换入/journal/回滚路径按 5.4~5.5；失败可恢复。
7. 隐私 BLOCK 有隔离/人工决定；不自动改正文。
8. 真实库 hook 继续挂起；cloud 不动。
9. 遵循度观察继续；元任务/编码任务分开；query=0/B=0 无目标无承诺；缺口不惩罚。
10. Phase 5 报告四分类 + 真实遵循度；安装副本 Phase 4 硬验收继续。

**契约状态：DRAFT。确认前不实施迁移/切换；真实库切换需二次单独确认。**
