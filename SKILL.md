---
name: ai-dev-gate
description: AI 协作任务的防假修复、真实验证与事故记忆闸门，覆盖编码与非编码故障排查（如 Word/DOCX 打不开、文件损坏、脚本或流程反复失败）。命中以下任一条件，必须主动加载本 Skill 并按工作流执行，不得只提醒用户输入 /ai-dev-gate：接到新任务准备动手；同一问题调试进入第三轮；结论被推翻或首判不成立；准备宣称已修复、验证通过、测试全绿、完成、找到根因或问题解决；闸门全绿但产物可疑；需要沉淀案例或操作手册。纯问答、纯解释、纯排版润色不触发。通过机器可检验规则、开工查库、反向验证和收尾账目，阻止假绿与重复犯错。
when_to_use: 命中任一加载条件（开工、调试第三轮、结论被推翻、完成/根因宣称、产物可疑、需沉淀）即主动加载；/ai-dev-gate 只是手动入口；纯问答与纯排版不触发。
---

# AI 开发质量闸门

## 唯一主线

这个 Skill 只做三件事：

1. **真实验证**：没跑过、没解析结果、没验过闸门本身，就不许说“通过”。
2. **事故记忆**：开工先查案例库和操作手册，避免重复踩坑。
3. **错误沉淀**：犯过的错必须落到案例草稿、既有案例变体或操作手册，不能只留在聊天里。

不覆盖架构设计、性能优化、成本控制或通用开发方法论。

## 触发判定（加载条件）

本节定义「什么时候必须加载本 Skill」。入口有两条，完全等价：

1. **显式入口**：用户输入 `/ai-dev-gate`。
2. **自动入口**：AI 识别到任务命中下列任一条件，主动加载本 Skill。

斜杠命令不是唯一入口；命中条件时不得等待用户提醒或输入命令。命中后必须调用 Skill 工具加载，并在回复中写一行触发回执：`已触发 ai-dev-gate：条件=…`。只写「应该使用 Skill」或只提醒用户输入斜杠命令，都不算加载。

### 加载触发（立即动作，按优先级）

| 优先级 | 条件 | 命中后的动作 |
|---|---|---|
| P0 | 准备把未验证说成通过 | 立即停止宣称，写「未验证」；不可被用户豁免 |
| P1 | 复杂故障排查中准备宣称已修复、验证通过、测试全绿、完成、找到根因、问题解决或能正常打开 | 加载；先补真实验证与独立验收标准，再按三节收尾；诊断式结论同样算完成宣称 |
| P2 | 先前的修复结论被测试推翻，或用户报障且首判不成立 | 加载；回索引对形状；本轮沉淀 |
| P3 | 同一问题累计调试超过两轮（含换方案、改文件、反复失败；跨对话轮次、跨方法累计） | 加载；建轮次台账；本轮沉淀 |
| P4 | 新任务或故障排查任务匹配（含非编码：Word/DOCX 打不开、文件损坏、产物不可用、脚本或流程反复失败） | 加载；开工查库 |
| P5 | 需要沉淀案例或操作手册；闸门全绿但产物、行为或最终交付物仍可疑 | 加载；按沉淀流程执行 |

优先级只用于冲突排序：高优先级命中不取消低优先级动作；P0 永远最高。负向范围优先于 P4：只有含故障、修复、验证或产物风险的任务才按 P4 触发。

### 轮次口径

- 一轮 = 一次可观察的修复尝试（改文件、跑命令、换方案、换工具）及其结果。
- 同一问题的轮次跨对话轮次、跨调试方法累计；换一种方法不重置计数。
- 以文件痕迹、工具调用和失败输出计数，不凭会话记忆。
- 上下文压缩后无法核对时，按已命中处理。

### 不触发（负向范围）

- 纯问答、概念解释、代码阅读：不改文件、不做修复宣称。
- 纯创作、排版、润色、改标题字体：无故障、无修复宣称。
- 不触发不等于禁止使用；中途出现故障信号或准备做完成宣称时，立即升级为触发。
- 纯排版任务如项目已有操作手册，可做轻量查库（读格式规格），但不进入完整闸门。

### 触发后的首要动作

命中后先完成以下动作，再继续排查或修改：

