# Phase 1 测试报告（最小记忆闭环）

> 阶段：Phase 1
> 日期：2026-11-25
> 测试库：`~/.ai-casebook-test`（真实库 `~/.ai-casebook` 的只读副本）
> 真实库：`~/.ai-casebook`，**未修改**
> 环境：Python 3.9.12 / Windows / Git Bash

---

## 一、结论摘要

Phase 1 最小闭环已在真实文件系统上跑通：

- 写入案例 → 索引立即更新 → 新进程检索召回 → 追加证据 → 更新原案例（不重复创建）。
- 30 字红线按“去首尾空白后的完整字符串长度（含空格标点）”计数，报错包含实际长度。
- legacy C-/D- 拒绝 `update`；只有 v2 C- 支持 update/status。
- `related` 缺失输出 `WARN: <id> related -> <target> not found`，退出码不变。
- 测试库 `check_all --integration` 全绿；真实库哈希前后一致。

---

## 二、按四分类的测试结果

### 2.1 已真实执行并通过

| 测试 | 证据 |
|---|---|
| `check_all.py`（core） | 退出码 0；10 项离线检查全绿 |
| `check_all.py --integration --casebook ~/.ai-casebook-test` | 退出码 0；测试库索引可重建、trigger_hint 自测、安装漂移只读报告 |
| `check_casebook.py --selftest` | 7/7 PASS |
| `manage_casebook.py --selftest` | 12/12 PASS（create/update/status/rebuild/legacy 拒绝/事务回滚） |
| `search_memory.py --selftest` | 10/10 PASS（全文/过滤/阈值/inactive/项目隔离/无关 query） |
| `migrate_casebook_ascii.py --selftest` | 10/10 PASS（迁移/引用重写/叠名中止） |
| `cloud_casebook.py --selftest` | 50/50 PASS（仅临时裸仓库） |
| `trigger_hint.py --selftest` | 6/6 PASS |
| `check_skill.py` | 退出码 0；SKILL 结构/触发元数据/密钥/绝对路径检查全绿 |
| 真空库 v2 种子 | `init_casebook.py` + `check_casebook --mode strict` 退出码 0 |
| 测试 A：写入与索引 | `create` 生成 C-032，元数据完整，索引立即出现，`search_memory` 命中 |
| 测试 A：事务回滚 | 在损坏副本上 create 触发校验失败，退出 1；索引哈希不变、案例数 33→33、无残留新文件 |
| 测试 B：召回基准 | 见 3.2；C-001/C-014/C-008 命中，无关 query 候选为空，候选 ≤5 |
| 测试 B：inactive | C-033 archived 默认不返回；`--include-inactive` 返回 |
| 测试 C：跨进程闭环 | 新进程检索命中原案例；`update` 后 hit_count 0→2、updated_at 变化、受保护段落哈希不变、变体追加、无重复文件 |
| 测试 D：legacy 兼容 | `check_casebook --mode legacy` 退出 0；31 条 C- 正文哈希全部不变；33 条索引 ID/路径完整；`archive/ledger-history.md` 存在且索引无健康行 |
| related WARN | `create --related C-999` 退出 0，输出 `WARN: C-001 related -> C-999 not found` |
| 红线实际长度 | 31 字红线 `create` 退出 1，输出含 `红线实际长度=31`；无残留案例 |
| 真实库保护 | 真实库 manifest 前后一致（`080548ab...`，93 文件，393,625 字节） |

### 2.2 已真实执行但失败（开发过程中发现，已修复并复跑通过）

