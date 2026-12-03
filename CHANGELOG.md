# Changelog

## v2.1.2 — 2026-12-03（台账去强制化与旧库适配版）

- **移除例外台账的默认强绑定**：`check_casebook.py` 不再默认加载 `docs/design/phase5-redline-exceptions.json`（v2.0.0 起发布包本就不含该文件；含 `legacy_redline: true` 案例的库此前会因台账缺失在写入管线的整库校验中报「例外台账不可用」并回滚写入）。台账改为显式 opt-in：仅当 `--exceptions <台账.json>` 显式传入（正式审批工具链）时才加载并强制校验；缺省行为下 legacy_redline 案例的长红线只产生 WARN，非 legacy_redline 案例的长红线仍为 ERROR（新案例质量规定不变）。`manage_casebook.py create` 的新案例校验同步移除台账参数。新用户与无台账库的读写管线不再依赖任何安装机器本地数据。`check_casebook --selftest` 新增防回归项：legacy_redline 长红线无台账只告警。
- **配套文档**：AI_INSTALL_GUIDE 7.4 改写为「台账显式 opt-in」语义。

## v2.1.1 — 2026-12-01（WorkBuddy 接线文档版）

- **AI_INSTALL_GUIDE 7.3 新增 WorkBuddy 平台接线实测记录**：hooks 配置在 `~/.workbuddy/settings.json`（Claude Code 兼容格式，实时生效）；Stop 不保证携带 `last_assistant_message`，`sediment_hook.py` 对缺失字段 fail-open 跳过。2026-12-01 WorkBuddy 桌面版实测：P1 注入候选卡与 P2 收尾提醒均成功，hook 脚本无需平台适配。
- **7.4 当时口径（已被 v2.1.2 取代）**：`docs/design/phase5-redline-exceptions.json` 定性为安装机器本地数据，含 legacy_redline 案例时为写入管线硬依赖——该硬依赖在 v2.1.2 改为显式 opt-in 后移除。
- 仅文档变更，无脚本改动。

## v2.1.0 — 2026-11-27（更名版）

- **Skill 更名 ai-dev-gate → ai-experience-library（AI Experience Library，中文名 AI 经验库）**：产品定位随 2.0 架构书转向经验记忆系统，「闸门（gate）」不再代表产品主体。同步更名的衍生命名：环境变量前缀 `AI_DEV_GATE_*` → `AI_EXP_LIB_*`；运行时状态目录 `~/.ai-dev-gate/` → `~/.ai-exp-lib/`（旧目录保留作备份）；AGENTS.md 注入块标记与 Hook 注入文案前缀同步更新；Gitee 仓库与 git remote 更名为 gitee.com/lucze/ai-experience-library。数据目录 `.ai-casebook/`（案例库）命名不变，与 Skill 名明确分层。历史案例正文、审计报告与历史 CHANGELOG 条目按事实照录不回改。
- **发布元数据统一到 v2.1.0**：README、AI_INSTALL_GUIDE、CONTRIBUTING 中残留的「当前版本 v2.0.2 / 从 v2.0.2 Tag 安装」指示全部更新为 v2.1.0。此前照 README 指示从 `v2.0.2` Tag 安装会得到内部仍名为 ai-dev-gate 的旧版，且安装到 `~/.qoder/skills/ai-experience-library` 目录时 `check_skill.py` 的「name 与目录名一致」检查必红；`v2.1.0` Tag 发布后该不一致消除。
- **分发包内容确认**：包不含 `docs/`（设计文档、迁移台账、测试报告均不随包分发）与 `scripts/__pycache__/`；`test_redline_rules.py`、`check_platform.py` 对台账与历史日志的引用保持「缺失即 SKIP」，`check_all` core 全绿。

## v2.0.2 — 2026-11-27（查询回退一致版）

- **消除「写 A 查 B」配置陷阱**：`recall_hook.resolve_casebook` 无显式配置时的回退顺序由「项目向上 `.ai-casebook` → 真实库 `~/.ai-casebook`」改为「项目向上 `.ai-casebook` → 测试根下 `default` 库 → 真实库」。测试根与 sediment.py 同用 `AI_DEV_GATE_TEST_ROOT`（默认 `~/.ai-casebook-test`），真实库回退支持 `AI_DEV_GATE_REAL_CASEBOOK` 覆盖。默认回退目标与 P2 默认写入库一致，自动写入的经验开工会查到；显式配置无效仍返回无库，不静默回退。
- **读写不一致可见化**：注入卡新增一致性提示——查询库与 P2 写入库（`AI_DEV_GATE_SEDIMENT_CASEBOOK` 或 `sediment.json` 的 `casebook`）不一致、或自动回退到真实库时，提示「新沉淀的经验可能查不到/不在本库」；无写入配置不误报，检测失败 fail-open 不阻断。`recall` 事件日志新增 `source` 字段（explicit/project/test-fallback/legacy-fallback）。
- **P5 质量闭环同步受益**：`sediment_hook` 的质量提醒复用新解析顺序，自动指向写入库。
- 自测新增 10 项反向验证：回退顺序逐级红绿切换（删 default 库转 legacy 回退）、项目库优先、显式无效不回退、一致性提示出与不出、env 指定写入库参与比对、无配置不误报；另修复注入卡 `notice` 变量被循环变量遮蔽导致一致性提示失效、P5 提示重复渲染的问题，并加防回归断言。真实管道端到端验证四场景（test-fallback 注入 default 库、legacy-fallback 带警告、无库不注入、显式不一致带警告）全部通过。`recall_hook` 自测 28 项全绿、`sediment_hook` 自测全绿。SKILL.md 与 AI_INSTALL_GUIDE 同步回退顺序说明。
- **发布方式**：正常提交并创建 Tag `v2.0.2`；旧 Tag 按发布原则不移动、不覆盖。

