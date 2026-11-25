# Phase 2 测试报告（A/B 反思与事件捕获）

> 阶段：Phase 2
> 日期：2026-11-25
> 契约基线：`docs/design/phase2-reflection-contract.md` v1.0（含产品负责人 3 处修正）
> 测试库：`~/.ai-casebook-test`（Phase 1 只读副本 + 本次测试案例）
> 真实库：`~/.ai-casebook`，**零写入**
> 环境：Python 3.9.12 / Windows / Git Bash
> 范围：测试 F/G/H、`check_core`、隐私过滤器、SKILL/startup 指令；不接 hook、不动云同步、不迁移真实库、不分类旧草稿

---

## 一、结论摘要

- Phase 2 的 A/B 记忆行为已在真实测试库跑通：F 创建 C-034、F2 创建 C-035、H 干净重试创建 C-036；G 对 C-034 追加同类证据，hit_count 0→1，未产生重复案例。
- 测试 F 步骤 3 的“无价值零写入”按三项分别验证：案例文件数、`00_index.md` SHA-256、整库文件清单哈希；前后完全一致。
- 测试 H 的掩码输出全程无完整值回显：草稿拦截 7 处规则命中、字段注入拦截、update note 拦截；所有断言均通过，敏感内容零写入。
- `check_core` 退出 0；`check_integration` 退出 0；真实库 manifest 前后一致（93 文件 / 393,625 字节 / 摘要 `0fe1c61c…`）。
- 发现并热修 1 个 Phase 1 遗留缺陷：`search_memory` 按编号精确检索返回空；按形状名检索正常。已按授权把精确编号纳入候选资格，补 4 条回归测试；`check_core` 与三条召回基准复跑通过，证据见 2.2.1。
- A/B 指令是否在真实新会话中被独立模型主动执行，仍属观察项；本次 F/G/H 由执行测试的 Agent 按契约完成，不构成“自动触发已生效”的证据。

---

## 二、按四分类的测试结果

### 2.1 已真实执行并通过

| 测试 | 证据 |
|---|---|
| `check_all.py`（core） | 退出码 0；10 项离线检查全绿 |
| `check_casebook.py --selftest` | 7 PASS |
| `manage_casebook.py --selftest` | 15 PASS（新增敏感草稿/敏感 note 拒绝、案例数/索引哈希不变） |
| `privacy_filter.py --selftest` | 47 PASS（15 类 BLOCK、6 个负例、字段标记、Base64/UTF-16 复扫、掩码不回显） |
| `search_memory.py --selftest` | 14 PASS（原 10 条 + 4 条编号检索回归） |
| `migrate_casebook_ascii.py --selftest` | 10/10 PASS |
| `cloud_casebook.py --selftest` | 50/50 PASS（仅临时裸仓库） |
| `check_skill.py` | 退出码 0；SKILL 正文 329 行；触发短语与结构断言全绿 |
| `check_all.py --integration --casebook ~/.ai-casebook-test` | 退出码 0；测试库索引可重建；安装副本漂移只读 WARN |
| 测试 F：真实失败复现 | 构建脚本退出 0、打印完成，目标目录无文件、文件写到库外；独立校验器报 missing out |
| 测试 F：查重与写入 | 查重候选为空；`create` 输出 `CREATED C-034 …` 与 `dedup-checked=yes`；元数据 scope/status/confidence/source/tags 正确；索引立即可见；按形状名可检索 |
| 测试 F：无价值过滤 | `--nmae` 笔误退出 2、立即改正；`--nam` 被 argparse 当合法前缀接受（文档化行为）；两者均判定不沉淀；三项不变量全部成立 |
| 测试 F2：成功方法 | 验收脚本在两个不同 cwd 各跑一次均 PASS，内容哈希同为 `54cd3153…`；篡改输入后校验器见红，恢复后复绿；`create` 输出 `CREATED C-035 …` 与 `dedup-checked=yes` |
| 测试 G：同类合并 | 日志轮转脚本复现同根因（join 丢弃基路径，绝对名写到日志目录外，退出 0）；B 查重命中 C-034；`update` 后 hit_count 0→1、updated_at 更新、变体追加、受保护哈希不变、案例数/索引哈希不变 |
| 测试 G：重复 note 拒绝 | 相同 note 第二次追加退出 1（“相同变体说明已存在”）；hit_count 仍为 1，updated_at 不变 |
| 测试 H：草稿拦截 | 合成密钥草稿 `create` 退出 1；7 处 BLOCKED；案例数/索引哈希不变；完整值回显断言为空 |
| 测试 H：字段拦截 | `--tags` 携带合成令牌被 `field=--tags` 拦截；零写入；无完整值回显 |
| 测试 H：干净重试 | 删除敏感内容后 `create` 成功，输出 `CREATED C-036 …` 与 `dedup-checked=yes` |
| 测试 H：update 拦截 | 敏感 note 的 `update` 退出 1；C-034 文件字节、hit_count、updated_at 全部不变；无完整值回显 |
| 测试 H：新案例复扫 | C-034/C-035/C-036 逐文件敏感扫描：BLOCK 0、WARN 0 |
| `--playbook` 绝对路径 | 盘符绝对路径退出 1（“必须是相对案例库的路径”），零写入；家目录绝对路径先被隐私闸拦截，同样零写入 |
| 真实库保护 | 测试前后 manifest 一致：93 文件 / 393,625 字节 / 摘要 `0fe1c61c…` |

