# ai-dev-gate

一个用于AI 辅助开发用的质量闸门与事故记忆的skill。
> AI-assisted development quality gate and incident memory. It makes “not verified” impossible to disguise as “verified”。

它不教 AI 通用开发方法，只盯住三件事：

1. **真实验证**：完成宣称必须有真实运行、解析结果和反向验证。
2. **事故记忆**：开工先查案例库和操作手册，避免重复踩坑。
3. **错误沉淀**：错误必须落到案例草稿、既有案例变体或操作手册。

---

## 为什么需要它

AI 编程助手常见的失败不是“不会做”，而是“做得看起来很对”：

- 测试全绿，但测试本身永远会绿；
- 单文件编译通过，但应用启动就白屏；
- 退出码为 0，但产物还是旧包；
- 报告写“已修复”，但没真跑、没复现、没沉淀；
- 同类错误换个项目再犯，因为上次只留在聊天里。

这些问题需要机器可检验的闸门和可检索的事故记忆，不能靠“更仔细一点”。

## 它做什么

- 用 S1–S10 机器红线约束静默成功、假绿、旧产物和完成宣称。
- 开工读案例索引和操作手册索引，命中后先读详情再定方案。
- 用反向验证和阴性对照证明关键闸门确实会红。
- 用 D- 草稿、C- 案例变体和健康行记录事故。
- 新草稿从 1 次开始，第 2 次仍是草稿，第 3 次自动转正；不足 3 次由人工转正或丢弃。
- 用项目操作手册保存格式规格、工具路线、脚本和证据等级。
- 用项目命令块和可选 Stop hook 把规则接到实际触发通道。

不覆盖架构设计、性能优化、成本控制、安全分发或批量内容生成。通用方法论已移到 Skill 外部，另行归档。

## 本轮更新：草稿计数与自动转正

把“同类问题出现几次”从人工记忆变成脚本账目：

| 事件 | 命中次数 | 结果 |
| --- | ---: | --- |
| `create` 新建草稿 | 1 | 生成 D- 草稿 |
| `hit` 第 2 次命中 | 2 | 仍是草稿 |
| `hit` 第 3 次命中 | 3 | 自动转为 C- 正式案例 |

- 每次 `hit` 必须用 `--note` 写日期和新证据，重复说明不计次。
- 不足 3 次可人工 `promote` 或 `discard`；旧草稿没有计数时不猜历史。
- 自动转正同步更新正式详情、索引、撤稿、对账行、健康行、转正链、草稿数和引用；任一步失败都非 0 退出并回滚。
- 脚本会拦截完全同形状重复、编号复用和半套写入；语义查重仍须由 `--dedup-checked` 确认。

## 快速开始

### 1. 安装

**推荐：复制网页链接，让 AI 自动安装**