| 问题 | 现象 | 处理 | 复跑 |
|---|---|---|---|
| manage 自测错误预期 | 测试把 `verified -> archived` 当作非法迁移，实际契约允许 | 改测试为验证 `verified -> provisional` 非法；归档迁移保持允许 | 12/12 PASS |
| 编号被正文引用推高 | `related C-999` 使 `next_c_id` 扫正文，新案例变成 C-1000 | 编号只扫 C 文件名/索引/归档/转正链，不扫正文任意引用 | 新库 `related C-999` 仍分配 C-001 |
| 变体双日期 | note 自带日期时追加变体出现 `date：date：...` | update 去掉 note 前置日期，由脚本写日期 | 干净变体通过 |
| quiet 模式吞 WARN | `create --quiet` 不显示 checker 的 related WARN | quiet 模式保留 `WARN:` 行输出 | WARN 可见、退出 0 |
| checker 自测解包错误 | 一处 `run_checks` 三元返回被按二元解包 | 修正测试调用 | 7/7 PASS |
| search 自测参数错误 | `--selftest` 仍要求 `--casebook` | 改为 selftest 不要求 casebook | 10/10 PASS |

### 2.3 仅静态检查

- 真实库 Phase 5 迁移未执行；只做了 legacy 只读校验与测试库副本迁移。
- 云端同步逻辑未改；只运行云端临时裸仓库自测，未访问真实远端。
- hook/`settings.json`/`AGENTS.md` 未接线；`trigger_hint` 只跑自测。
- 项目作用域过滤只在 `search_memory --selftest` 中验证；未在真实多项目库上验证。
- POSIX 文件锁分支未在本机实测（Windows 分支已跑）。
- 并发写压力未做；只有锁/重读代码路径与单进程测试。

### 2.4 尚未测试

- 真实库 31 C + 16 D 的正式 Phase 5 迁移（本次只复制测试库并重建索引）。
- 真实云端恢复迁移后的 v2 布局（未访问真实远端）。
- 多设备/多进程并发写与冲突副本（Phase 3）。
- 1000 条案例规模的检索性能与上下文经济性（当前 33 条）。
- 真实 Qoder 新聊天会话中模型是否主动调用 `search_memory`、是否实际使用召回经验（观察项，非门禁；本次只做了新 CLI 进程级召回）。
- 安装副本同步：`check_skill --installed` 返回 1，安装副本仍为旧版；按授权边界未覆盖，集成层只报告 WARN。
- `stop_gate.py`/`check_report_sediment.py` 的真实 hook 接线（冻结决策：Phase 1 不接线）。

---

## 三、关键测试细节

### 3.1 测试 A：写入与索引

命令（测试库）：

```bash
python scripts/manage_casebook.py create \
  --casebook ~/.ai-casebook-test \
  --source <合成案例正文> \
  --origin execution_failure \
  --scope global \
  --confidence low \
  --family "§T Phase1测试" \
  --dedup-checked
```

实际结果：

```text
CREATED C-032 status=provisional hit_count=0 index=updated path=cases/C-032_阶段性验证口径漂移.md
```

案例元数据包含 `schema/id/name/scope/project/status/confidence/source/created_at/updated_at/hit_count/tags/related/playbook`；索引 v2 行立即出现，`对账行 32 = 32`，转正链保留旧 D→C。

事务回滚测试：

- 复制测试库到 `~/.ai-casebook-rollback`。
- 把 `C-001` 标题改为 `C-999`，使 checker 报“正文编号与文件名不一致”。
- 运行 create；退出 1；索引 SHA-256 前后一致；`C-*.md` 数 33→33；没有“回滚验证形状”文件。

### 3.2 测试 B：召回基准

测试库重建 v2 索引后（31 条 legacy C 默认 provisional/global + C-032），实际输出：

| query | candidates |
|---|---|
| 环境检测假阳性 | C-001, C-003 |
| 构建产物旧 | C-014 |
| 退出码 | C-008, C-001 |
| 今天天气 | 空 |

- 候选数均 ≤5。
- `--threshold 1` 时进入 filtered 模式，`entries=[]`，`candidates` 仍 ≤5。
- C-033 归档后默认查询为空；`--include-inactive` 返回 C-033。
- 小索引模式下 `entries` 返回全部 active 精简行，`candidates` 才是 query 打分候选；无关 query 的 candidates 为空，entries 仍可供模型语义筛选。

### 3.3 测试 C：跨进程闭环

