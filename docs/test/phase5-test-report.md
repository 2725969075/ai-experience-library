# Phase 5 测试报告（staging 迁移与切换演练）

> 阶段：Phase 5
> 日期：2026-11-25
> 契约基线：`docs/design/phase5-migration-contract.md`（v1.0 + 3 处修正 + 3.1a 长红线迁移例外待确认）
> staging：`~/.ai-casebook-v2-staging-20261125-220213`
> 真实库：`~/.ai-casebook`，**未切换、未改写**；legacy 备份副本见 3.2
> 环境：Python 3.9.12 / Windows / Git Bash

---

## 一、结论摘要

- staging 迁移完成：**C=42（31 旧 + 11 新）、D 归档 16、索引行=42、_drafts=0**，P5-6 恒等式成立。
- 正文零改动：31 条旧 C `C_file_no_meta_hash` 31/31 相等；D→新 C 正文段 11/11 相等；D 归档 16/16 原字节一致；31 条 C 的 `updated_at` 全为同一迁移时间 `2026-11-25T22:00:00+08:00`。
- 切换前 legacy 基线：真实库 manifest 93 文件 / 393,625 字节 / `0fe1c61c…`；`check_all --baseline legacy` 退出 0；legacy 备份副本 manifest 一致。
- staging v2 `check_all` 退出 0；`check_casebook --mode strict/auto` 退出 0（长红线以 `legacy_redline` WARN）。
- 切换脚本演练 8 PASS（成功/失败回滚/中断恢复）；**真实库切换未执行**，等待产品负责人三项人工确认后二次批准。
- 发现并实现一个必要的迁移例外：长红线用 `legacy_redline=true` 保留原文、checker 只 WARN；需产品负责人 staging 复核确认。
- 真实库/测试库 manifest 未变；安装副本同步在报告后按 Phase 4 硬验收执行。

---

## 二、按四分类的测试结果

### 2.1 已真实执行并通过

| 测试 | 证据 |
|---|---|
| 真实库只读盘点 | 31 C / 16 D；C 无创建日期/状态；legacy 索引 |
| 前置 legacy 基线 | `check_all --integration --casebook ~/.ai-casebook --baseline legacy` 退出 0；`check_casebook --mode legacy` 退出 0 |
| 前置 manifest | 93 文件 / 393,625 字节 / `0fe1c61c11aa6323f5678a4bf6cbc0ad23c7618db83c6c4717a5d9c25d83b9e3` |
| legacy 备份副本 | `~/.ai-casebook-legacy-backup-20261125-220213`；manifest 与前置一致（93/0fe1c61c…） |
| C 正文零改动 | 31/31 `C_file_no_meta_hash` 前后相等 |
| D→新 C 正文段 | 11/11 `sections_hash` 相等 |
| D 归档 | 16/16 原字节 SHA-256 与真实库 D 文件一致 |
| C updated_at | 31 条全部等于 `2026-11-25T22:00:00+08:00` |
| P5-6 恒等式 | C=42、D 归档=16、索引行=42、_drafts=0，`ok=true` |
| staging v2 校验 | `check_casebook --mode strict` / `auto` 退出 0（长红线 WARN） |
| staging 集成基线 | `check_all --integration --casebook <staging>` 退出 0 |
| D 分类 | 最终 11 `new_case` / 5 `link_archive`；16 行均有证据、动作、目标/理由 |
| 切换脚本 selftest | 8 PASS：成功、post-check 失败回滚、backed_up 中断恢复 |
| 真实库未变 | manifest 仍 93 / 393,625 / `0fe1c61c…` |

### 2.2 已真实执行但失败/发现