仓库页面：[https://gitee.com/lucze/ai-dev-gate](https://gitee.com/lucze/ai-dev-gate)

把下面这段直接发给 AI 编程助手：

```text
请安装 ai-dev-gate：打开 https://gitee.com/lucze/ai-dev-gate 阅读 README，装到 ~/.qoder/skills/ai-dev-gate；旧版先移到 skills/ 外。装后给我选项问是否启用案例库云端备份（不启用/GitHub/Gitee）并记录：不启用跑 choose local，启用请我提供专用私有仓库链接后跑 setup，用系统 Git 凭据，不索取令牌。不要覆盖案例库，不要改 settings.json 或添加 hook，除非我明确同意。运行 check_all.py 后告诉我加载方法。
```

AI 安装后应给出实际安装路径、云端备份选择结果（必须已用 `choose local` 或 `setup` 记录，`status` 不得停留在无选择状态）、`check_all.py` 的真实退出码和解析结果，以及加载方式。`/skills list` 中应只出现一个 `ai-dev-gate`；已有备份不得留在 `skills/` 加载目录下。

**手动安装（备选）**

项目级：

```bash
mkdir -p .qoder/skills
cp -r ai-dev-gate .qoder/skills/ai-dev-gate
```

用户级：

```bash
mkdir -p ~/.qoder/skills
cp -r ai-dev-gate ~/.qoder/skills/ai-dev-gate
```

Windows 可将目录复制到 `%USERPROFILE%\.qoder\skills\ai-dev-gate`。已有旧版时，先把备份移到 `~/.qoder/skill-backups/` 等加载目录外，不要留下两个同名 Skill。

### 2. 加载

重启会话，或运行 `/skills reload`；用 `/skills list` 确认能看到 `ai-dev-gate`。

### 3. 初始化案例库

```bash
python scripts/init_casebook.py
```

默认生成 `~/.ai-casebook/`。已有目录不会覆盖；`--force` 会删除并重建，只有明确放弃现有账目时才可使用。

新库从 `0 = 0`、`X=0 / Y=0 / Z=0` 开始，空库健康。

### 4. 云端备份（可选）

安装方必须先向使用者提供选项（不启用/GitHub/Gitee）并把选择落成机器记录；未明确选择时保持纯本地，不得上传，也不得代替使用者选择。启用后由用户自行创建 GitHub/Gitee 专用私有仓库，并提供仓库链接。

```bash
python scripts/cloud_casebook.py choose local
python scripts/cloud_casebook.py setup --repo <仓库链接> --provider github --confirm-private
python scripts/cloud_casebook.py status
python scripts/cloud_casebook.py backup
python scripts/cloud_casebook.py restore --dry-run
python scripts/cloud_casebook.py restore --yes
python scripts/cloud_casebook.py disable
```

- 选择必须记录：不启用运行 `choose local`，启用走 `setup`（自动记录平台）。`status` 三态：无选择记录退出 3，已选纯本地退出 0，已配置按同步状态输出。
- 机械兜底：装了 Stop hook 时，完成宣称但本机无选择记录会被退出 2 拦截，提醒先向使用者提供选项并记录；记录后不再拦截。
- 默认使用独立分支 `ai-dev-gate-casebook`；复用已有仓库时加 `--subdir casebook`，不会覆盖仓库其他目录。
- HTTPS 使用系统 Git 凭据管理器，SSH 使用 SSH Agent；不要把令牌贴进聊天、仓库链接、配置或日志。
- `setup` 会保存配置并尝试首次备份；远端已有不同案例库时停止覆盖，改用 `restore --dry-run` 查看恢复计划。
- `create / hit / promote / discard` 在本地写入和账目校验成功后自动备份；直接改 `playbooks/` 或 `assets/` 后运行 `backup`。
- 本地成功但云端失败时返回退出码 2，并输出 `LOCAL WRITE PASS; CLOUD BACKUP PENDING`；本地数据保留，下次备份重试。
- 上传前检查整个案例库的密钥、个人信息和机器绝对路径；发现问题即列出文件并阻止上传，不自动改写内容。
- 配置在 `~/.ai-dev-gate/cloud.json`，状态在同目录 `state.json`，均不进入案例库或云端仓库。
- 恢复会先克隆并校验远端快照；目标已有案例库时，先整体移到 `<原目录>.backup-<时间戳>`，明确加 `--yes` 后才替换。

### 5. 接线

安装只把 Skill 名称和描述注入上下文，不等于规则会自动执行：

```bash
python scripts/wire_install.py --project-root <项目根>
```

默认只幂等更新项目 `AGENTS.md` 的开工查库和收尾闸门命令块。只有使用者明确同意后，才可加 `--with-hooks` 修改 `settings.json`。

### 6. 使用

- 开工前调用 `/ai-dev-gate`，先查案例库和操作手册。
- 准备说“已修复 / 验证通过 / 全绿 / 完成”时，再次调用。
- 新项目可粘贴 `references/startup-prompt.md` 的短版启动词。

## 详细工作流程

### 1. 一次性准备

1. 安装并加载 Skill。
2. 运行 `python scripts/init_casebook.py` 初始化案例库；已有目录不要覆盖。
3. 向使用者提供云端备份选项（不启用/GitHub/Gitee）并记录选择：不启用运行 `choose local`；启用则配置用户提供的 GitHub/Gitee 专用私有仓库并完成首次备份。未记录选择时 Stop hook 会拦截完成宣称。
4. 运行 `python scripts/wire_install.py --project-root <项目根>`，把开工查库和收尾闸门写入项目 `AGENTS.md`。
5. 只有使用者明确同意后，才用 `--with-hooks` 增加 Stop hook 机械兜底。

安装、接线和加载都完成后，才谈得上规则会在实际会话中触发。

### 2. 每个任务的主循环

```text
任务开始
  ↓
读正式索引 + 草稿区 + 项目操作手册
  ↓
写明命中编号/手册名，或“已查，无匹配”
  ↓
定义独立期望、真跑命令、解析方式、坏输入和最终产物
  ↓
修改目标代码，并真跑目标操作
  ↓
解析输出 + 反向验证 + 产物检查 + 环境与进程收尾
  ├─ 通过 → 三节汇报 + 事故沉淀 + 账目检查 + 云端备份状态 → 完成
  └─ 失败/结论被推翻 → 回案例库排障 → 修正判据或方案 → 重新真跑
```

失败分支不能直接跳到“完成”；跳过验证的结论必须写“未验证”，并说明缺口和替代路径。

### 3. 开工先查库

动手前依次完成：

1. 读 `~/.ai-casebook/00_索引.md` 全文，找同形状事故。
2. 按项目名和关键词检索 `cases/` 与 `cases/_drafts/`，避免漏掉尚未转正的草稿。
3. 读 `playbooks/00_手册索引.md`；命中本项目手册后，先读手册及其资产说明再定方案。
4. 在方案中写明命中的案例编号或手册名；没有命中就写“已查，无匹配”。

调试中遇到环境或工具问题时，先回索引对形状。已经记录的坑不再做无依据的第二轮试错。

### 4. 先定义验证判据

修改之前先写清：

- **目标操作**：到底要运行哪段代码、哪个命令或哪个用户流程。
- **独立期望**：正确结果应是什么；不能把“不报错”自动当成正确。
- **结果解析**：如何从真实输出中取出判据，而不是只看退出码。
- **反向验证**：故意放入什么坏值，能让检查变红。
- **产物判据**：如何直接检查最终产物，排除旧包、缺文件和入口未注册。
- **环境与收尾**：探针前提是什么，启动的进程、端口和临时文件如何清理并复核。

### 5. 修改后做真实验证

只有同时满足以下条件，才写“已验证”：

1. 目标代码或目标操作真的运行；
2. 退出码为 0；
3. 输出被实际解析；
4. 解析结果符合独立期望；
5. 关键闸门先种坏值见红，恢复后再得到绿；
6. 最终产物被直接检查，源与产物逐项对账；
7. 探针的环境前提成立，失败时探针退出码非 0；
8. 应用、服务、后台进程、端口和临时文件已收尾并复核。

禁止用 `?? true`、`|| true`、`catch { return true }`、`except: pass` 或“沿用上次结论”制造静默成功。入口、路由或全局注册有改动时，还必须真启动应用检查首屏和未捕获错误。

### 6. 排障时重新查库

出现以下任一情况，触发事故沉淀：

- 同一问题调试超过两轮；
- 推翻自己先前的结论或诊断方向；
- 用户报障，且第一判断被证明不成立；
- 说过“验证通过”，该结论随后被推翻；
- 修复实际耗时超过预估两倍；
- 上下文压缩后无法核对判据和计数。

命中后，停止无依据试错，回案例库查同形状记录。命中草稿就用 `manage_casebook.py hit` 追加变体并加 1；确实没有匹配才准备正文并用 `create` 新建草稿。未命中时写“无新坑、不建草稿”，不能为了凑数编事故。

### 7. 收尾：三节、三问和账目

准备宣称“已修复 / 验证通过 / 全绿 / 完成”时，汇报必须包含：

- **新坑**：写本轮新踩的坑及 D- 编号、归入的草稿变体或 C- 变体；没有则写“无”。
- **旧线**：写触碰或差点触碰的红线、案例编号，并说明被什么检查挡住。
- **资产**：写本轮产出的可复用脚本、断言、SQL 或操作手册，附持久路径。

同时回答三问：

1. 本轮命中事故触发清单了吗？
2. 命中项已归入既有变体、建立 D- 草稿，还是已自动/人工转正？
3. 索引的对账行、健康行、转正链和草稿数更新了吗？

沉淀后运行：

```bash
python scripts/check_casebook.py
```

脚本退出码必须为 0。退出码 0 只证明账目和引用完整，不证明案例结论为真，也不证明目标项目已修好。

### 8. 两层知识如何落库

- **形状层 `cases/`**：保存可跨项目复用的信号、事故、根因、红线和检查动作。同形状只追加既有案例或草稿的变体，不建双编号。
- **操作层 `playbooks/`**：保存项目专属的格式规格、工具路线、密钥链和已验证脚本；资产必须拷贝到手册目录，不引用临时工作目录。每条结论标【实测】/【推算】/【未决】，推算不能冒充实测。
- **计数与转正**：新草稿计 1，第 2 次命中仍是草稿，第 3 次自动转正；不足 3 次由人工审查后转正或丢弃。转正同步建详情、写索引、撤草稿、更新对账行、健康行、转正链、草稿数和引用；失败回滚。草稿不占 C- 编号，丢弃时 Y 不回退。

### 9. 空库创建第一个案例

新库从 `0 = 0`、`X=0 / Y=0 / Z=0` 开始，空库健康。第一次真实事故按以下顺序处理：

1. 等真实触发，不为示例编事故。
2. 同时读正式索引和草稿区，确认没有同形状条目。
3. 准备不含计数元数据的正文，写清信号、事故、根因、红线、检查和 `*变体*`。
4. 运行 `python scripts/manage_casebook.py create --source <草稿正文> --family <族名> --dedup-checked`；脚本分配 D-001、计数 1，并让 X/Y 各加 1。
5. 后续同形状命中用 `hit D-001 --note "日期 + 新证据"`；第 2 次保持草稿，第 3 次自动转正。
6. 不足 3 次时由人工 `promote` 或 `discard`；每次命令都会跑账目校验，失败非 0 退出并回滚。

完整模板和示例见 `assets/casebook_seed/维护规则_结构条款.md` 与 `references/examples.md`。

### 10. 工具能证明什么

| 工具 | 能证明 | 不能证明 |
| --- | --- | --- |
| `check_all.py` | Skill 自身和闸门脚本通过 | 目标项目已经修好 |
| `check_report_sediment.py` | 报告含三节关键词 | 报告内容和证据为真 |
| `stop_gate.py` | 缺三节或未记录云端选择的完成宣称会被机械拦截 | 沉淀动作、验证和询问本身的真伪 |
| `check_casebook.py` | 账目、编号、草稿计数、断链、孤儿和引用完整 | 案例结论为真 |
| `manage_casebook.py` | 建稿、命中计数、自动/人工转正和丢弃按契约执行 | 语义查重和案例内容已经审查 |
| `cloud_casebook.py` | 选择记录、快照提交、远端核对、待备份状态和显式恢复 | 仓库确实私有、凭据安全或案例内容已经审查 |
| `check_forbidden_patterns.py` | 未命中已知静默成功禁词 | 不存在其他假绿方式 |

目标项目仍必须运行自己的测试、构建、操作和最终产物检查。

## 30 秒演示

准备一份只写“已修复”和两节的报告：

```markdown
# 修复报告

## 登录页白屏

已修复。截图与接口均通过。

- 新坑：无
- 旧线：C-031
```

运行：

```bash
python scripts/check_report_sediment.py report.md
```

它会报红：

```text
FAIL report.md
  - ## 登录页白屏: 缺 资产
```

补上“资产”后再跑才会通过。脚本只验三节骨架，不验验证证据和案例内容真伪。

## 目录结构

```text
ai-dev-gate/
├── SKILL.md
├── README.md
├── CONTRIBUTING.md
├── CHANGELOG.md
├── LICENSE
├── references/
│   ├── protocol-v3.4.md
│   ├── startup-prompt.md
│   └── examples.md
├── scripts/
│   ├── init_casebook.py
│   ├── manage_casebook.py
│   ├── cloud_casebook.py
│   ├── check_all.py
│   ├── check_casebook.py
│   ├── check_report_sediment.py
│   ├── check_forbidden_patterns.py
│   ├── check_skill.py
│   ├── wire_install.py
│   └── stop_gate.py
└── assets/
    ├── incident_ledger_template.md
    ├── external_case_ids.txt
    └── casebook_seed/
```

真实案例库不随包分发，默认保存在 `~/.ai-casebook/`。

## 怎么验证

```bash
python scripts/check_all.py
```

依次运行：

- Skill 结构、密钥、绝对路径和异常控制字符检查；
- 用户案例库账目检查；
- 草稿计数与自动转正正反向自测；
- 云端快照备份与恢复自测（只用临时裸仓库，不访问真实账号）；
- 空库种子 `0 = 0` 账目检查；
- 报告三节正反例；
- 静默成功禁词正反例；
- Stop hook 真实管道正反例；
- 安装接线 dry-run。

全部退出码 0 只说明 Skill 自身和闸门脚本通过，不说明目标项目已经修好。目标项目还必须运行自己的测试、构建、操作和产物检查。

单独检查：

```bash
python scripts/check_skill.py
python scripts/check_casebook.py
python scripts/manage_casebook.py --selftest
python scripts/cloud_casebook.py --selftest
python scripts/check_report_sediment.py --selftest
python scripts/check_forbidden_patterns.py --selftest
python scripts/stop_gate.py --selftest-pipe
python scripts/wire_install.py --project-root . --dry-run
```

## 案例库怎么长大

1. 真实事故命中触发清单。
2. 读正式索引和草稿区查重。
3. 同形状草稿用 `hit --note` 追加变体并加 1；无匹配才用 `create` 新建 D- 草稿并计 1。
4. 按维护规则写信号、事故、根因、红线、检查和 `*变体*`。
5. 第 2 次命中仍是草稿；第 3 次由脚本自动分配 C- 编号、写索引、撤草稿并更新账目与转正链。
6. 不足 3 次由人工 `promote` 或 `discard`；丢弃时 Y 不回退，失败时写操作回滚。

`references/examples.md` 保留从空库创建第一个案例的完整流程。

## 设计原则

1. 证据优先于宣称。
2. 没验过不能写成验过。
3. 关键闸门先证明会红，再使用它的绿。
4. 案例是资产，不是流水账。
5. 形状层管跨项目识别，操作手册层管同项目续作。
6. 机器能验的才写成硬闸门。

## 边界

- 不替代测试框架、CI 或代码审查。
- 不保证代码绝对正确，只保证验证过程可复查。
- Stop hook 只验三节关键词和云端选择记录是否存在，不验内容真伪，也不证明询问真实发生。
- 未安装、未接线或未加载的会话没有机械拦截。
- 云端备份需要 Git 和可用凭据；第一版没有文件监听器，直接改手册或资产后必须显式运行 `backup`。
- 第一版不做多设备自动三方合并；远端与本地同时变化时停止并报告冲突，绝不强推。

## 案例来源与隐私

案例保留形状、根因和检查动作，不保留客户身份数据。入库前移除真实姓名、账号、订单号、表名、内部地址、密钥和机器绝对路径。云端备份会扫描整个案例库（含手册和资产）；隐私检查失败时阻止上传并列出文件，不会自动脱敏或改写证据。仓库默认私有，但是否私有由用户确认，脚本不把该确认当成平台事实。

## 维护与许可

维护规则见 `CONTRIBUTING.md`。提交或重新发布前至少运行：

```bash
python scripts/check_all.py
python scripts/check_skill.py
```

当前源目录为提纯版，版本号暂未提升；协议文件名保留 `protocol-v3.4.md`，避免破坏现有引用。

本项目使用 [MIT](LICENSE) 许可。