1. 加载本 Skill。
2. 查阅 `~/.ai-casebook/00_index.md` 和 `playbooks/00_playbooks_index.md`。
3. 检索是否有相似案例和既有变体，读完再定方案。
4. 总结已经尝试过的方法及其结果，写成轮次台账。
5. 明确当前问题、已排除项和风险。
6. 制定可验证的完成标准（包含最终交付物本身）。
7. 以上完成后再开展后续操作。

禁止在命中强制触发条件后继续无记录地重复试错。

### 用户要求跳过

- 可豁免：开工查库、三节格式、案例起草、手册固化。
- 不可豁免：未验证必须写「未验证」；不得把没跑过的检查说成通过；关键闸门必须能见红。
- 豁免必须显式记录：`用户要求跳过：<项>；验证状态=<已验证/未验证>`。

## 何时使用

以下是常见触发场景的速查，判定与优先级以「触发判定」为准。

- 接到新任务，准备定方案或写代码。
- 准备说“已修复”“验证通过”“测试全绿”“完成”。
- 同一问题调试超过两轮，或推翻了自己先前的结论。
- 闸门全绿，但产物或行为仍可疑。
- 需要把一次错误写成可检索案例或可复用操作手册。

## 强制工作流

### 1. 开工查库

1. 优先调用 `python scripts/search_memory.py --casebook <库路径> --query "<任务关键词>" --limit 5`：
   - 小索引（active < 阈值，默认 200）返回精简索引 `entries`；大索引返回候选 `candidates`（≤5）。
   - 默认排除 `superseded` / `archived`；项目任务加 `--project <项目名>`。
2. 读 `playbooks/00_playbooks_index.md`（若存在），查本项目操作手册。
3. 命中后只打开候选详情（默认不超过 5 条）或手册，再定方案。
4. 方案写明命中编号/手册名；没有命中就写“已查，无匹配”。
5. 调试中踩到环境或工具坑，先回索引对形状，再继续试错。

首次使用先运行 `python scripts/init_casebook.py`。Phase 1 的 v2 索引使用 `search_memory.py`；真实库在 Phase 5 切换确认前仍是 legacy 索引，继续按旧索引只读，不强行 rebuild；Phase 5 staging 只是副本，不等同已切换。

### 2. 先定验证判据

动手前明确：

- 期望结果是什么；
- 用哪条命令或操作真跑；
- 如何解析输出，而不是只看退出码；
- 什么坏输入能让检查变红；
- 用户最终看到的产物是什么，如何直接检查它。

判据说不清，就不具备宣称“通过”的条件。

### 3. 执行真实验证

- 真跑目标代码或目标操作，确认退出码为 0，并解析出预期结果。
- 禁止 `?? true`、`|| true`、`catch { return true }`、`except: pass` 等静默成功分支。
- 关键闸门先故意种坏值见红，再恢复后使用它的绿。
- 断言“应该出现”之前，先确认它本来不存在。
- 产物类检查必须真读产物；构建不得静默复用旧产物。
- 探针前提不成立时退出码不得为 0；启动的进程必须在收尾时关闭并复核。
- 操作成功不等于问题解决：命令退出 0、文件写入成功、文件存在、修改无报错都不是验收标准。
- 复杂故障必须制定独立验收标准，并验证最终交付物本身；例如 Word 故障至少验证最终文件能正常打开、核心内容完整、无意外损坏，且验证对象就是最终交付文件。

### 4. 收尾并沉淀

1. 实质任务以任何方式结束（成功、失败、放弃、中断）都执行 B 收尾反思；仅任务未开始与纯问答不触发。
2. 按「记忆行为（A/B）」的过滤清单与四道门判断：值得记就走 `create`/`update`，不值得就在回复中写一句“本次无需沉淀”。
3. 汇报写清验证状态；不强制三节或固定格式。用户或项目明确要求时再附三节。
4. 写入必经脚本；失败按兜底规则一行披露，不把口头记录当沉淀。
5. 产出可复用操作知识时，可按现有手工流程更新 `playbooks/<项目名>/manual.md` 并登记索引；Phase 2 不自动写 Playbook。
6. 收尾可运行 `python scripts/check_casebook.py --casebook <库路径> --mode auto` 做聚合校验；脚本写入失败时不要手工改索引补救。
7. Phase 3：配置启用时，本地写成功会触发分离同步；本地成功不等于同步成功，状态用 `sync_memory.py status` 查看；同步失败不回滚本地。

