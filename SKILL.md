---
name: ai-experience-library
description: AI 协作任务的防假修复、真实验证与事故记忆闸门，覆盖编码与非编码故障排查（如 Word/DOCX 打不开、文件损坏、脚本或流程反复失败）。命中以下任一条件，必须主动加载本 Skill 并按工作流执行，不得只提醒用户输入 /ai-experience-library：接到新任务准备动手；同一问题调试进入第三轮；结论被推翻或首判不成立；准备宣称已修复、验证通过、测试全绿、完成、找到根因或问题解决；闸门全绿但产物可疑；需要沉淀案例或操作手册。纯问答、纯解释、纯排版润色不触发。通过机器可检验规则、开工查库、反向验证和收尾账目，阻止假绿与重复犯错。
when_to_use: 命中任一加载条件（开工、调试第三轮、结论被推翻、完成/根因宣称、产物可疑、需沉淀）即主动加载；/ai-experience-library 只是手动入口；纯问答与纯排版不触发。
version: 2.1.0
---

# AI Experience Library（AI 经验库）

> 版本：v2.1.0（2026-11-27，由 ai-dev-gate 更名而来；行文简称「经验库 / exp-lib」）。完整安装与 P1/P2 Hook 接线见 `AI_INSTALL_GUIDE.md`。

## 唯一主线

这个 Skill 只做三件事：

1. **真实验证**：没跑过、没解析结果、没验过闸门本身，就不许说“通过”。
2. **事故记忆**：开工先查案例库和操作手册，避免重复踩坑。
3. **错误沉淀**：犯过的错必须落到案例草稿、既有案例变体或操作手册，不能只留在聊天里。

不覆盖架构设计、性能优化、成本控制或通用开发方法论。

## 触发判定（加载条件）

本节定义「什么时候必须加载本 Skill」。入口有两条，完全等价：

1. **显式入口**：用户输入 `/ai-experience-library`。
2. **自动入口**：AI 识别到任务命中下列任一条件，主动加载本 Skill。

斜杠命令不是唯一入口；命中条件时不得等待用户提醒或输入命令。命中后必须调用 Skill 工具加载，并在回复中写一行触发回执：`已触发 ai-experience-library：条件=…`。只写「应该使用 Skill」或只提醒用户输入斜杠命令，都不算加载。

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
2. 查阅所配案例库的 `00_index.md`（默认安装为 `~/.ai-casebook-test/default`；真实库 `~/.ai-casebook` 只读）和 `playbooks/00_playbooks_index.md`。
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
3. 查本机环境文档 `<案例库>/env.md`（默认 `~/.ai-casebook/env.md`）：陌生机器首次开工、环境相关报错或环境可疑时必查。有则先核对编译器/解释器位置与版本、已装 Skill 及作用等关键项与文档是否漂移，发现漂移顺手更新文档；没有就先按 `assets/env_doc_template.md` 写一份最小版再继续干活。环境文档是手工维护的设备手册，不走 sediment 写入管线，不参与案例账目。
4. 命中后只打开候选详情（默认不超过 5 条）或手册，再定方案。
5. 方案写明命中编号/手册名；没有命中就写“已查，无匹配”。
6. 调试中踩到环境或工具坑，先回索引对形状，再继续试错。

首次使用先按 `AI_INSTALL_GUIDE.md` 初始化 `~/.ai-casebook-test/default`；已有真实库只读，不强行 rebuild，也不使用 `--force`。v2 索引使用 `search_memory.py`；真实库切换与生产写入未因 v2.0 发布而自动放开。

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
5. 产出可复用操作知识时，可按现有手工流程更新 `playbooks/<项目名>/manual.md` 并登记索引；v2.0 不自动写 Playbook。
6. 收尾可运行 `python scripts/check_casebook.py --casebook <库路径> --mode auto` 做聚合校验；脚本写入失败时不要手工改索引补救。
7. 配置启用时，本地写成功会触发分离同步；本地成功不等于同步成功，状态用 `sync_memory.py status` 查看；同步失败不回滚本地。

没有真实验证证据，不许说“验证通过”。

## 记忆行为（A/B）

记忆触发靠本指令与 P2 Stop 提醒；实际是否执行以会话观察为准，不承诺平台级确定性。完整规则见 `references/protocol-v3.4.md` 与 `AI_INSTALL_GUIDE.md`。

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