## v2.0.1 — 2026-11-26（仓库瘦身与开工环境文档闸门）

- **移除非 Skill 必需的提示词文档**：删除仓库根的 `ai-dev-gate2.0主控提示词.md` 与 `ai-dev-gate2.0架构.md`。二者是历史主控提示词/架构备忘，不属于 Skill 交付内容；仓库定位回归「真实验证 + 事故记忆 + 错误沉淀」三主线。内容备份保留在作者本地，不随包分发，仓库内无任何引用断链。
- **开工环境文档闸门**：开工查库新增一步——陌生机器首次开工、环境相关报错或环境可疑时，先查本机环境文档 `<案例库>/env.md`（默认 `~/.ai-casebook/env.md`），核对编译器/解释器位置与版本、已装 Skill 及作用等关键项是否漂移，发现漂移当场更新；文档缺失时先按新增模板 `assets/env_doc_template.md` 写一份最小版再继续干活。环境文档定位为手工维护的设备手册：不走 sediment 写入管线，不参与案例账目，不随 Skill 分发。
- **发布方式**：正常提交并创建 Tag `v2.0.1`；旧 Tag `v2.0.0` 按发布原则不移动、不覆盖，仍携带被移除的两个文档，需要干净内容请从 `v2.0.1` 安装。
- **测试适配（修复成功后保留）**：docs/ 测试报告移除后，`test_redline_rules.py` 与 `check_platform.py --selftest` 中引用 `docs/design/phase5-redline-exceptions.json`、`docs/test/real-adherence-log.md` 的检查项改为文件缺失时 SKIP；`check_platform` H6 收窄为只拦旧 legacy hook（`trigger_hint`/`hook_observe`/`stop_gate`），用户级按安装指南合法接线的 P1/P2（`recall_hook`/`sediment_hook`）不再误报。`sync_memory.py --selftest` T11 的 git 超时预算由 1 秒放宽到 5 秒（本机 git fetch 实测 1.7–2.3 秒，1 秒预算与 conflict 判定无语义关联）；T3 超时路径用例不变。三脚本复跑均为全 PASS。

## v2.0.0 — 2026-11-26（记忆闭环与正式发布版）

- **P0 只读与迁移边界**：真实 Legacy 案例库保持只读；受控 manifest、staging、审批和切换组件齐备，真实库切换与生产写入不因发布而自动放开。
- **P1 自动检索**：新增用户级 `UserPromptSubmit` Hook `recall_hook.py`，首轮及后续受控检索历史经验，注入少量候选、信号与详情路径；真实库只读。
- **P2 自动收尾沉淀**：新增 `Stop` Hook `sediment_hook.py` 与确定性管线 `sediment.py`；Hook 只提醒，写入由模型判定后经 `probe/create/append` 执行，写后复验失败回滚；自动写入只限测试根下的 v2 库。
- **P3/P4 使用反馈**：新增 `usage_feedback.py`，区分检索、读取、适用、采用、行动改变和结果；测试/生产日志分区、路径与隐私隔离，默认不写生产日志。
- **P5 经验质量闭环**：新增 `experience_quality.py`，支持证据观察、结构化评估、受控修正与回滚；生产 Legacy 保持 `evaluation_only`。
- **正式交付文档**：README 更新到 v2.0.0；新增 `AI_INSTALL_GUIDE.md`，固定从 `v2.0.0` Tag 安装，完整列出 P1/P2 Hook、配置、核心组件和授权边界；协议、启动词、示例与种子文档清除失效链接和旧写入流程。
- **仓库卫生**：`.gitignore` 增加真实案例库、个人日志、设备信息、测试数据和密钥的忽略规则；真实案例库与本地运行数据不随包分发。
- **发布方式**：提交包含已完成的 P0–P5 成果，创建正式 Tag `v2.0.0`，正常推送现有 Gitee 仓库；不强制推送、不覆盖远程历史或已有 Tag。