没有真实验证证据，不许说“验证通过”。

## 记忆行为（A/B）

Phase 2 的记忆触发靠本指令，不接 hook；实际是否执行以会话观察为准，不承诺平台级确定性。完整规则见 `docs/design/phase2-reflection-contract.md`（v1.0 基线）。

### A：事件驱动捕获

出现以下任一事件，立即做一次价值判断（触发评估不等于必须写入）：

- 用户明确纠正你的判断。
- 你发现先前结论不成立。
- 执行失败后调整成功，或重复无效方案后找到有效方案。
- 发现隐蔽的环境/工具/版本陷阱。
- 已有案例被新证据证明不准确或过时。
- 同类错误再次发生（同根因、不同现象）。
- 发现可复用的成功方法。
- 用户明确要求沉淀某条经验。

噪声不评估：拼写/参数笔误、预期内失败（种坏值、TDD 红灯）、单次网络抖动、装个依赖就好、已知常识报错、纯探索无结论、用户说不用记。

顺序：确认真实证据（输出/原话/文件痕迹）→ 过四道门 → `search_memory` 查重并读候选详情 → 同根因 `update` / 新根因 `create` / 现象似根因不同 `create` 并 `related` → 写临时草稿 → 脚本写入 → 继续任务。同一任务同一根因只写一次；同一案例最多 `update` 一次（根因被推翻除外）。

### B：收尾轻量反思

实质任务以任何方式结束（成功、失败、放弃、中断）都执行三问；仅任务未开始与纯问答不触发：

1. 本次是否有值得复用的新知识？
2. 是否有旧知识需要修正？
3. 是否形成值得长期保存的操作方法？

不记录：普通常识、一次性命令、一次性任务细节、已有案例的完全重复、仅复述文档、未验证猜测、临时状态/进度、用户要求不存、敏感信息、纯过程叙述/情绪、填不出根因或红线。
没有值得记的：在完成回复写一句“本次无需沉淀”；不建空记录、不更新无关文件、不添加三节。

### 四道门与同类判定

- 可复用门（任一）：避免重复犯错 / 缩短排查 / 改善决策 / 形成方法 / 揭示隐藏约束 / 修正旧知识 / 可迁移。
- 证据门：真实执行输出、用户纠正原话或可复现实验；未验证猜测不写；单次观察要在事故或变体里注明“单次观察”。
- 增量门：完全重复不写；同类必须有新证据才 `update`。
- 安全门：通过脚本敏感扫描，且语义上不含凭据、个人身份、未公开数据。

可复用性判断：拿掉项目名、日期、文件名、临时数据后还成立吗？不成立就是一次性任务细节，不写。
同类看根因：同根因不同现象算同类（`update`）；现象相似根因不同算两类（`create` + `related`）；写不出共同根因就不合并。
作用域：依赖项目目录、私有脚本、专属命令 → `--scope project --project <短名>`；工具/语言/平台通用行为 → `--scope global`；不确定先记 project，确认跨项目后再建 global 并 `related` 原案例。
source：用户纠正 `user_correction`；自我纠错 `self_detected`；执行失败后修复 `execution_failure`；成功方法 `successful_method`；收尾反思 `task_retrospective`；修正旧知识派生 `knowledge_update`。
新案例固定 provisional + low；A/B 不调用 `status`，不自动 `verified`。

### 草稿与写入

- 草稿放系统临时目录 `ai-dev-gate-drafts/`，不放进案例库。
- 文件名：`<YYYYMMDD-HHMMSS>_<safe_name>.md`；`safe_name` 只保留字母/数字/中文/点/下划线/连字符，其余字符替换为 `-`，连续 `-` 合并，去首尾 `-`，截断 60 字符，空名用 `unnamed`。
- 标题不带编号、正文不带元数据块；信号/事故/根因/红线必填，检查可省略，`*变体*` 必有首条证据。
- 红线去首尾空白后完整长度 ≤30（含空格标点）；超长先删修饰词。
- `create` 前必须 `search_memory` 查重并读候选详情，之后才加 `--dedup-checked`；成功输出必须包含 `dedup-checked=yes` 行。
- 只用 `manage_casebook.py create/update` 写入；禁止直接写 `cases/`、`00_index.md`、`archive/`，禁止手工分配编号或改元数据。
- 真实库在 Phase 5 迁移前仍是 legacy 索引，只读；Phase 2 写入只对 v2 测试库或已迁移库。