- 草稿放系统临时目录 `ai-experience-library-drafts/`，不放进案例库。
- 文件名：`<YYYYMMDD-HHMMSS>_<safe_name>.md`；`safe_name` 只保留字母/数字/中文/点/下划线/连字符，其余字符替换为 `-`，连续 `-` 合并，去首尾 `-`，截断 60 字符，空名用 `unnamed`。
- 标题不带编号、正文不带元数据块；信号/事故/根因/红线必填，检查可省略，`*变体*` 必有首条证据。
- 红线去首尾空白后完整长度 ≤30（含空格标点）；超长先删修饰词。
- `create` 前必须 `search_memory` 查重并读候选详情，之后才加 `--dedup-checked`；成功输出必须包含 `dedup-checked=yes` 行。
- 只用 `sediment.py create/append` 写入；禁止直接写 `cases/`、`00_index.md`、`archive/`，禁止手工分配编号或改元数据。
- 真实库保持只读；自动写入只对测试根下的 v2 测试库开放，已迁移库也不能绕过显式授权。

### 敏感信息

- 双闸：脚本正则硬拦截 + AI 语义过滤；脚本只拒绝、不改写。
- 永不写入：密码/密钥/令牌/私钥、带凭据 URL、个人手机号/身份证/邮箱、含账户名的家目录路径、内部主机或客户数据、用户要求不存的信息。
- 命中 BLOCK 后删除或抽象再重试；不得把原文贴进回复或报告；密钥类无豁免，用户要求也不写。
- 私网 IP、其他机器绝对路径只告警、不阻止；能改写就改写。

### 写入失败兜底

- 结构/红线/同名/敏感/参数错误：修正草稿后重试，最多 2 轮（共 3 次 `create`）。
- 索引不是 v2：不写；被授权的测试/开发库先 `rebuild-index --write --migrate-history`，真实库保持只读并报告。
- legacy 或真实目标：不写，说明 v2.0 保持只读。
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
- 新案例用 `sediment.py create` 分配 C- 编号，默认 `provisional` 并立即写入索引；同形状用 `sediment.py append` 追加证据，不建双编号。
- `create` 前先 `probe` 查重并读候选详情，之后才加 `--dedup-checked`；JSON `ok=true` 才算成功。
- 写入前脚本扫描敏感信息；命中 BLOCK 即拒绝且零写入，删改草稿后重试。
- 草稿放系统临时目录，文件名按 sanitize 规则生成，不放进案例库。
- `append C-xxx --note` 追加变体并更新 hit_count/updated_at；不得重写事故/根因/红线。
- `status` 只做显式授权的可信度/生命周期迁移；verified 需要 medium/high confidence，不能绕过真实库只读边界。
- 旧 D-/legacy C- 与真实案例库保持只读；不再新建 D-，不再使用三次命中。
- 索引 v2 尾部只有对账行和转正链；健康行已退役，历史链在 `archive/ledger-history.md`。
- 每条案例必须能回答：“它能让 AI 多识别出哪类变体？”答不出就不入库。

## 脚本

以下命令在 Skill 根目录（包含 `scripts/` 的目录）执行；从其他目录调用时改用脚本绝对路径。