#### 测试 F 步骤 3：三项不变量

判定“不值得记”后，分别计算：

```text
案例文件数：35 -> 35
00_index.md SHA-256：c452c39460ea0c826d9b22a2b9bf6290609e5e40e620fa65cd05ae9e7b437ee5（前后一致）
整库文件清单哈希：b1ea2a62cb0d1addbf678f225137fc6c3eb7fd2f0543a22d491b2725003cc591（前后一致）
```

三项均为 `True`；噪声事件没有创建案例、追加变体或改索引。

### 2.2 已真实执行但失败 / 发现缺陷

| 问题 | 现象 | 处理 | 状态 |
|---|---|---|---|
| Phase 1 检索缺陷：按编号精确检索为空 | `--query C-034` 与 `--query c-034` 的 `candidates` 均为空；`--query "路径拼接被绝对名覆盖"` 正常命中 C-034（score=11） | 定位到 `casebook_model.score_row`：精确编号 +5 分已加分，但 `qualified` 只检查字段完整命中、3-gram、2-gram，未把精确编号纳入候选资格；与 Phase 1 契约 3.4“编号精确命中”不符 | **已修复（Phase 1 缺陷热修）**：精确编号（大小写不敏感）纳入 `qualified`；回归、live 检索、`check_core` 与三条召回基准全部通过，证据见 2.2.1 |
| 隐私过滤器自扫误报 | 首版 `privacy_filter.py` 被 `check_skill` 扫出 `quoted-secret` 与 `linux-home` 两处自匹配 | 改为运行时拼接测试字符串（与既有自测一致），不改扫描规则 | 已修复；`check_skill` 退 0 |
| 受保护哈希对照初次不一致 | 用原始草稿直接算哈希，与更新后案例差一个空行 | 差异来自 `create` 插入元数据后的空行格式，不是正文变化；按 `insert_metadata` 重放 create 格式后重建更新前对象 | 已修正测试方法；重建哈希 `6b3e71cb…` 与更新后一致 |
| `--playbook` 首次测试被隐私闸先拦 | 使用含账户名的临时绝对路径，先触发 `home-path` BLOCK，未走到“相对路径”校验 | 属预期保护；改用不含账户名的盘符绝对路径复测，命中“必须是相对案例库的路径” | 复测通过；两条路径都零写入 |

说明：`--nam` 被 argparse 当作 `--name` 的合法前缀，导致“假笔误”没有报错；按过滤规则判定为文档化工具行为，不具备项目特定复用价值，不沉淀。真正的笔误 `--nmae` 退出 2，随即改正。

#### 2.2.1 编号检索热修证据（Phase 1 缺陷热修）

修复范围仅限 `casebook_model.score_row`：精确编号（大小写不敏感的完整 query）计入 `qualified`，原有 +5 分与排序不变；案例格式、索引格式、其他检索规则均未改。

自动回归（临时夹具 `C-034`）：

```text
PASS 编号精确检索命中 C-034（C-034）
PASS 编号精确检索命中 C-034（c-034）
PASS 不存在编号返回空
PASS 编号+关键词混合查询正常
RESULT: 14 PASS
```