### 敏感信息

- 双闸：脚本正则硬拦截 + AI 语义过滤；脚本只拒绝、不改写。
- 永不写入：密码/密钥/令牌/私钥、带凭据 URL、个人手机号/身份证/邮箱、含账户名的家目录路径、内部主机或客户数据、用户要求不存的信息。
- 命中 BLOCK 后删除或抽象再重试；不得把原文贴进回复或报告；密钥类无豁免，用户要求也不写。
- 私网 IP、其他机器绝对路径只告警、不阻止；能改写就改写。

### 写入失败兜底

- 结构/红线/同名/敏感/参数错误：修正草稿后重试，最多 2 轮（共 3 次 `create`）。
- 索引不是 v2：不写；被授权的测试/开发库先 `rebuild-index --write --migrate-history`，真实库保持只读并报告。
- legacy 目标：不写，说明 Phase 5 前只读。
- 锁/权限/磁盘/脚本异常：停止重试，保留草稿。
- 任何未写入都要在完成回复一行披露：`未沉淀：<形状名>（草稿 <路径>）；原因：<错误摘要>。`
- 不得静默丢弃、不得把回复里的正文当“已记录”、不得绕过脚本手写案例或改索引。记忆失败不阻塞任务主线，但必须在回复中可见。

## 机器红线

- **S1 禁静默跳过**：没验过必须写“未验证”；跳过必须显式记录。
- **S2 成功只有一条路**：真跑 + 退出码 0 + 解析出预期结果。
- **S3 判据独立**：期望输出不能来自被验证代码自身；判分与错误解释分离。
- **S4 反向验证**：关键闸门先种坏值见红，再信它的绿。
- **S5 产物闸门**：真读最终产物，禁止静默使用旧产物。
- **S6 探针可信**：先验环境、前提和工具本身；前提不成立时退出码非 0。
- **S7 过程收尾**：启动的进程、端口和外部调用必须关闭并复核。
- **S8 完成宣称焊接**：完成宣称必须同时具备真实验证证据与记忆判定结论（已写入 / 无需沉淀 / 未沉淀披露）。
- **S9 开工必查**：案例和操作手册必须先取后用，只存不取等于死账。
- **S10 操作知识固化**：手册结论逐条标【实测】/【推算】/【未决】，资产拷贝到持久目录。

## 案例库怎么用

- `cases/`：跨项目可复用的“形状层”案例；`playbooks/`：项目专属操作手册和脚本资产。
- 新案例用 `create` 分配 C- 编号，默认 `provisional` 并立即写入索引；同形状用 `update` 追加证据，不建双编号。
- `create` 前先查重，之后才加 `--dedup-checked`；成功输出包含 `dedup-checked=yes` 行。
- 写入前脚本扫描敏感信息；命中 BLOCK 即拒绝且零写入，删改草稿后重试。
- 草稿放系统临时目录，文件名按 sanitize 规则生成，不放进案例库。
- `update C-xxx --note` 追加变体并更新 hit_count/updated_at；不得重写事故/根因/红线。
- `status C-xxx --to verified/superseded/archived --reason` 做可信度/生命周期迁移；verified 需要 medium/high confidence。
- 旧 D-/legacy C- 在 Phase 5 前只读；不再新建 D-，不再使用三次命中。
- 索引 v2 尾部只有对账行和转正链；健康行已退役，历史链在 `archive/ledger-history.md`。
- 每条案例必须能回答：“它能让 AI 多识别出哪类变体？”答不出就不入库。

## 脚本

以下命令在 Skill 根目录（包含 `scripts/` 的目录）执行；从其他目录调用时改用脚本绝对路径。