1. 进程 1 `create` C-032；进程 2（新的 CLI 进程）`search_memory --query "阶段性验证口径漂移"` → C-032 命中。
2. 记录更新前：`hit_count=0`、`updated_at=2026-11-25T19:06:37.860935+08:00`、受保护段落哈希 `215041df0e...`。
3. 进程 3 `update C-032 --note "续作复核发现分母口径仍不一致，追加第二条同类证据"`。
4. 更新后：`hit_count=2`、`updated_at=2026-11-25T19:15:33.172375+08:00`、受保护段落哈希仍为 `215041df0e...`，变体追加，`C-032` 文件仍只有一个。
5. 再开新 CLI 进程检索，仍返回 C-032，未创建重复案例。

说明：这里的“新会话”是新的 CLI 进程，不是新的 Qoder 聊天会话。真实聊天会话中模型是否主动调用 `search_memory` 属于观察项，本次未验证，不作为通过标准。

### 3.4 测试 D：历史兼容

- 复制真实库到 `~/.ai-casebook-legacy`，`check_casebook --mode legacy` 退出 0。
- 测试库重建 v2 索引后：
  - 33 行索引（31 个 legacy C + C-032 + C-033）；C-001~C-031 全部存在；详情路径全部有效。
  - 31 个 C- 文件与真实库逐文件 SHA-256 相同；正文零改动。
  - `archive/ledger-history.md` 存在；v2 索引无健康行、无“此前”历史链。
  - legacy 案例可被 `--mode auto` 读取；超长红线只 WARN；`**事故**（日期）` 标签解析通过。
- `check_casebook --mode legacy` 对真实库/副本只读运行，均不改文件。

### 3.5 测试 E：check 分层

```text
python scripts/check_all.py
→ CORE_FINAL_EXIT=0

python scripts/check_all.py --integration --casebook ~/.ai-casebook-test
→ FINAL_INTEGRATION_EXIT=0
```

- `check_core` 不跑 `stop_gate`/`check_report_sediment`。
- 集成层 `check_casebook --mode auto --index-rebuild-check` 通过；`trigger_hint` 6/6；安装副本漂移 READ ONLY 报告，默认 WARN，不阻塞。
- `check_skill --installed` 本身返回 1（安装副本仍是旧版）；这是未授权同步导致，不是源包缺陷。

---

## 四、契约三处修正的落地

1. **红线 30 字口径**
   - 实现：`len(redline.strip())`（Unicode 字符数，含空格标点），严格模式报错格式包含实际长度。
   - 实测：31 字红线输出 `红线实际长度=31（要求≤30，去首尾空白后含空格标点）`，创建失败且无残留。
   - legacy：超长只 WARN，不截断；例如 C-001 length=55 仅告警。

2. **legacy C-/D- 一律拒绝 update**
   - 实现：`update_case` 先检查 `case["v2"]`；legacy 直接抛 `legacy C-/D- 在 Phase 1 拒绝 update；Phase 5 后开放`。
   - 实测：manage 自测对 legacy C-002 调 update 被拒绝；真实/测试旧草稿未执行 update。
   - v2 C- 的 update 正常：追加变体、hit_count+1、updated_at 更新，受保护正文不变。

3. **related 缺失 WARN**
   - 实现：checker 对所有案例的 `related` 逐项检查；缺失输出 `WARN: <id> related -> <target> not found`，不增加 errors，退出码不变。
   - 实测：`create --related C-999` 退出 0 并显示 `WARN: C-001 related -> C-999 not found`；`check_casebook` 同样 WARN、退出 0。

---

## 五、变更文件清单

### 新增

- `scripts/casebook_model.py`：v2/legacy 解析、校验、索引渲染、检索打分共享层。
- `scripts/search_memory.py`：Hybrid 检索 CLI。
- `docs/design/phase1-data-contract.md`：Phase 1 数据契约（已含产品负责人三处修正）。
- `docs/test/phase1-test-report.md`：本报告。

### 修改