## v1.5.0 — 2026-11-25（触发机制与双 Hook 接线版）

本版汇总 v1.4.0 之后的所有「未发布」批次；重点为自动触发、Stop/UserPromptSubmit 双 Hook 接线与安装版同步验证。

- **双入口与加载触发**：SKILL.md 元数据改为「命中即主动加载」，新增「触发判定」章节（P0–P5、轮次口径、负向范围、跳过边界、触发后首要动作）；`when_to_use` 不再把「调试超两轮」写成收尾沉淀。
- **协议拆分**：3.2 拆成「加载触发（立即）」与「沉淀触发（收尾）」，原 5 条沉淀条件全部保留；4.1 增加 UserPromptSubmit 通道；新增 4.3「用户要求跳过」的可豁免/不可豁免边界；S5 增加「操作成功不等于问题解决」与 Word/DOCX 最终交付物验收要求。
- **Stop hook**：增加诊断式完成宣称（根因是/根因找到/找到原因/已解决）；自测 31/31、管道 8/8 全绿。
- **元数据校验**：`check_skill.py` 增加自动触发短语、`when_to_use` 主动加载、触发判定章节断言；新增 `--installed` 源包/安装副本只读漂移检查（差异只报告，不覆盖）。
- **触发提示通道**：新增 `scripts/trigger_hint.py`（UserPromptSubmit 触发卡，默认每轮注入；失败/重试信号按工作目录累计升级；坏输入 fail-open）；`wire_install.py` 新增 `--with-prompt-hook`，与 `--with-hooks` 一样必须使用者明确同意并备份 settings.json。
- **实际会话 A/B**（中性工作区、同模型、同提示、只读）：同一 Word 三轮故障提示，旧描述探针未加载 Skill，新描述探针加载；纯排版负向未加载。探针已删除。
- **部署与接线验证**（2026-11-25）：安装版与源包 27 个文件一致，`check_all.py` 退出码 0；独立新会话实测 UserPromptSubmit 注入基础卡/强制卡，纯排版未加载 Skill；Stop 缺三节 exit 2、带三节 exit 0、坏输入 fail-open；案例库未被写入。

## 未发布评审缺陷修复版 — 2026-11-25

- 按《ai-dev-gate-评审报告-20261124》修复 P0/P1/P2/P3 全部缺陷；每条先复现红再修绿，独立驱动存于项目目录（不入包、不入案例库）。
- **P0 F-12-01**：`stop_gate` 把裸「完成/已完成/完成了」纳入强宣称（否定式「未完成」与时序用法「完成后」排除）；`check_report_sediment` 同步口径并新增回归项。
- **P2 F-12-02**：讨论标记词出现在代码块、行内代码、引号或整行引用里时不再豁免弱宣称（`strip_quoted` 只保留本轮自己的陈述）。
- **P0 F-12-04/F-71**：隐私扫描对 UTF-8 BOM、UTF-16（BOM 或 NUL 触发 LE/BE）与 Base64（标准/URL-safe、多行分段、两层嵌套、大小写与空白拆分）形态做解码复扫；超过 2MB 的文件不再整份跳过解码，改按候选数与解码字节预算限制；编码后的令牌、个人信息和机器路径不再绕过上传闸门。加密/压缩等形态与超出预算的超大文件在文档中如实声明不保证识别。
- **P1 F-61**：`run_git` 超时终止整棵进程树——Windows 用 Job Object（kill-on-close），POSIX 用 `start_new_session`+`killpg`；git 输出改临时文件，避免孙进程扣住管道使墙钟等于孙进程寿命。实测 timeout=3 由 25.4s 降至 6.5s、无残留进程；扩展验证确认失败后无孤儿、无临时目录残留、本地案例库哈希不变、状态标记待备份。POSIX 分支本机（WSL 不可用）未实测，仅静态核对。
- **P2 F-12-05**：`hit --note` 多行说明归一化为单行，相同说明不再因拆行绕过判重；单行/多行/前后空白/换行写法差异均判重复，不同说明（含前缀包含）不误并、不提前转正。`check_casebook` 与迁移收尾校验正式编号唯一性；编号分配避开索引中出现过的号。
- **P2 F-21**：`check_skill --release` 拒绝 `.git`、`.idea`、`__pycache__`、`*.pyc/*.pyo`、`*.tmp/*.bak*/*.log`，输出文件数；按发布规则打包、解压后复跑 `--release` 全绿并核对文件数；混入缓存或日志会报红。
- **P2 F-402/F-403/F-801/F-805**：README/SKILL/示例/`init_casebook` 声明「命令在 Skill 根目录执行」前提，并新增异地 cwd 全生命周期验证（初始化、账目、建稿、报告、禁词、结构、选择、接线、迁移）；`setup` 非交互 EOF 转为带 `--repo`/`--confirm-private` 指引的业务错误，不吐 traceback；手册测试计数与 zip 口径校正，`verify_refinement.py` 的草稿自测断言改为计数自适应；create/promote/migrate 的编号冲突与重复检测补齐。
- **P3**：README 演示输出改为真实「（全文）」文案；关键术语首现补解释；fail-open 边界写入能力表、边界节、`stop_gate` docstring，坏输入在 stderr 留痕；README 目录树补 `migrate_casebook_ascii.py`；删除冗余 `.gitkeep` 与源码树 `.pyc`；`wire_install` 的 settings 备份改字节复制并在复制前后核对 SHA-256，失配停止写入，可用备份字节级还原；`check_skill` 新增「加载目录同名 Skill 副本」与「包内嵌套 `SKILL.md`」机械检查；全部脚本补齐 stderr 的 UTF-8 重配（管道读取不再出现 GBK 乱码）。
- 扫描器健壮性：邮件正则改为限长本地段 + 前置排除 + 必含 `@` 预过滤，避免无 `@` 的大文件发生灾难性回溯（2MB 样本由 60 秒以上降至 0.5 秒）；扫描框架异常向上抛出，备份失败关闭（fail-closed），不静默放行。入口脚本禁止写字节码并传递给子进程，跑完整闸门不再在源包生成 `__pycache__`。
- 验证：manage 自测 37/37、云端 52/52、check_casebook 9/9、check_skill 8/8、stop 自测 26/26+管道 7/7、迁移 11/11、报告 GREEN、禁词 GREEN；独立驱动：隐私编码矩阵 38/38、进程树 10/10、note 矩阵 6/6、环境/发布矩阵 23/23、stop 宣称矩阵 26/26、文档一致性 21/21；`check_all.py` 全绿。

