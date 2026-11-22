# Changelog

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