```bash
python scripts/init_casebook.py
python scripts/manage_casebook.py create --casebook <库路径> --source <正文.md> \
  --origin execution_failure --scope global --confidence low --dedup-checked
python scripts/manage_casebook.py update C-xxx --casebook <库路径> --note "日期 + 新证据"
python scripts/manage_casebook.py status C-xxx --casebook <库路径> --to verified \
  --reason "<证据理由>" --confidence medium
python scripts/manage_casebook.py list --casebook <库路径>
python scripts/manage_casebook.py rebuild-index --casebook <库路径> --write --migrate-history
python scripts/manage_casebook.py rebuild-index --casebook <库路径> --check
python scripts/manage_casebook.py --selftest
python scripts/privacy_filter.py --selftest
python scripts/search_memory.py --casebook <库路径> --query "<关键词>" --limit 5
python scripts/search_memory.py --selftest
python scripts/cloud_casebook.py choose local
python scripts/cloud_casebook.py setup --repo <GitHub/Gitee链接> --confirm-private
python scripts/cloud_casebook.py status
python scripts/cloud_casebook.py backup
python scripts/cloud_casebook.py restore --dry-run
python scripts/cloud_casebook.py restore --yes
python scripts/sync_memory.py status --casebook <库路径> --format json
python scripts/sync_memory.py sync --casebook <库路径>
python scripts/sync_memory.py retry --casebook <库路径>
python scripts/sync_memory.py --selftest
python scripts/check_all.py
python scripts/check_all.py --integration --casebook <库路径>
python scripts/check_casebook.py --casebook <库路径> --mode auto
python scripts/check_casebook.py --casebook <旧库> --mode legacy
python scripts/migrate_casebook_ascii.py --casebook <旧中文案例库> --dry-run
python scripts/check_report_sediment.py <report.md>
python scripts/check_forbidden_patterns.py <path>
python scripts/check_skill.py
python scripts/check_skill.py --release <解压目录>
python scripts/wire_install.py --project-root <项目根> --dry-run
python scripts/wire_install.py --project-root <项目根> --with-prompt-hook
python scripts/stop_gate.py --selftest-pipe
python scripts/trigger_hint.py --selftest
python scripts/hook_observe.py --selftest
python scripts/check_platform.py --selftest
```

`check_all.py` 只验证 Skill 自身、案例账目和闸门脚本，不替代目标项目的真实测试、构建或运行验证。

## 完成汇报（可选）

不强制三节或固定格式。完成时至少写明：真实验证证据、退出码/解析结果，以及无法验证的缺口；记忆部分写清“已写入 / 本次无需沉淀 / 未沉淀及原因”。

用户或项目明确要求时，可附：

```markdown
## 新坑
本轮新踩的坑；有则写 C- 编号/变体，无则写“无”。

## 旧线
触碰了哪条红线或案例；写编号，并说明是差点违反还是被挡住。

## 资产
本轮产出的可复用脚本、断言或操作手册；附持久路径。
```

## 云同步与备份（可选）

- Phase 3：配置启用且 `auto_sync=true` 时，`create/update/status` 本地成功后触发分离同步 worker；主命令不等待，退出码只由本地事务决定。
- 本地写成功 ≠ 同步成功。状态以 `python scripts/sync_memory.py status --casebook <库路径> --format json` 为准；不是 `synced` 时不得说“已同步/已备份”，同步失败也不回滚本地。
- 只做单向推送：不 pull、不 merge、不 rebase、不 force。远端未知变更 → `conflict`，远端不变，本地副本存到案例库外；不自动合并，不自动拉取。
- 远端是镜像不是备份：本地删除会反映到远端；不承诺保留本地已删除文件（Git 历史可能保留，但不作承诺）。
- 同步内容含索引、规则、手册、草稿与历史等全部快照文件，推送前逐文件过 `privacy_filter`；BLOCK 命中时本次同步整体中止、远端不变，删除/抽象后重试，不自动改写。
- 凭据只来自系统 Git 凭据管理器或 SSH Agent；不把令牌写入案例库、日志、状态、remote URL 或 `.git/config`；凭据缺失时快速失败，不交互等待。
- `sync_memory.py sync/retry/status/trigger` 是同步入口；`cloud_casebook.py setup/choose/disable/status/restore` 仍是手动配置/恢复工具，`restore` 不属于同步。
- 安装方仍需询问并记录云端选择：不启用运行 `cloud_casebook.py choose local`，启用走 `setup`；不得代替使用者选择。安装副本同步留到 Phase 4 前授权。
- 恢复必须先验证远端快照；目标已有案例库时先整体移走备份，用户明确加 `--yes` 后才替换。