## 未发布P2修复版 — 2026-11-24

- 按实跑审查报告修复 P2 共 6 条（3.6 test_local 逃逸口经补测确认自测必需，保留不修）；每条先复现红再修绿，驱动存于项目 `audit_assets/`（不入包）。
- `promote` 编号替换改词边界正则：D-100 与 D-1000 共存时不再改坏邻号标题，跨案例引用仍正确更新（此前被编号一致性检查拦下回滚，合法转正无法完成）。
- `hit` 判重改受管变体条目精确比对：「复发」不再被「第一次复发」子串误拒；完全相同说明仍拒绝重复计数。
- 健康行语义变更（经使用者确认）：`discard` 时 Y 回退 1，激活「X>0 而 Y=0 视为沉淀失败」既有规则——空转建丢在丢最后一条草稿时被账目硬红拒绝并回滚；协议、种子维护规则、README、贡献指南、示例同步「Y 回退」口径。历史账本不受影响。
- `Transaction.commit` 失败时清理已写 `.tmp` 临时文件，回滚不再留残渣。
- manage 六处子进程补 timeout：账目校验 60 秒（超时回滚）、云端备份 300 秒（超时返回待备份退出 2）、自测辅助 60–120 秒。
- 云端单次 git 操作超时可经 `AI_DEV_GATE_GIT_TIMEOUT` 环境变量调整（默认仍 20 秒），非法值显式报错不静默兜底。
- `check_skill` 绝对路径扫描从仅 `.md` 扩到全部文本文件（含 .py/.json 等），先 strip URL 防误报；家目录模式与自测样本改拼接构造避免扫描器自匹配；新增 `--selftest`（探针注入见红/移除复绿 2 项）并接入 `check_all`。
- 验证：manage 自测 34/34、云端 47/47、check_skill 自测 2/2、账目 8/8、迁移 10/10 PASS；P2 驱动 7 项红→绿对照齐全；`check_all` 全绿。

## 未发布审计修复版 — 2026-11-24