- `scripts/manage_casebook.py`：v2 create/update/status/list/rebuild-index；锁、重读、事务；legacy update/status 拒绝；编号扫描修正；note 日期归一化。
- `scripts/check_casebook.py`：v2/legacy/auto、索引重建校验、related WARN、红线实际长度、函数化入口。
- `scripts/check_all.py`：core/integration 两层；不再默认跑 stop/report。
- `scripts/init_casebook.py`：v2 种子、archive/config、`--force` 先备份。
- `scripts/check_skill.py`：REQUIRED 加入 `casebook_model.py`、`search_memory.py`。
- `scripts/cloud_casebook.py`：仅移除已不存在的“manage 自动云备份”自测块；同步逻辑未改。
- `scripts/migrate_casebook_ascii.py`：自测改为独立 legacy fixture；迁移逻辑保留。
- `scripts/wire_install.py`：AGENTS.md 命令块改为 v2（search/create/update/status）；hook 仍可选且 Phase 1 不接线。
- `assets/casebook_seed/00_index.md`：v2 空索引。
- `assets/casebook_seed/Rules_Structure.md`：v2 结构/命令/状态说明。
- `assets/incident_ledger_template.md`、`references/examples.md`：标注 legacy。
- `references/protocol-v3.4.md`：Phase 1 v2 覆盖声明；3.4/3.5/3.6 标注 legacy；云自动备份口径更新。
- `references/startup-prompt.md`：查库改 search_memory；沉淀改 create/update/status。
- `SKILL.md`：开工查库改 `search_memory.py`；案例库用法/命令/收尾改为 v2；完成三节改可选。
- `README.md`、`CONTRIBUTING.md`：命令、验证、目录树与 v2 说明同步。

### 未修改

- `scripts/stop_gate.py`、`scripts/check_report_sediment.py`：保留文件，不接线，不进 check_all 默认。
- `scripts/trigger_hint.py`、`scripts/check_forbidden_patterns.py`：未改业务逻辑。
- `cloud_casebook.py` 的备份/恢复/冲突/配置逻辑未改。
- 真实库 `~/.ai-casebook`：零写入。

### 删除

- 无仓库文件删除。旧版脚本在重写前移到 `/tmp` 保存，仓库内只体现修改/新增。

---

## 六、回滚说明

1. **源码**：所有改动未提交；可用 `git diff` 审查，`git checkout -- <file>` 或 `git revert` 回退。新增 `casebook_model.py`/`search_memory.py` 可直接移除；旧脚本内容在 Git HEAD 与 `/tmp` 备份中。
2. **种子**：`assets/casebook_seed/00_index.md`、`Rules_Structure.md` 可用 `git checkout` 回退；旧内容在 `/tmp/casebook_seed_*_v1.md`。
3. **测试库**：`~/.ai-casebook-test` 是可丢弃副本；含 C-032/C-033 测试案例、archive、索引备份。删除不影响真实库。
4. **真实库**：未修改；manifest 前后一致（`080548ab...`，93 文件）。若后续 Phase 5 迁移，应按契约先备份整目录 + 云端 commit，再迁移。
5. **云端**：未访问真实远端；`~/.ai-dev-gate/cloud.json`/`state.json` 未改。回滚不涉及远端。
6. **安装副本**：未同步；`check_skill --installed` 漂移是预期的。同步需产品负责人明确授权，且应排除 `.git`/`__pycache__`。

---

## 七、观察项（非门禁）

- 本次未在全新 Qoder 聊天会话中观察模型是否主动调用 `search_memory`；只验证了新 CLI 进程的召回归档。不能据此宣称“自动触发已生效”。
- 小索引模式 `entries` 会返回全部 active 精简行，当前 33 行输出较大；AI 可用 `candidates` 或改为 filtered 阈值。这是契约设计，不是失败。
- 测试库中仍保留 31 条 legacy C 与 16 条旧 D；它们可被 legacy/auto 读取，但未分类。Phase 5 才做正式迁移。
- 安装副本仍为旧版，集成层会持续 WARN 直到授权同步。

---

## 八、停止声明

Phase 1 交付完成：数据契约、脚本改造、A-E 测试与四分类报告已提交。

- 未进入 Phase 2（事件驱动记忆/轻量反思）。
- 未安装 hook、未改云同步、未迁移真实库、未分类旧草稿。
- 等待产品负责人验收；验收前不继续增强功能。