```bash
python scripts/init_casebook.py --target ~/.ai-casebook-test/default
python scripts/manage_casebook.py list --casebook <库路径>
python scripts/manage_casebook.py rebuild-index --casebook <库路径> --write --migrate-history
python scripts/manage_casebook.py rebuild-index --casebook <库路径> --check
python scripts/manage_casebook.py --selftest
python scripts/privacy_filter.py --selftest
python scripts/search_memory.py --casebook <库路径> --query "<关键词>" --limit 5
python scripts/search_memory.py --selftest
python scripts/recall_hook.py --selftest
python scripts/sediment.py probe --casebook <库路径> --query "<经验摘要>"
python scripts/sediment.py create --casebook <测试库> --draft <草稿.md> \
  --origin execution_failure --dedup-checked
python scripts/sediment.py append --casebook <测试库> C-xxx --note "<新证据>"
python scripts/sediment.py --selftest
python scripts/sediment_hook.py --selftest
python scripts/usage_feedback.py record --casebook <库路径> --case-id C-xxx \
  --session-id <会话标识> --log-root <日志目录> --detail-read true \
  --applicability applicable --adopted true --action-changed true \
  --outcome effective --evidence "<≤240字证据>" --finalized
python scripts/usage_feedback.py show --log-root <日志目录> --session-id <会话标识>
python scripts/experience_quality.py review --casebook <库路径> --case-id C-xxx
python scripts/experience_quality.py observe --casebook <库路径> --case-id C-xxx
python scripts/experience_quality.py apply --casebook <库路径> --input <模型评估.json>
python scripts/experience_quality.py rollback --casebook <库路径> --case-id C-xxx \
  --revision-id <修正编号> --reason "<回滚原因>"
python scripts/test_p3_usage.py --test-root <独立测试根>
python scripts/test_p4_usage.py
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

- 配置启用且 `auto_sync=true` 时，`create/update/status` 本地成功后触发分离同步 worker；主命令不等待，退出码只由本地事务决定。
- 本地写成功 ≠ 同步成功。状态以 `python scripts/sync_memory.py status --casebook <库路径> --format json` 为准；不是 `synced` 时不得说“已同步/已备份”，同步失败也不回滚本地。
- 只做单向推送：不 pull、不 merge、不 rebase、不 force。远端未知变更 → `conflict`，远端不变，本地副本存到案例库外；不自动合并，不自动拉取。
- 远端是镜像不是备份：本地删除会反映到远端；不承诺保留本地已删除文件（Git 历史可能保留，但不作承诺）。
- 同步内容含索引、规则、手册、草稿与历史等全部快照文件，推送前逐文件过 `privacy_filter`；BLOCK 命中时本次同步整体中止、远端不变，删除/抽象后重试，不自动改写。
- 凭据只来自系统 Git 凭据管理器或 SSH Agent；不把令牌写入案例库、日志、状态、remote URL 或 `.git/config`；凭据缺失时快速失败，不交互等待。
- `sync_memory.py sync/retry/status/trigger` 是同步入口；`cloud_casebook.py setup/choose/disable/status/restore` 仍是手动配置/恢复工具，`restore` 不属于同步。
- 安装方仍需询问并记录云端选择：不启用运行 `cloud_casebook.py choose local`，启用走 `setup`；不得代替使用者选择，也不得自动上传个人数据。
- 恢复必须先验证远端快照；目标已有案例库时先整体移走备份，用户明确加 `--yes` 后才替换。

## 平台触发与边界

- Hook 只触发，不改变语义：注入提示/记录事实，不判断值得记、根因、scope，不写案例/索引/同步状态/配置（hook 自己的临时触发计数/事件日志除外），不强制格式；SKILL 是唯一语义层。
- 无 hook 时 SKILL-only 仍可工作；有 hook 时 A/B 决策不变；hook 失败或坏输入 fail-open。
- P1/P2 默认使用测试库和用户级 Hook；真实库保持只读。测试只在测试库、测试配置和临时项目设置中进行。

## 强制触发通道

本节只讲**接线**，不定义触发；触发以「触发判定」为准。接线解决「规则是否在眼前」，不改变「命中后必须加载」这条要求。

1. 项目 `AGENTS.md` 写入开工查库、调试第 3 轮强制加载和收尾闸门。
2. 用户级 `settings.json` 注册 P1 `recall_hook.py` 与 P2 `sediment_hook.py`。
3. `wire_install.py` 默认只写项目命令块；其旧 Hook 标志不会注册 P1/P2。

完整接线、配置合并、备份和授权边界见 `AI_INSTALL_GUIDE.md`。只有使用者明确同意后才可修改 `settings.json` 或项目配置。Hook 不能代替模型调用 Skill；实际是否触发必须以新会话注入块和事件记录为准。

## 新会话自动检索（P1）

- `scripts/recall_hook.py` 是用户级 `UserPromptSubmit` hook：会话首轮用用户任务描述调用 `search_memory`，注入 ≤3 条候选、信号摘要与详情路径；不注入完整案例库，不替模型判定适用性。
- 触发边界：首轮必查；后续仅在有新任务信号、距上次超过冷却（默认 10 分钟）、未达单会话上限（默认 3 次）且 prompt 不同时再查；确认语与过短输入跳过。
- 路径与开关：`~/.ai-exp-lib/recall.json`（`casebook`/`top_n`/`cooldown_minutes`/`max_per_session`/`enabled`）或 `AI_EXP_LIB_CASEBOOK`；未配置时从 cwd 向上查找 `.ai-casebook`，再回退测试根下 `default` 库（`AI_EXP_LIB_TEST_ROOT`，默认 `~/.ai-casebook-test`，与 P2 默认写入库一致），最后回退 `~/.ai-casebook`（真实库，只读）。查询库与 P2 写入库不一致时，注入卡会给出提示（有命中注入时可见）。
- 只读与 fail-open：真实库只调用 search/parse；触发状态与事件日志只写 `~/.ai-exp-lib/recall/`；坏输入、库不可用、索引异常、无命中一律 exit 0，不阻断任务、不重试、不虚报命中。
- P1 是真实设置中的只读例外，但是否启用仍按 `AI_INSTALL_GUIDE.md` 取得用户明确同意；legacy `stop_gate.py`/`trigger_hint.py`/`hook_observe.py` 不进入默认设置。
- 验证口径：以会话 transcript 是否出现注入块、`events.jsonl` 是否有对应事件、模型是否读取候选详情并调整行动为准；脚本执行成功不等于模型已获得结果。

## 收尾自动沉淀（P2）

- `scripts/sediment_hook.py` 是用户级 `Stop` hook：Agent 完成响应后判断是否到实质任务边界，用 `decision=block` 注入一次「收尾沉淀检查」提醒，让模型继续完成 B 三问。`stop_hook_active=true` 直接放行防循环；短回复、无任务信号、已含「本次无需沉淀/已写入」结论、冷却期内、超单会话上限均跳过。
- 触发不等于写入：是否值得记、同根因还是新根因，仍由模型按「记忆行为（A/B）」与四道门判断；hook 不判断语义、不检索、不写库。
- `scripts/sediment.py` 是确定性写入管线：`probe` 查重；`create` 包 `manage_casebook create`；`append` 包 `manage_casebook update`。写入后必须复验「文件存在可解析、索引行存在、检索能命中」，复验失败按写入前快照回滚并报告失败阶段；只有 JSON `ok=true` 才算写入成功。
- 路径边界：`create/append` 只接受 v2 索引且位于 `AI_EXP_LIB_TEST_ROOT`（默认 `~/.ai-casebook-test`）之下的独立子库；拒绝真实库、legacy 库与测试根之外的路径。真实库继续只读，迁移为 v2 也不能绕过显式授权。
- 开关与状态：`~/.ai-exp-lib/sediment.json`（`enabled`/`casebook`/`cooldown_minutes`/`max_per_session`/`min_reply_chars`）；`casebook` 为空时不触发。状态与事件日志只写 `~/.ai-exp-lib/sediment/`，不保存回复正文。
- 失败披露：写入失败、被拒绝或复验回滚时，必须在回复中一行写明原因与草稿路径；不得把口头总结当已沉淀，不得绕过脚本手改案例或索引。
- 平台限制：Qoder 没有「任务语义已结束」事件，本 hook 用 `Stop` + 回复启发式判定边界，纯问答可能被提醒一次；这是触发层的近似，不宣称平台能识别任务语义。

## 历史经验使用反馈（P3–P4）

- 只回答「哪条经验被哪个会话读到、判断适用、实际采用并产生什么结果」；命中次数不是使用成功，不建报表或治理系统。
- `scripts/usage_feedback.py` 追加 JSONL：`case_id`、`casebook_key`、`session_id`、`retrieved`、`detail_read`、`applicability`、`adopted`、`action_changed`、`outcome`、`evidence`、`needs_review`、`finalized`、时间戳；未确认布尔字段为 `null`，结果未知为 `unknown`。
- Hook 只确定记录 `retrieved`；模型负责声明读取、适用、采用与结果，脚本只校验字段一致性。`adopted=true` 必须先读详情且判定适用；有效/部分有效/无效必须同时有行动改变和短证据；不适用不得记采用。
- 已采用但未验证时记 `unknown`，不得提前记 `effective`；`not_applicable` 是合法结果。`needs_review` 只标记待复核，本阶段不自动修改旧案例。
- `~/.ai-exp-lib/usage.json` 控制自动反馈：`enabled`/`mode`/`log_root`/`allowed_production_roots`/`test_root`/`partition`/`project`/`device_key`/`max_per_session`；默认缺省即不自动写入，加载配置不覆盖原文件。
- `mode=test` 保持 P3 边界：日志根必须位于测试根下的独立目录。`mode=production` 必须同时满足：位于用户目录下、与测试根不重叠、在 `allowed_production_roots` 显式允许列表中、与真实案例库不重叠；缺省允许根仅为 `~/.ai-exp-lib/usage`。
- 生产配置示例：`{"enabled":true,"mode":"production","log_root":"~/.ai-exp-lib/usage","allowed_production_roots":["~/.ai-exp-lib/usage"]}`。生产反馈日志独立于真实案例库和 P2/P3 测试证据。
- Global / Project / Device-local 使用不同日志分区；项目与设备只存哈希。项目案例不得落入 global；Device-local 缺少设备键时拒绝。证据 ≤240 字，敏感信息或绝对路径命中即拒绝。
- P1 在命中时写 `retrieved` 并提示阶段边界；P2 Stop 只对已检索且未明确 `detail_read=false`、未 `finalized` 的记录提醒，未读者可记 `detail_read=false + unknown + finalized` 正常结案；轻量回复跳过，`stop_hook_active=true` 放行防循环。提醒不是语义判定，模型不得为满足提醒而强制采用经验。
- 写入采用文件锁、失败回滚和写后读回复验；损坏、权限、磁盘或配置错误返回 `ok=false` 与 `error_code`，Hook fail-open 且保留诊断，不虚报成功。
- 真实案例库继续只读；反馈日志不得保存任务正文、查询词、完整工具输出或本机路径。记录成功以脚本 JSON `ok=true` 和 `show` 最新状态为准。

## 经验质量自适应与修正（P5）

- `scripts/experience_quality.py` 把已 `finalized` 反馈转为证据观察：同会话只取一次，`unknown` 不增信，`not_applicable` 不降质；有效/无效可信度区分单次、多次独立、部分有效、未验证、条件不明和可能过时。
- 独立验证同时受会话、环境键和证据引用约束：可用 `usage_feedback.py --environment-key <不含路径的环境标识>` 与 `--evidence-ref <实际证据包SHA-256>`；相同环境的重复结果不会因会话不同就自动算作完全独立证据，只有模型声明、没有证据引用的有效结果不计入已验证。
- 模型负责根因、范围、环境变化、矛盾和价值判断；脚本只负责证据关联、结构校验、版本追加、文件锁、原子写入、回滚、索引一致性和隐私隔离。不得用关键词计数或反馈数量直接改写正文。
- `review` 输出案例、真实反馈和 `assessment_template`；`apply` 接受模型结构化评估。部分有效可补充条件、有效步骤、未解决问题和缺失检查；多次独立无效才可评估 `superseded`；矛盾保留双方原文，不能区分范围时写 `unresolved`。
- 修正采用独立追加记录，保留关联反馈、前后版本、原因、条件、验证状态、时间和回滚入口；测试库状态迁移同步案例与索引，原始正文受保护哈希约束。
- P1 召回同时注入 P5 可信度、适用条件和未决矛盾；P2 Stop 自动观察新反馈，并对需要语义评估的记录提醒一次。提醒不等于自动改写，模型不得为通过提醒强制采用或补充。
- `~/.ai-exp-lib/quality.json` 控制 P5。生产配置必须 `mode=production`、`casebook_writes=false`，存储根在用户目录且显式允许；真实 Legacy 只保存独立评估，`application=evaluation_only` 表示修正安全待启用。
- 测试修正只接受 `AI_EXP_LIB_TEST_ROOT` 下的 v2 库，存储与案例库分离；Global / Project / Device-local 使用独立证据分区。回滚只针对当前修正，历史记录不删除。

## 参考

- `AI_INSTALL_GUIDE.md`：固定 Tag 安装、P1/P2 Hook、配置、核心组件与授权边界。
- `README.md`：能力、安装、使用与已知限制。
- `references/protocol-v3.4.md`：机器红线、事故触发、沉淀结构与验收细则；legacy 章节只用于读旧数据。
- `references/startup-prompt.md`：可直接粘贴的短版启动词。
- `references/examples.md`：假绿、白屏和测试库首案示例。
- `assets/incident_ledger_template.md`：可选事故现场清单。
- `assets/reflection_draft_template.md`：v2 案例草稿模板。
- `assets/env_doc_template.md`：本机环境文档模板（落到 `<案例库>/env.md` 使用）。
- `assets/casebook_seed/`：空案例库种子（v2）。

## 边界

- 不替代测试框架、CI 或代码审查。
- 不保证代码绝对正确；只要求验证过程真实、可复查、可追责。
- 全绿自测只证明闸门脚本工作，不证明目标项目已经修好。
- 覆盖编码与非编码故障排查；纯问答、纯解释和纯排版润色不进入完整闸门。
- 「使用了 Word/文档」不是触发理由；出现故障、损坏、反复失败或修复宣称才是。
- 不承诺平台级确定性自动加载；自动入口是模型识别加接线提示，回归以实际会话为准。
- A/B 判断仍由模型执行；P2 只用 Stop hook 触发收尾检查，不以 hook 代替语义判断。
- P3/P4 只记录经验使用反馈；命中、读取、采用、有效必须分开，真实库仍只读；反馈日志只写测试根或显式允许的独立生产根。
- P5 只根据真实反馈改善经验；语义判断归模型，确定性写入归脚本，生产 Legacy 修正保持安全待启用。
- 云同步只承诺脚本退出码、状态标记和重试上限，不承诺远端实时一致；远端是镜像不是备份。
- Hook 只触发，不改变语义；真实库保持只读，用户级只读召回与收尾检查 hook 需按安装指南授权启用，案例自动写入仍仅限测试库。