- 按实跑审查报告修复 P0+P1 共 15 条；每条先复现红再修绿，验证驱动存于项目 `audit_assets/`（不入包）。
- 云端：state 文件名随配置派生（多设备不再互踩）；备份先冻结快照再扫描上传（扫描后注入的密钥不进远端）；锁竞争报业务错误而非 PermissionError；`compact_error` 补 token@host、token=、gho_/sk- 等脱敏形态。
- 隐私扫描漏检矩阵 18/18 命中：gho_/ghs_/ghu_、sk-ant-/sk-proj-、+86 手机号、身份证、UNC 路径；机器路径扫描去掉扩展名白名单门槛（.log/.vue/无扩展名都查），URL 先剥离防误报。
- 两道完成宣称闸同口径：`stop_gate.has_completion_claim` 共享给报告检查器；强宣称词必拦，弱宣称词在讨论语境放行；报告检查改全文判定，不再按标题切节漏检。
- `check_casebook.py` 新增正文编号一致性校验（标题编号必须等于文件名编号，C-/D- 同查）与 `--selftest`（8 项，含篡改见红）；转正裸替换造成的邻号损坏现在会被账目校验拦下并整体回滚。
- `check_all.py` 账目项改用自测与种子，新机器无真实案例库也全绿（实测空 HOME 模拟）。
- `manage_casebook.py`：对账行改追加式保留历史（剔除种子占位尾部）；本地写入闸门与云端统一路径口径（先剥 URL 再扫，正斜杠盘符拒绝）。
- 接线命令块补 `check_report_sediment.py` 与 `check_forbidden_patterns.py` 两步；CHANGELOG 旧条目勘误 verify_refinement.py 实际位置。
- 文件名统一 ASCII：`00_索引.md→00_index.md`、`维护规则_结构条款.md→Rules_Structure.md`、`playbooks/00_手册索引.md→00_playbooks_index.md`、`手册.md→manual.md`；仓库、种子、脚本引用与文档全改，发布包不再与仓库分裂。
- 新增 `scripts/migrate_casebook_ascii.py`：旧中文案例库一次性迁移（重命名 + 重写 md/资产脚本里的引用与标题），`--dry-run` 预览、新旧名并存即中止；自测 10/10，真实库副本迁移后账目 31/31 全绿、旧名零残留。真实库迁移须使用者确认后执行。
- 验证：manage 25/25、cloud 42/42、check_casebook 8/8、迁移 10/10、报告 5/5、stop 13/13+管道 4/4；`check_all.py` 全绿。

## 未发布隐私扫描覆盖修复 — 2026-11-24

- 修复隐私扫描器两层覆盖盲区：`TEXT_EXT` 白名单不含 `.js` 等代码文件（整个文件不被读取）；盘符路径正则只匹配反斜杠，正斜杠盘符形态即使在 `.md` 里也漏检。
- `windows-abs-path` 正则改为同时匹配两种斜杠，并用后顾断言排除 `http://`、`file://` 等 URL scheme 的误报；`TEXT_EXT` 扩充常见代码/配置/文本扩展名（.js/.ts/.c/.h/.lua/.sh/.ps1/.bat/.toml/.ini/.xml/.html 等）。
- 云端自测新增 3 例回归：.js 正斜杠盘符路径被命中、反斜杠盘符路径仍被命中、URL 与 file:// 不误报；28/28 PASS。
- 实测：新扫描器在真实案例库中抓出案例变体里的字面盘符示例（改占位写法后复扫通过并完成备份）；`check_all.py` 仓库与安装版均全绿。
- 介绍同步：README 只保留稳定介绍与用法，移除「本轮更新」节并指向 CHANGELOG，「它做什么」补云端备份条目；README/SKILL/协议 3.8/空库维护规则的隐私扫描口径统一为「含代码文件、双斜杠盘符匹配、URL 不误报」。

## 未发布选择闸门版 — 2026-11-24

- 修复「必须询问云端备份」只有 prose 没有机械兜底的漏洞：安装方跳过询问、只在收尾附注状态时，没有任何检查会变红。
- `cloud_casebook.py` 新增 `choose local`：把使用者「纯本地」选择写入 `cloud.json`（choice=local）；`setup` 同步记录 choice=平台；`validate_config` 接受无仓库的纯本地选择形态。
- `status` 三态：无选择记录输出 `CLOUD NO CHOICE RECORDED` 并退出 3；已选纯本地退出 0；已配置按同步状态输出。未配置 `backup` 仍本地放行（退出 0），措辞区分无选择与已选纯本地。
- `stop_gate.py` 增加选择闸门：完成宣称且本机无选择记录时退出 2 拦截，提醒向使用者提供选项并用 choose/setup 记录，不得代替选择；记录后不再拦截。支持 `AI_DEV_GATE_CONFIG` 环境变量隔离自测。
- SKILL、协议 3.8/4.1/4.2、启动词（20 条）、接线命令块（9 条）、README 安装提示词/云端节/工具边界、贡献指南同步；安装后汇报要求选择已记录。
- 验证：云端自测 25/25 PASS（新增无选择退出 3、choose 记录、choose 后退出 0、拒绝覆盖仓库配置、旧配置兼容、未配置放行）；stop_gate 自测 9/9、管道自测 4/4 PASS（含带三节无选择拦截、GBK 环境）。

## 未发布云端备份版 — 2026-11-24