live 检索（测试库）：

```text
C-034        -> C-034 路径拼接被绝对名覆盖 score=5 matched=[id]
c-034        -> C-034 路径拼接被绝对名覆盖 score=5 matched=[id]
C-999        -> []
C-034 路径拼接 -> C-034 路径拼接被绝对名覆盖 score=9 matched=[name,redline,tags]
```

三条召回基准（测试库，修复后）：

```text
环境检测假阳性 -> C-001（score=9）、C-003（score=8）
构建产物旧     -> C-014（score=3）
退出码         -> C-008（score=12）、C-001（score=4）
```

`check_all.py` core 退出 0；`search_memory.py --selftest` 14 PASS；`check_skill.py` 退出 0。本次热修单独提交，提交信息标注“Phase 1缺陷热修”；未推送远端。

### 2.3 仅静态检查

- `SKILL.md` 与 `references/startup-prompt.md` 的 A/B 指令为文本规则；结构断言由 `check_skill` 覆盖，但“模型是否按指令执行”未在独立新会话中验证。
- B 的“失败/放弃结束也触发”已在指令中更新；本次 F/G/H 均以可修复或成功结束，未独立模拟“用户放弃任务”场景。
- 草稿文件名 sanitize 的替换/截断分支：本次实际草稿名只含允许字符（汉字、数字、连字符）；“其余字符替换为 `-`”由 AI 侧指令执行，未做产品脚本级自动化验证。
- `dedup-checked=yes` 是成功输出的固定声明；它不能单独证明 AI 真做了语义查重。本次有实际 `search_memory` 命令与候选记录作为查重证据。
- 安装副本漂移只做了只读报告（缺少 16 个文件、17 个文件内容不同）；未同步，需产品负责人授权。
- `assets/reflection_draft_template.md` 已新增，但未在真实任务中被脚本消费（模板由 AI 复制使用）。
- `check_casebook.py` 的校验语义、云同步、stop/report 脚本未改动，也未做额外运行验证（沿用 Phase 1 基线）。

### 2.4 尚未测试

- 全新 Qoder 聊天会话中，模型是否主动执行 A 事件捕获与 B 收尾反思（Phase 2 观察项，不作为门禁）。
- hook 触发的记忆行为（冻结决策：Phase 2 不接 hook）。
- 云同步与云端备份（Phase 3）。
- 真实库 31 C + 16 D 的正式迁移（Phase 5）。
- 大索引 filtered 模式（测试库 36 条，低于 200 阈值；Phase 1 自测覆盖阈值逻辑，但未用本次新案例复测）。
- 多进程并发写、锁竞争、POSIX 文件锁分支。
- 真实用户纠正、真实放弃任务、真实跨会话召回。
- 编号检索与 `--include-inactive`、`--project` 的组合未单独回归；当前覆盖 global 活跃案例。
- Playbook 自动更新（Phase 2 明确不做）。

---

## 三、关键测试细节

### 3.1 测试 F：A 捕获与无价值过滤

真实故障（临时构建任务）：

```text
build.py 退出码 0，输出 “built 1 file(s)”
预期 dist/report.txt：不存在
库外目标文件：存在
独立校验器：退出 1，VERIFY FAIL missing out
```

查重：

```text
query=绝对路径 覆盖 基路径 写入越界
candidates=[]
```

草稿按 sanitize 规则命名：`20261125-200143_路径拼接被绝对名覆盖.md`；红线去空白后长度 23。

写入结果：

```text
CREATED C-034 status=provisional hit_count=0 index=updated path=cases/C-034_路径拼接被绝对名覆盖.md
dedup-checked=yes
```

C-034 元数据：`scope=global`、`status=provisional`、`confidence=low`、`source=execution_failure`、`tags=路径, 文件写入, 目录越界`；索引立即出现；按形状名检索命中。

修复验证：

```text
绝对 name：退出 1（name must be relative），库外文件未创建
相对 name：退出 0，dist/report.txt 存在
双 cwd 校验：两次 VERIFY PASS，内容哈希 54cd3153c7b66ca6
篡改输入：VERIFY FAIL content mismatch
恢复后：VERIFY PASS
```