| 问题 | 现象 | 处理 | 结果 |
|---|---|---|---|
| legacy 库无法用旧 check_all 集成命令 | `check_all --integration --casebook ~/.ai-casebook` 退出 1：`--index-rebuild-check 需要 v2 索引` | 新增 `check_all --baseline legacy`；只读、不 v2 rebuild | 前置 legacy 基线退出 0 |
| v2 红线 ≤30 与“正文零改动”冲突 | 23 条旧 C + staging C-032/035/036/037 红线 >30；改红线违反零改动，改 strict 又拒绝 | 新增迁移专用 `legacy_redline=true`；checker/model 只 WARN；update/status 保留；新写案例仍 ≤30 | staging strict/auto 退出 0；例外待产品负责人 staging 复核确认 |
| 31 条 C 无创建日期/状态/source | 旧文件只有 `家族`；v2 必填字段缺失 | created_at 用“正文最早日期 → 迁移日期”回退；source 用 `task_retrospective` 并标 `source_inferred`；status 保守 provisional/low | 31 条 C 工作表逐条记录 |
| 路径变量在 Git Bash→Python 间转换 | 首次 legacy 备份副本落到错误盘符路径 | 用 Python 绝对路径重建；删除刚生成的错误副本（非用户数据） | 正确备份 manifest 一致 |

说明：本轮未发现“应该改但改坏正文”的产品失败；上述为契约/环境发现，均已处理并待 staging 复核。

### 2.3 仅静态检查

- **真实库切换未执行**；切换脚本只在临时副本上演练。真实库仍是 legacy，Skills 仍按旧索引只读。
- 产品负责人的三项人工确认尚未进行：3~5 条 C 迁移后全文抽检、16 行 D 分类核对、legacy 备份完整性；审批文件未生成。
- 31 条 C 的 `source` 是 `task_retrospective` 推断值（`source_inferred=true`），`status` 均 provisional、`confidence` 低、`scope` 全局；不是逐条语义定稿，产品负责人抽检后可要求调整/重建 staging。
- `legacy_redline` 是本次实施发现的新元数据；其存在是为了同时满足“正文零改动”和 v2 校验，需产品负责人明确接受。
- 真实库 hook 仍挂起；云同步未触发；其他平台未验证。
- 安装副本同步在报告后执行；报告内的基线日志里安装副本 WARN 是同步前状态。

### 2.4 尚未测试

- 真实库切换执行（需二次确认）。
- 3~5 条 C 全文人工抽检、16 行 D 人工核对、legacy 备份人工确认。
- 真实切换失败后的回滚（只演练了临时副本）。
- 断电/内核崩溃级切换中断（只测进程级 backed_up 恢复）。
- 真实库 hook、真实远端、其他平台、真实编码任务遵循度样本。
- 31 条 C 的 source/scope 逐条语义复核（当前保守默认）。
- 安装副本最终零漂移（报告后执行）。

---

## 三、关键证据

### 3.1 staging 与恒等式

```text
staging: ~/.ai-casebook-v2-staging-20261125-220213
C=42 (31 旧 + 11 新) / D 归档=16 / 索引行=42 / _drafts=0
C 正文哈希 31/31 相等
D→新 C 正文段 11/11 相等
D 归档 16/16 原字节一致
C updated_at = 2026-11-25T22:00:00+08:00（31 条相同）
```

- 新 C 编号为**真实库 staging** C-032~C-042；测试库 C-032~C-036 是不同记录，文档已注明。
- C 工作表：`docs/design/phase5-c-classification.md`（31 行）。
- D 工作表：`docs/design/phase5-d-classification.md`（16 行，最终动作）。

### 3.2 基线与备份

```text
pre-real manifest: 93 files / 393,625 bytes / 0fe1c61c…
legacy backup: ~/.ai-casebook-legacy-backup-20261125-220213（manifest 一致）
pre-real legacy check_all: exit 0
staging v2 check_all: exit 0
```

- 真实库未写入；staging 是独立副本；安装副本同步在报告后执行。

### 3.3 切换脚本演练

```text
switch_casebook --selftest：8 PASS
- 成功切换：real manifest == staging，legacy backup manifest == pre，journal verified
- post-check 失败：回滚，real == pre，journal rolled_back
- backed_up 中断：recover 后 real == pre，legacy 校验 exit 0
```