- 新增 `scripts/cloud_casebook.py`：支持 GitHub/Gitee 专用仓库配置、快照备份、状态查询、显式恢复和停用；配置与状态外置，不保存访问令牌。
- 备份使用独立 Git 工作区，上传前校验案例账目并扫描整个案例库的密钥、个人信息和机器绝对路径；推送后核对远端提交，禁止强推。
- `create / hit / promote / discard` 在本地写入成功后自动备份；云端失败保留本地数据、标记待备份并返回退出码 2。直接改手册或资产后需显式运行 `backup`。
- 恢复先克隆并校验远端快照；目标已有案例库时先整体移走备份，明确加 `--yes` 后才替换。远端与本地同时变化时停止并报告冲突。
- 安装提示词、SKILL、协议、启动词、README、贡献指南、接线命令块和空库维护规则同步云端选择、隐私、失败与恢复边界；`check_all.py` 纳入云端自测。
- 云端核心自测 19/19 PASS，覆盖地址校验、隐私拦截、幂等、变更与删除同步、断网重试、冲突、恢复保护、子目录隔离和写命令接入；测试只使用临时裸仓库。
- 加固 Windows 换行保留、禁用提交签名、恢复备份名微秒唯一、推送拒绝归类为冲突；恢复失败写入状态，未确认覆盖不污染同步状态。
- 验证：`check_all.py` 完整发布闸门全绿（结构、真实案例库与空库种子账目、受管写入 23/23、云端 19/19、三节报告、禁词扫描、Stop hook 管道、接线 dry-run）；全程不访问真实账号。

## 未发布自动转正版 — 2026-11-24

- 新增 `scripts/manage_casebook.py`：新建草稿计 1，后续同形状命中必须附变体说明并加 1；第 2 次保持草稿，第 3 次自动转正，不足 3 次可人工转正或丢弃。
- 自动转正同轮更新 C- 编号、正式详情、五列索引、草稿区、对账行、健康行、转正链和 D→C 引用；预检、落盘或独立账目校验失败时非 0 退出并回滚。
- `check_casebook.py` 新增草稿计数、命中记录和草稿数校验；旧草稿无计数仍兼容，但不得自动猜测历史次数。
- 协议、启动词、README、贡献指南、空库模板和安装接线同步新流程；`check_all.py` 纳入自动转正自测。
- 验证：`manage_casebook.py --selftest` 23/23 PASS，覆盖自定义短名、引用更新、编号不复用、重复形状和失败回滚；真实案例库与空库种子账目检查全绿。
- 本轮不提升版本号，协议文件名仍保留 `protocol-v3.4.md`。

## 未发布提纯版 — 2026-11-24

- 删除通用开发方法论、成本控制、安全分发、批量内容生成等非主线章节；相关材料先归档到 Skill 外部，供以后创建其他 Skill 使用。
- 保留并精简 README、CONTRIBUTING、CHANGELOG、安装接线、案例创建示例和核心判据；只删除“0% 数据清理”无关示例。
- README 新增详细工作流程，覆盖一次性准备、开工查库、验证判据、真实验证、排障重查、三节三问、两层知识落库、空库首案和工具边界；SKILL.md 保持精简触发入口。
- 删除 `scripts/verify_exemption.py` 与轻量任务豁免；未命中事故触发时直接写“无新坑”，不提供绕过收尾的正式豁免。
- 保留 `scripts/check_skill.py`，继续用于重新发布前的结构、密钥和绝对路径检查。
- 空案例库种子改为 `0 = 0`、`X=0 / Y=0 / Z=0`，新用户初始化后不再需要手工修复占位账目。
- `check_all.py` 移除豁免矩阵，保留结构检查，并加入空库种子账目、Stop hook 真实管道自测与安装接线 dry-run。
- `check_skill.py` 保留并加强：校验安装接线脚本、异常控制字符和旧豁免脚本不存在；修复传入其他源目录时仍扫描脚本所在目录的问题。
- 验证：`check_all.py` 全绿；可重跑的 `verify_refinement.py` 达到 20/20 PASS，覆盖临时空库初始化、拒绝覆盖、坏账、缺资产、缺三节、静默成功、dry-run、控制字符和旧脚本负向检查；`git diff --check` 通过。（勘误 2026-11-24：`verify_refinement.py` 存于案例库 `playbooks/ai-dev-gate/assets/`，不在本包内；此处原表述易误读为包内脚本。）
- 本轮不提升版本号，协议文件名暂保留 `protocol-v3.4.md`，避免破坏现有引用。

## v1.4.0 — 2026-11-22

操作知识层：案例库从「只存形状」升级为「形状 + 操作知识」双层，同项目续作可快速复用，跨项目仍可借鉴思路。

