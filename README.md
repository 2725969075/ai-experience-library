# ai-dev-gate

**让 AI 不能把“没验过”说成“验过了”。**

一个给 AI 辅助开发用的质量闸门与事故记忆系统。它不教 AI 怎么写字，而是盯住 AI 最容易出问题的地方：**做得看起来很对，实际没验过。**

> AI-assisted development quality gate and incident memory. It makes “not verified” impossible to disguise as “verified”.

---

## 为什么需要它

AI 编程助手最常见的失败，不是“不会做”，而是：

- 测试全绿，但测试本身永远会绿；
- 单文件编译通过，但应用启动就白屏；
- 退出码 0，但产物还是旧包；
- 报告写“已修复”，但没跑过、没复现、没沉淀；
- 同样的问题换个项目再犯一次，因为上一次只在聊天里总结过。

这些问题靠“更仔细一点”解决不了。它们需要**机器可检验的闸门**和**可检索的事故记忆**。

`ai-dev-gate` 把这两件事做成了一个可安装的 skill。

## 它做什么

- **14 条 S 层红线**：静默跳过、假绿、旧产物、伪迁移、探针撒谎、密钥外泄、开工查库、操作知识固化等。
- **8 条 A 层判据**：防超纲、判分与提示分离、多副本逐份对照、身份判据等。
- **4 条 B 层方向**：顾问身份、追根因、高内聚低耦合、极简输出。
- **用户级案例库（两层）**：形状层 `cases/`（作者当前 31 条正式案例 + 9 条草稿，蒸馏红线，跨项目借鉴思路）+ 操作知识层 `playbooks/`（项目专属手册+脚本资产拷贝，同项目续作快速复用；结论强制标证据等级 实测/推算/未决）。保存在 `~/.ai-casebook/`（个人库，不随包分发；新用户从空骨架起步）；按“形状”检索，命中才展开，不整篇注入。
- **6 个校验脚本**：案例账目、报告三节、豁免矩阵、S2 禁词、skill 结构、一键全检。

## 快速开始

### 1. 安装

项目级（只对当前项目生效）：

```bash
# 在包含 ai-dev-gate 的目录执行
mkdir -p .qoder/skills
cp -r ai-dev-gate .qoder/skills/ai-dev-gate
```

用户级（所有项目生效）：

```bash
# macOS / Linux
mkdir -p ~/.qoder/skills
cp -r ai-dev-gate ~/.qoder/skills/ai-dev-gate
```

```bat
:: Windows
xcopy /E /I ai-dev-gate "%USERPROFILE%\.qoder\skills\ai-dev-gate"
```

> 其他 agent 平台：`scripts/` 与 `references/` 不依赖 Qoder，按平台惯例装载即可；机器闸门无需 agent，`python scripts/check_all.py` 可独立运行。

### 2. 加载

重启会话，或运行 `/skills reload`；用 `/skills list` 确认能看到 `ai-dev-gate`。

### 3. 初始化案例库

```bash
python scripts/init_casebook.py
```

默认生成 `~/.ai-casebook/` 骨架；已存在时不覆盖，确认重建才加 `--force`（会丢现有账目）。
从零开始的用户，初始化后把索引里的对账行改为 `0 = 0`（详见「怎么验证」）。
已有案例库可跳过这一步。

### 4. 接线（装上不等于会触发）

平台不会自动执行 skill：安装只把名称+描述注入上下文，调用靠 AI 自觉。安装后必须接保证注入通道：

```bash
# 一键接项目级 AGENTS.md 命令块（开工查库 + 收尾闸门；幂等，保留原文件内容）
python scripts/wire_install.py --project-root <项目根>

# 可选机械兜底：Stop 事件 hook（改 settings.json，须使用者明确同意；自动备份、只追加）
python scripts/wire_install.py --project-root <项目根> --with-hooks
```

Stop hook 的作用：AI 的最后一条消息含「已修复/验证通过/全绿」等宣称却缺「新坑/旧线/资产」三节时，退出码 2 阻止停止并把收尾提醒注入对话；`stop_hook_active` 防无限循环（每个停止周期只拦一次）。边界：它只验三节关键词在场，不验沉淀动作真伪——补空标题能过 hook，实质审查靠 `check_casebook.py` 与用户裁决。自测：`python scripts/stop_gate.py --selftest`；真实管道回归（含 Windows GBK 默认解码环境）：`--selftest-pipe`。

替用户安装的 AI：请把本步当作安装流程的一部分执行；`--with-hooks` 必须先征得使用者同意。

### 5. 使用

- 直接调用：`/ai-dev-gate`
- 描述匹配只是辅助触发：接到新任务动手前（先查案例库）、当你说“已修复/验证通过/测试全绿/完成”、或同一问题调试超过两轮时，AI 应当调用它——但这是或然的，保证靠第 4 步接线。
- 新项目冷启动：把 [`references/startup-prompt.md`](references/startup-prompt.md) 里的 26 条整段粘贴到会话开头。

## 30 秒演示

准备一份只写了“已修复”和两节的报告：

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

补上“资产”再跑，才会通过。脚本只验骨架；内容真伪仍由人审查。

## 目录结构