- 真实切换未执行；审批门禁要求 `owner_confirmed=true`、3~5 条 C `full_text_ok`、16 行 D 核对、D 工作表哈希、pre/staging manifest、check_all 退出 0、legacy 备份路径/摘要。
- 用户的二次确认三项：C 全文抽检、16 行 D、legacy 备份完整性；审批文件目前未生成。

### 3.4 真实遵循度（单列，不作门禁）

原始记录：`docs/test/real-adherence-log.md`。

| 样本 | 类型 | query | A | B | 证据 |
|---|---|---|---|---|---|
| 安装副本同步 | 运维/开发元任务 | 0 | 1 | 1 | 证据 1 |
| Phase 4 hook/E2E | 运维/开发元任务 | 0 | 0 | 1 | 证据 2（无 A 事件） |
| Phase 5 staging 迁移 | 运维/开发元任务 | 0 | 1 | 1 | 证据 3 |

- n=3；全部为运维/开发元任务；**无代表性编码任务样本**。
- query 0/3（真实缺口，不设改善目标、不做承诺）；A 原始 2/3（第 2 条无事件，适用 2/2）；B 3/3。
- 防美化：每条样本附证据；记录缺口不惩罚；不得回改历史行；不作门禁，不外推总体遵循度。
- 真实库 hook 仍挂起；尚无 3~5 次真实编码任务样本。

---

## 四、Phase 5 补充与实施结果

| 补充 | 结果 |
|---|---|
| 编号归属注记 | 契约/工作表已注明真实库与测试库独立；C-032~C-042 为真实 staging，测试库 C-032~C-036 不同 |
| C updated_at 统一 | 31 条 C 全为 `2026-11-25T22:00:00+08:00`；C 工作表逐行显示 |
| P5-6 恒等式 | 42/16/42/0 成立；未发生需要重算的变化 |
| 切换前 legacy 基线 | 新增 `--baseline legacy`，退出 0；真实库只读 |
| 长红线迁移例外 | 23 旧 C + 4 staging 新 C 标记 `legacy_redline`；checker WARN；待确认 |

---

## 五、变更与回滚

### 新增

- `scripts/casebook_manifest.py`、`scripts/migrate_casebook_v2.py`、`scripts/switch_casebook.py`
- `docs/design/phase5-c-classification.md`、`docs/design/phase5-d-decisions.json`
- `docs/test/phase5-test-report.md`
- staging 数据：`~/.ai-casebook-v2-staging-20261125-220213`（仓库外）

### 修改

- `scripts/casebook_model.py`：`legacy_redline` 解析/保留/WARN（迁移例外）
- `scripts/check_all.py`：`--baseline legacy`
- `docs/design/phase5-migration-contract.md`：3 处补充 + 3.1a
- `docs/design/phase5-d-classification.md`：逐文件复核后的最终动作
- `SKILL.md` / `references/startup-prompt.md`：真实库切换前 legacy 只读；staging 不等于已切换
- `docs/test/real-adherence-log.md`：第 3 条元任务样本

### 未修改

- 真实库案例正文/索引、测试库、云端配置/远端、真实 hook 设置/真实库 hook。
- 真实库切换未执行；legacy 备份副本和 staging 均为独立副本。

### 回滚

- staging/备份可整体删除；真实库未变，无需回滚。
- 若拒绝 `legacy_redline` 例外，需重新裁决并重建 staging；当前真实库不受影响。
- 切换脚本的 journal/回滚演练在临时副本完成；真实切换前可反复演练。

---

## 六、停止声明

Phase 5 staging 交付完成，真实库未切换。

- 等待产品负责人：3~5 条 C 迁移后全文抽检、16 行 D 分类核对、legacy 备份完整性确认；三项通过后进入切换审批，再单独批准真实切换。
- 长红线 `legacy_redline` 例外需在 staging 复核时一并确认。
- 真实库 hook 继续挂起；云同步未触发；安装副本在报告后按 Phase 4 硬验收同步。