- 协议新增 S14「操作知识固化」与 9.8 playbooks 条款：任务产出可复用操作知识（逆向格式规格/密钥链/工具路线/验证过的脚本）时，收尾固化到 `~/.ai-casebook/playbooks/<项目名>/`（手册.md + assets/ 拷贝，不引用工作目录）并登记手册索引；结论逐条标证据等级【实测】/【推算】/【未决】，禁裸结论、禁推算冒充实测；续作发现手册过期同轮修订并降级标注。
- S13 与阶段一第 5 条扩展：开工查形状索引的同时查 `playbooks/00_手册索引.md`，命中本项目手册先读手册再定方案；9.2 资产节要求附手册路径（只附工作目录路径不算）。
- 维护规则新增第八节（手册结构/索引五列/正文模板/资产拷贝/证据等级/不跨项目迁移/机器校验/更新纪律）；详情模板加可选「操作知识」指针行，案例与手册互指；存储结构树补 playbooks/。
- check_casebook.py 新增第 8 项：手册索引↔手册文件断链、孤儿手册目录、案例/草稿 playbooks/ 指针存在性；playbooks/ 缺省跳过（向后兼容）。反向验证两路实测：手册改名→6 项红退出 1、孤儿目录→1 项红，恢复后全绿（首跑还抓出指针正则吞反引号的尺子 bug，已修）。
- startup-prompt 增至 26 条（新增【沉淀·操作知识层】第 26 条，第 25 条补查手册）；wire_install 命令块开工节加查手册、收尾节加固化条款（重跑旧块自动升级）；SKILL.md S 层 13→14 条、五步工作流与案例库怎么用同步；README 修正过期计数（红线 12→14、草稿 4→9）。
- 示范落地：作者本机建 `playbooks/slotbound/` 手册（SBDAT008 容器格式与密钥链、LuaJIT dump 反直觉事实、native 保护层与编译路线接受/拒绝矩阵、环境坑、未决疑点）+ 16 项脚本/证据资产拷贝；C-031/D-009/D-011/D-012/D-013 加操作知识指针。
- 动机：第二轮黑盒复测（同项目续作）开工查库已生效，但案例只有蒸馏形状——容器格式/密钥链/编译路线/脚本全在被删的工作目录里，续作从零重逆向且重复踩坑；入库结论还把推算冒充实测（D-009 修正、事故草稿 D-013）。形状层蒸馏对跨项目迁移是对的，对同项目续作是错的；操作知识层补这个缺口。

## v1.3.0 — 2026-11-22

读侧接线：把「收尾会沉淀」补全成「开工会查库」，沉淀循环闭合。

- 协议新增 S13「开工先查库」与阶段一第 5 条「开工查库」：动手前读索引全文一次、按项目/关键词检索 cases/ 与 _drafts/、命中详情读完再定方案、方案写明命中编号或「已查，无匹配」；调试中踩环境/工具坑先回索引对形状，已录的坑不许试错第二轮。九章引言补「写侧三道锁 + 读侧 S13」闭环表述。
- SKILL.md：description/when_to_use 增「接到新任务准备动手」触发时机；何时使用、五步工作流第 1 步、案例库怎么用、快速开始第 5 步同步；S 层红线 12→13 条。
- startup-prompt 增至 25 条：新增【沉淀·读侧】第 25 条（开工查库动作口令），原 1–24 条与编号未动。
- wire_install.py 命令块加「开工强制查库」节（与收尾闸门同块，重跑旧块自动升级）；README 接线节同步，并如实标注 Stop hook 边界——只验三节关键词在场，不验沉淀动作真伪，实质审查靠 check_casebook.py 与用户裁决。
- 动机：黑盒复测（提示词不含 skill 名）实测——写侧经 Stop hook 两次拦截后完成真实沉淀（D-010 + C-002 变体 + 反向验证），但开工无任何查库触发通道，同日同项目 5 条已录记录被整批跳过、pyenv/GBK 坑重复试错，直到用户点名才查库。三层接线原先全接在收尾，读侧是保证注入通道的缺口。
- 测试：读侧接线测试 10 项断言全绿（两节在场、幂等、原内容保留、旧块升级、dry-run 不落盘）；stop_gate --selftest 与 --selftest-pipe 复跑全绿；check_all 全绿。

## v1.2.0 — 2026-11-22

安装接线：把「装上 skill」升级成「闸门真生效」。