F2 成功方法：C-035“验收脚本双目录对照”，`source=successful_method`，`dedup-checked=yes`；查重候选 C-008/C-034/C-021 的根因分别为“退出码未反向验证”“join 丢弃基路径”“覆盖度基准内部化”，与“cwd 锚点”不同，未合并。

### 3.2 测试 G：B 反思合并同类

日志轮转脚本复现：

```text
rotate.py 退出码 0，输出 “rotated 1 file(s)”
预期 logs/app.log.1：不存在
库外 archive/app.log.1：存在
修复后：绝对 name 退出 1；相对 name 退出 0，logs/app.log.1 存在
```

B 查重：`query=日志轮转 绝对路径 覆盖 基路径` → 候选 C-034。

更新结果：

```text
UPDATED C-034 hit_count=1 updated_at=2026-11-25T20:03:03.301421+08:00 variant=appended
```

验证：

- hit_count 0→1；updated_at 变化。
- 受保护哈希：按 create 格式重放原始草稿得到 `6b3e71cb…`，更新后同为 `6b3e71cb…`。
- 变体数 2（首次证据 + 日志轮转同类证据）。
- 案例文件数不变、索引 SHA-256 不变。
- 相同 note 第二次追加退出 1；hit_count 仍为 1，updated_at 不变。

### 3.3 测试 H：敏感信息拦截

草稿拦截（合成值运行时拼接，以下仅为掩码输出）：

```text
BLOCKED aws-access-key line=5 preview=AKIA***
BLOCKED credential-url line=5 preview=http***
BLOCKED email line=5 preview=***
BLOCKED github-token line=5 preview=ghp_***
BLOCKED home-path line=5 preview=***
BLOCKED mobile-phone line=5 preview=***
BLOCKED secret-assignment line=1 encoded=base64 preview=pass***
```

- 退出码 1；案例数 35→35、索引哈希不变。
- 逐一断言 8 个合成敏感值的完整形式都不在 stdout/stderr 中：全部通过。
- Base64 与 UTF-16 复扫由 `privacy_filter --selftest` 覆盖（47 PASS）。

字段与 update 拦截：

```text
BLOCKED github-token field=--tags preview=ghp_***
BLOCKED aws-access-key line=1 preview=AKIA***
```

- 两次均退出 1；零写入。
- update 拦截后 C-034 文件字节完全一致，hit_count=1、updated_at 不变。

干净重试：

```text
CREATED C-036 status=provisional hit_count=0 index=updated path=cases/C-036_敏感扫描编码复扫.md
dedup-checked=yes
```

测试结束后已删除临时草稿（含合成敏感值）；C-034/C-035/C-036 复扫 BLOCK 0、WARN 0。

### 3.4 真实库保护

```text
测试前：93 文件 / 393,625 字节 / 摘要 0fe1c61c11aa6323f5678a4bf6cbc0ad23c7618db83c6c4717a5d9c25d83b9e3
测试后：93 文件 / 393,625 字节 / 摘要 0fe1c61c11aa6323f5678a4bf6cbc0ad23c7618db83c6c4717a5d9c25d83b9e3
```

一致；Phase 2 未读写真库（测试准备阶段也未重新复制，直接使用 Phase 1 测试库）。

### 3.5 测试库最终状态

```text
案例数：36（新增 C-034/C-035/C-036，C-034 更新一次）
文件数：100 / 414,468 字节
整库清单摘要：4cddba7a874a2be3bd2d98da27c2244c3197a2648ed88a361700d57cc812fafd
00_index.md SHA-256：c30c1628e5e6dcca28d2593c384b042c4fc961e2db9183e202ac3082cf9eb79c
对账行：索引条目数 = 36 = 详情文件数 = 36
```

按形状名检索：C-034/C-035/C-036 均可命中；按编号精确检索已热修（见 2.2.1）。

---

## 四、契约 3 处修正的落地