```text
ai-dev-gate/
├── SKILL.md                       # 代理入口：何时用、怎么用、红线摘要
├── README.md                      # 人读：为什么、怎么装、怎么验证
├── LICENSE                        # MIT
├── CONTRIBUTING.md                # 贡献案例/规则/代码的流程
├── CHANGELOG.md                   # 版本记录
├── references/
│   ├── protocol-v3.4.md           # 完整协议（九章）
│   ├── startup-prompt.md          # 新项目一键启动词（24 条）
│   └── examples.md                # 四个 worked example
├── scripts/
│   ├── init_casebook.py           # 初始化 ~/.ai-casebook 骨架
│   ├── check_all.py               # 一键跑全部检查
│   ├── check_casebook.py          # 对账/健康行/断链/孤儿/引用
│   ├── check_report_sediment.py   # 报告“新坑/旧线/资产”三节
│   ├── verify_exemption.py        # 轻量任务豁免矩阵
│   ├── check_forbidden_patterns.py# S2 静默成功模式扫描
│   ├── check_skill.py             # SKILL 结构/密钥/绝对路径
│   ├── wire_install.py            # 安装接线：AGENTS.md 命令块 + 可选 Stop hook
│   └── stop_gate.py               # Stop hook：宣称缺三节→阻止停止并注入提醒
└── assets/
    ├── incident_ledger_template.md# 批次沉淀现场清单
    ├── external_case_ids.txt      # 协议内置引用的作者库编号（放行清单）
    └── casebook_seed/             # 空骨架种子（索引模板/维护规则/草稿区）
```

案例数据不在包内：默认存放在 `~/.ai-casebook/`（作者当前 31 条正式 + 4 条草稿；新用户初始化后为空骨架 + 索引 + 维护规则）。
仓库根另有 `.gitignore` 与 `.gitattributes`（文本统一 LF）。

## 怎么验证

```bash
python scripts/check_all.py
```

它会依次跑：

- skill 结构检查（frontmatter、必需文件、包内无案例数据、密钥、绝对路径）；
- 案例库账目（默认校验 `~/.ai-casebook`：对账、健康行、断链、孤儿、编号冲突、协议引用、操作手册对账与指针断链；首次先运行 `init_casebook.py`）；
- 报告三节检查自测；
- 9.7 豁免矩阵；
- S2 禁词扫描自测。

全部退出码 0 才算绿。脚本只依赖 Python 3.9+ 标准库，Windows/Linux/macOS 可用。
若 `~/.ai-casebook` 尚未初始化，`check_all.py` 会退出非 0 并给出 init 提示。
空骨架默认红：对账行占位 31、案例 0。两条路：① 从零开始——把索引里的对账行改为 `0 = 0`；② 已有案例库——同步对账行与健康行。
协议里引用的 C-001… 等编号是作者案例库编号，不随包分发，已登记在 `assets/external_case_ids.txt`，本地缺失不判断链；不在清单里的编号必须真实存在。

## 设计原则

1. **证据优先于宣称**：说“通过”之前，先回答“如果它是坏的，这次测量会不会变红？”
2. **静默跳过是头号敌人**：没测到 ≠ 没发生；找不到 ≠ 没有。
3. **案例是资产，不是流水账**：一条案例必须能让 AI 多识别出一类变体，否则不入库。
4. **渐进披露**：`SKILL.md` 只放入口和红线；完整协议、案例详情按需加载，避免上下文膨胀。
5. **机器能验的才叫 S 层**：能写成脚本的规则，不靠记性和自觉。

## 在场性边界

skill 自动触发是概率事件：未加载本 skill 的会话没有闸门拦截。保证通道按强度排序：`wire_install.py` 写入的项目 AGENTS.md 命令块（项目内保证注入）→ 用户级记忆索引动作口令（跨项目）→ Stop hook 机械兜底（须使用者同意）。关键项目在新会话开头粘贴 [`references/startup-prompt.md`](references/startup-prompt.md)（24 条，含三道锁）兜底；`python scripts/check_all.py` 是最终的人工兜底。

## 转正裁决人

草稿随交付报告回传；转正/丢弃由人类用户一句话裁决。自动转正的兜底条件是同一形状命中第 3 次。

## 适用范围

适合：

- AI 辅助的业务代码、脚本、数据任务、内容生成；
- 需要向用户/审查方证明“真的验过”的交付；
- 反复踩同类坑、想把事故变成可复用记忆的团队。

不适合：

- 纯架构设计、性能建模、算法选型（本 skill 不覆盖）；
- 替代测试框架、CI、代码审查；
- 需要“保证代码正确”的场景——它保证的是验证过程可被追问，不是结果绝对正确。

## 案例来源与隐私

案例来自真实项目复盘，入库前已做脱敏：项目名、账号、岗位号、表名、内部路径均已泛化。案例保留的是**形状、根因、检查动作**，不是客户数据。案例库保存在用户级 `~/.ai-casebook/`，不随 skill 包分发。

新增案例必须遵守 [`CONTRIBUTING.md`](CONTRIBUTING.md)：先查重、先起草 `D-`、跑账目校验；禁止把真实姓名、账号、密钥、客户数据写进案例库。

## 贡献

欢迎提交：

- 新案例（按 `D-` 草稿起步）；
- 新检查脚本或对现有脚本的反例；
- 文档澄清、错别字、失效链接；
- 真实项目中的误报/漏报反馈。

案例库不随仓库提交；案例贡献请按 CONTRIBUTING 的 D- 草稿流程，在 PR/Issue 描述中回传脱敏内容，由维护者裁决转正。

流程见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。提交前请跑 `python scripts/check_all.py`（首次先跑 `init_casebook.py`）。

## 许可

[MIT](LICENSE)。可商用、可修改、可再分发；保留版权与许可声明即可。

## 状态

- Skill 版本：v1.4.0
- 协议版本：V3.4
- 案例库：作者本机 31 条正式 + 9 条草稿 + 1 本操作手册（用户级 `~/.ai-casebook/`，不随包分发）
- 包内案例数据：无
- 维护方式：案例驱动；红线总数上限 30 条，超过先做蒸馏