- 新增 `scripts/wire_install.py`：安装后一键向项目根 AGENTS.md 幂等写入收尾强制命令块（保留原内容、标记块可重跑更新）；`--with-hooks` 经使用者明确同意后向 settings.json 的 hooks.Stop 追加兜底（写前备份、只追加不覆盖、重跑去重）；`--dry-run` 只打印不落盘；支持用户级/项目级 settings。
- 新增 `scripts/stop_gate.py`：Stop 事件机械兜底。最后一条助手消息含完成宣称（已修复/验证通过/全绿等）却缺「新坑/旧线/资产」三节时退出码 2 阻止停止、stderr 注入收尾提醒；`stop_hook_active=true` 放行防无限循环；坏输入一律放行不阻塞主流程；`--selftest` 六条正反例。stdin 读原始字节显式按 UTF-8 解码——Windows 重定向 stdin 默认 GBK，会把 UTF-8 中文宣称变乱码导致闸门静默放行（发布前端到端实测抓出）；`--selftest-pipe` 在强制关闭 UTF-8 模式的子进程里走真实 stdin 管道回归此坑。
- SKILL.md 新增「安装与接线」节：写明平台不自动执行 skill、三条保证通道按强度排序、安装方（含替用户安装的 AI）必须执行接线步骤；快速开始去掉「按描述自动触发」的保证性措辞。
- README 快速开始增「4. 接线」步；在场性边界改为三层通道表述；目录结构补两个新脚本。
- 动机：2026-11-22 实测事故——skill 已安装、记忆有规则，长任务收尾仍未触发沉淀，靠用户提醒才补（作者库 C-029 变体）。规则存在≠规则会被执行；hook 命令用安装时解释器绝对路径，规避 pyenv shim 漂移。
- 测试：stop_gate 自测 6 例 + 管道自测 3 例（GBK 默认环境）+ 接线集成测试 17 项断言全绿（含幂等、备份、原配置保留、dry-run 不落盘）；settings 登记命令原样端到端实测 exit=2 拦截生效。

## v1.1.2 — 2026-11-07

- 修复 `check_forbidden_patterns.py` 的 S2 漏检：`js-catch-return-true` 正则强制 catch 带参数括号，ES2019 可选绑定 `catch { return true }` 逃过扫描；改为可选括号，并在 `--selftest` 增加带参数/无参绑定两条独立断言。
- 启动词第 24 条补「【沉淀·压缩恢复】」小节头：同时满足「紧随第 23 项」与「归入沉淀」两个约束，原 1–23 项与编号顺序均未改动。
- 新增 `assets/external_case_ids.txt` 放行清单：协议内置的 25 个作者库编号在本地缺失时不再判断链，空案例库也能全绿；不在清单内的编号引用仍报红。README/SKILL 补空库起步说明与出处分界。
- 来源：v1.1.1 黑盒逐项测试（T2/T3）与发布前审计发现，非 v1.1.1 授权范围，单独成版以便追认或回退。

## v1.1.1 — 2026-11-07

- 上下文压缩恢复补丁：startup-prompt 新增第 24 条（压缩后重读约定+重申三道锁，判据计数无法核对时疑罪从有）；协议 9.1 新增「计数判据适用性」段（计数以文件痕迹为准，不以会话记忆为准）。
- 动机：上下文压缩会物理性摧毁 9.1 判据的计数证据（历史轮次被摘要），属 P2 在场性缺口的压缩面。

## v1.1.0 — 2026-11-04

案例库外置与文档边界补齐。

- 案例库唯一真源改为 `~/.ai-casebook/`，skill 包不再携带案例数据。
- 新增 `scripts/init_casebook.py` 与 `assets/casebook_seed/`：一条命令生成空骨架；已存在不覆盖，`--force` 才重建。
- `check_casebook.py` 默认校验 `~/.ai-casebook/`，新增 `--casebook <path>` 覆盖；目录缺失退出非 0 并给 init 提示。
- 路径引用全量改为用户级语义；`check_skill.py` 改为断言包内不应存在案例库，并把 init/seed 纳入必需文件。
- README 增「在场性边界」「转正裁决人」两节；协议九章正文未改，仅更新头部路径注释。

## v1.0.0 — 2026-11-04

首个开源版本。

- 新增标准 skill 结构：`SKILL.md` + `references/` + `scripts/` + `assets/`。
- 协议 V3.4 移入 `references/protocol-v3.4.md`；新增 `references/startup-prompt.md`（23 条启动词）与 `references/examples.md`（四个 worked example）。
- 案例库随 v1.0.0 包分发（31 条正式案例 + 4 条草稿）；项目名、账号、岗位号、表名、内部路径已脱敏。
- 新增 `scripts/check_skill.py`（结构/密钥/绝对路径）、`scripts/check_forbidden_patterns.py`（S2 禁词扫描）、`scripts/check_all.py`（一键全检）。
- 现有 `check_casebook.py` / `check_report_sediment.py` / `verify_exemption.py` 适配新目录结构，支持跨平台运行。
- 新增 `README.md`、`LICENSE`（MIT）、`CONTRIBUTING.md`、`.gitignore`。

### 协议 V3.4 历史

- 2026-10-26：D-001 自动转正为 C-028（测量工具先自检）。
- 2026-10-27：D-004 转正为 C-029（全绿收尾漏掉沉淀自检）；新增 S12「批次收尾先过 9.1」与 9.2 落点判据。
- 2026-10-27：D-002/D-003 转正为 C-030/C-031；建立 §I「引用与存在/自证与实证」。
- 2026-10-27：补 9.7 反向验证 `verify_exemption.py`；新增 S12 报告扫描器 `check_report_sediment.py`；`check_casebook.py` 增转正链与 `*变体*` 小节校验。