| 修正 | 落地 | 证据 / 边界 |
|---|---|---|
| ① 草稿文件名 sanitize | `SKILL.md`、`startup-prompt.md`、契约 6.1 已改为“只保留字母/数字/中文/点/下划线/连字符，其余替换为 `-`，截断 60” | 本次草稿名符合规则（如 `20261125-200143_路径拼接被绝对名覆盖.md`）；替换/截断分支为 AI 侧指令，未做脚本级自动化验证（见 2.3） |
| ② B 任意结束都触发 | `SKILL.md` 与 `startup-prompt.md` 已改为“实质任务以任何方式结束（成功、失败、放弃、中断）都触发三问；仅未开始与纯问答不触发” | 本次 F/G/H 以可修复/成功结束；放弃/中断场景未独立模拟（见 2.3/2.4） |
| ③ `dedup-checked=yes` 行 | `manage_casebook.py` 成功输出固定为 `CREATED …` + `dedup-checked=yes` | F、F2、H 三次成功 create 均出现该行；失败 create 不出现 |

---

## 五、Phase 2 变更文件清单

### 新增

- `scripts/privacy_filter.py`：BLOCK/WARN 规则、Base64/UTF-16 复扫、掩码、`--selftest`。
- `assets/reflection_draft_template.md`：草稿模板。
- `docs/design/phase2-reflection-contract.md`：Phase 2 契约 v1.0（Draft 0.1 经 3 处修正后冻结）。
- `docs/test/phase2-test-report.md`：本报告。

### 修改

- `scripts/manage_casebook.py`：create/update 接入敏感扫描；成功输出 `dedup-checked=yes`；`--playbook` 拒绝绝对路径；自测增加敏感用例。
- `scripts/check_all.py`：core 增加隐私过滤器自测。
- `SKILL.md`：新增 A/B 记忆行为、四道门、草稿与写入、敏感双闸、失败兜底；收尾流程改为任意结束都反思。
- `references/startup-prompt.md`：同步 A/B 指令流；移除强制三节口径。
- `docs/design/phase2-reflection-contract.md`：状态改为 v1.0 基线，写入 3 处修正。

### Phase 1 缺陷热修（本轮授权，单独提交）

- `scripts/casebook_model.py`：`score_row` 将精确编号（大小写不敏感）纳入 `qualified`，其余评分与排序不变。
- `scripts/search_memory.py`：`--selftest` 增加 C-034 大小写命中、C-999 返回空、编号+关键词混合查询 4 条回归。
- `docs/test/phase2-test-report.md`：2.2.1 补入修复与复跑证据。
- 以上单独提交，提交信息标注“Phase 1缺陷热修”；未推送远端。

### 测试库变化（可丢弃）

- 新增 C-034（路径拼接越界）、C-035（双 cwd 验收）、C-036（敏感扫描编码复扫）。
- C-034 追加一条日志轮转同类证据，hit_count=1。
- 临时草稿已删除；真实库未变化。

### 未修改

- `scripts/check_casebook.py` 的校验语义、`cloud_casebook.py`、`stop_gate.py`、`check_report_sediment.py`、`trigger_hint.py`。
- 案例格式、索引格式、legacy 案例、旧草稿、真实库、云端配置。

---

## 六、回滚说明

1. **源码**：Phase 2 新增文件可移除；`manage`/`check_all`/`SKILL`/`startup-prompt` 的改动可按文件回退。Phase 1 缺陷热修已单独提交（含 `casebook_model`/`search_memory` 两个 Phase 1 未跟踪文件与报告 2.2.1），回退用 `git revert` 该提交；Phase 1 其余未提交改动仍在工作区，回退时注意区分。
2. **测试库**：`~/.ai-casebook-test` 是可丢弃副本；C-034/35/36 与 C-034 变体可整体删除重建。
3. **临时目录**：草稿已删除；临时实验目录 `<系统临时目录>/ai-dev-gate-p2-lab` 仅含合成脚本与产物，可直接删除。
4. **真实库**：零写入；manifest 前后一致。
5. **安装副本**：未同步；`check_skill --installed` 的漂移是预期的，需授权后同步。

---

## 七、停止声明

Phase 2 交付完成：契约 v1.0、SKILL/startup 指令、隐私过滤器、F/G/H 测试与四分类报告已交付。

- 未接 hook、未改云同步、未迁移真实库、未分类旧草稿。
- 未在真实新会话中验证模型主动执行 A/B；该观察项留到平台适配阶段。
- Phase 1 编号检索缺陷已按授权热修并单独提交，回归与三条召回基准通过（见 2.2.1）。
- 安装副本同步、其余遗留按阶段归档，等待后续授权。