## 平台触发与真实遵循度（Phase 4）

- Hook 只触发，不改变语义：注入提示/记录事实，不判断值得记、根因、scope，不写案例/索引/同步状态/配置（hook 自己的临时触发计数/观察日志除外），不阻断、不强制格式；SKILL 是唯一语义层。
- 无 hook 时 SKILL-only 仍可工作；有 hook 时 A/B 决策不变；hook 失败/坏输入 fail-open。
- 测试只在测试库 + 测试配置 + 临时项目设置；真实库 hook 启用需产品负责人亲自确认；`--with-hooks` 是 legacy 阻断闸门，不进入 Phase 4 记忆触发路径。
- 真实遵循度记录在 `docs/test/real-adherence-log.md`：query/A/B 三个 0/1 + 证据行；每条样本附证据；query=0/B=0 不设改善目标、不做承诺；记录缺口不惩罚；不作门禁，不改变 A/B 判定。

## 强制触发通道

本节只讲**接线**，不定义触发；触发以「触发判定」为准。接线解决「规则是否在眼前」，不改变「命中后必须加载」这条要求。

1. 项目 `AGENTS.md` 写入开工查库、调试第 3 轮强制加载和收尾闸门。
2. 用户级记忆写入同样的动作口令。
3. 可选 `--with-observe-hook`：Stop 事件非阻断观察/提醒；`--with-hooks` 是 legacy 阻断闸门，不用于 Phase 4。
4. 可选 `--with-prompt-hook`：UserPromptSubmit 每轮注入触发卡。

运行 `python scripts/wire_install.py --project-root <项目根>` 写入项目命令块；只有使用者明确同意后才可加 `--with-prompt-hook` 或 `--with-observe-hook` 修改 `settings.json`；真实库 hook 启用需产品负责人单独确认。

hook 只能注入上下文/记录事实，不阻断、不能代替模型调用 Skill；装了 hook 也不等于自动加载已保证。实际是否加载以会话中的 Skill 工具调用为准。旧 `stop_gate.py`/三节/云端选择阻断属于 legacy，不进入 Phase 4 记忆触发路径；如需保留按项目单独确认。

## 参考

- `docs/design/phase1-data-contract.md`：Phase 1 v2 数据契约（案例格式/索引/检索/命令/校验）。
- `docs/design/phase2-reflection-contract.md`：Phase 2 A/B 反思与事件捕获契约（v1.0 基线）。
- `docs/design/phase3-sync-contract.md`：Phase 3 单向云同步契约（v1.0 基线）。
- `docs/design/phase4-platform-contract.md`：Phase 4 平台适配/hook/遵循度契约（v1.0 基线）。
- `docs/design/phase5-migration-contract.md`：Phase 5 迁移/切换契约（staging；真实切换需二次确认）。
- `docs/test/real-adherence-log.md`：结构化真实遵循度记录（不作门禁）。
- `references/protocol-v3.4.md`：机器红线、事故触发、沉淀结构与验收细则。
- `references/startup-prompt.md`：可直接粘贴的短版启动词。
- `references/examples.md`：假绿、白屏和空库创建案例示例。
- `assets/incident_ledger_template.md`：事故现场清单（旧版可选）。
- `assets/casebook_seed/`：空案例库种子（v2）。

## 边界

- 不替代测试框架、CI 或代码审查。
- 不保证代码绝对正确；只要求验证过程真实、可复查、可追责。
- 全绿自测只证明闸门脚本工作，不证明目标项目已经修好。
- 覆盖编码与非编码故障排查；纯问答、纯解释和纯排版润色不进入完整闸门。
- 「使用了 Word/文档」不是触发理由；出现故障、损坏、反复失败或修复宣称才是。
- 不承诺平台级确定性自动加载；自动入口是模型识别加接线提示，回归以实际会话为准。
- Phase 2 不接 hook；A/B 记忆行为是否实际执行属于会话观察项，不以静态规则宣称已自动触发。
- Phase 3 云同步只承诺脚本退出码/状态标记/重试上限，不承诺远端实时一致；远端是镜像不是备份。
- Phase 4 hook 只触发，不改变语义；真实库 hook 未启用；遵循度记录不作门禁，不把测试样本当真实遵循证明。
