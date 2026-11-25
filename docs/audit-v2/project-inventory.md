# Phase 0 · 项目清单（Project Inventory）

> 审计对象：ai-dev-gate（仓库 HEAD `4f3ce02`，tag `v1.5.0`）
> 审计日期：2026-11-25
> 审计性质：只读。除本目录 `docs/audit-v2/` 外，未修改任何源文件、案例、手册或配置。
> 运行环境：Python 3.9.12；Windows；Git Bash。

---

## 一、审计范围与证据口径

本清单基于实际文件系统读取，不依据 README 推测实现。

已读取的源包文件：

- `SKILL.md`
- `README.md`
- `CHANGELOG.md`
- `CONTRIBUTING.md`
- `.gitignore`、`.gitattributes`
- `references/protocol-v3.4.md`
- `references/startup-prompt.md`
- `references/examples.md`
- `assets/external_case_ids.txt`
- `assets/incident_ledger_template.md`
- `assets/casebook_seed/00_index.md`
- `assets/casebook_seed/Rules_Structure.md`
- `assets/casebook_seed/cases/_drafts/README.md`
- `scripts/` 下全部 12 个 `.py`

已读取的真实运行数据：

- `~/.ai-casebook/00_index.md`
- `~/.ai-casebook/Rules_Structure.md`
- `~/.ai-casebook/cases/` 下 31 个 C- 文件与 16 个 D- 文件
- `~/.ai-casebook/cases/_drafts/README.md`
- `~/.ai-casebook/playbooks/00_playbooks_index.md`
- 5 本手册及其 `assets/`
- `~/.ai-dev-gate/cloud.json`、`state.json`、`sessions/`
- `~/.qoder/settings.json`
- 安装副本 `~/.qoder/skills/ai-dev-gate/`

已实际执行的只读检查：

| 命令 | 实际结果 |
|---|---|
| `python scripts/check_all.py` | 退出码 0，11 项检查全绿 |
| `python scripts/check_casebook.py` | 退出码 0；索引 31 条有效 / 文件 31 个；X=39 Y=20 Z=4；5 本手册 / 5 个目录 |
| `python scripts/check_skill.py --installed ~/.qoder/skills/ai-dev-gate` | 退出码 1，唯一差异是安装副本缺少两份未跟踪的 2.0 设计文档 |
| `python scripts/trigger_hint.py --selftest` | 退出码 0，6 项通过（该自测未被 `check_all.py` 收录） |
| 以 `manage_casebook.validate_case` 读取 47 个真实案例 | 36 个被拒绝（21 个红线超 30 字；15 个 `**事故**（日期）` 标签不被解析） |

未执行的操作：

- 未运行 `cloud_casebook.py backup` 或 `restore`（会访问远端或改本地案例库）。
- 未安装任何 hook，未写 `settings.json`，未写 `AGENTS.md`。
- 未迁移、未重命名、未删除任何案例或手册。
- 未提交、未推送。

---

## 二、源包目录树（仓库内）

```text
ai-dev-gate/
├── SKILL.md                              # 核心规则入口（243 行正文，含触发判定与工作流）
├── README.md                             # 面向使用者的介绍、安装、工作流、工具边界
├── CHANGELOG.md                          # 版本记录，含多个“未发布”历史批次
├── CONTRIBUTING.md                       # 维护与发布检查清单
├── LICENSE                               # MIT
├── .gitattributes                        # * text=auto eol=lf
├── .gitignore                            # Python/IDE/OS/日志/密钥/临时文件
├── ai-dev-gate2.0架构.md                 # 未跟踪；2.0 架构基线（设计文档）
├── ai-dev-gate2.0主控提示词.md           # 未跟踪；Phase 0-5 执行指令（设计文档）
│
├── references/
│   ├── protocol-v3.4.md                  # 详细协议：S1-S8、查库、沉淀、账目、云备份边界
│   ├── startup-prompt.md                 # 可直接粘贴的 20 条启动词
│   └── examples.md                       # 假绿、白屏、空库首案三个示例
│
├── assets/
│   ├── external_case_ids.txt             # 协议内置作者编号放行清单（26 个 C- 编号）
│   ├── incident_ledger_template.md       # 人工批次沉淀现场清单模板
│   └── casebook_seed/
│       ├── 00_index.md                   # 空库索引种子（0 = 0，X/Y/Z=0）
│       ├── Rules_Structure.md            # 案例库维护规则与写入闸门
│       └── cases/
│           └── _drafts/
│               └── README.md             # 草稿区说明与草稿数
│
└── scripts/                              # 12 个可执行 Python 脚本
    ├── check_all.py                      # 总闸门：串行运行 11 项检查
    ├── check_casebook.py                 # 案例库账目/断链/编号/草稿/手册/协议引用校验
    ├── check_forbidden_patterns.py       # S2 静默成功模式扫描
    ├── check_report_sediment.py          # 交付报告三节标签检查
    ├── check_skill.py                    # 包结构、元数据、密钥、绝对路径、发布卫生、安装漂移
    ├── cloud_casebook.py                 # Git 快照备份、恢复、状态、选择、隐私扫描
    ├── init_casebook.py                  # 从种子初始化案例库
    ├── manage_casebook.py                # 建稿、命中计数、自动/人工转正、丢弃、事务回滚
    ├── migrate_casebook_ascii.py         # 中文文件名一次性迁移到 ASCII
    ├── stop_gate.py                      # Stop hook：完成宣称 + 三节 + 云端选择机械兜底
    ├── trigger_hint.py                   # UserPromptSubmit hook：每轮注入触发卡
    └── wire_install.py                   # 安装接线：AGENTS.md 命令块 + 可选 hooks
```

未跟踪的本地缓存（被 `.gitignore` 忽略，不属于发布包）：

```text
scripts/__pycache__/
├── check_skill.cpython-39.pyc
├── stop_gate.cpython-39.pyc
├── trigger_hint.cpython-39.pyc
└── wire_install.cpython-39.pyc
```

---

## 三、真实案例库目录树（包外）

```text
~/.ai-casebook/                                  # 93 个文件；案例与手册的唯一真源
├── 00_index.md                                  # 6,104 字符；31 条有效索引；对账/健康/转正链
├── Rules_Structure.md                           # 5,951 字符；CRLF；内容落后于种子版本
├── cases/
│   ├── C-001_环境检测假阳性.md
│   ├── C-002_注释里的断言撒谎.md
│   ├── C-003_陌生电脑四个根因.md
│   ├── C-004_detached起应用跑完不管.md
│   ├── C-005_环境继承开关改行为.md
│   ├── C-006_工具盲区被当没发生.md
│   ├── C-007_窗口不可见时路由对DOM错.md
│   ├── C-008_退出码撒谎.md
│   ├── C-009_读不存在字段的断言永远绿.md
│   ├── C-010_阴性对照缺失.md
│   ├── C-011_收尾挂死后面没跑过.md
│   ├── C-012_跑没跑要AB变种.md
│   ├── C-013_校验挡在写盘之后.md
│   ├── C-014_184块变45块旧产物.md
│   ├── C-015_构建期注册的资产.md
│   ├── C-016_规则被抢判分被劫持.md
│   ├── C-017_诊断卡与判分漂移.md
│   ├── C-018_推拉共用闸门锁死自救.md
│   ├── C-019_编行号.md
│   ├── C-020_同名不同物假重复.md
│   ├── C-021_194节满绿漏了半壁江山.md
│   ├── C-022_关键词计数两个反例.md
│   ├── C-023_术语被比喻挤掉.md
│   ├── C-024_深色模式死角.md
│   ├── C-025_资产流水线陷阱.md
│   ├── C-026_分发实测先量再承诺.md
│   ├── C-027_落盘编码与BOM.md
│   ├── C-028_测量工具先自检.md
│   ├── C-029_全绿收尾漏掉沉淀自检.md
│   ├── C-030_零匹配先拆口径再删数据.md
│   ├── C-031_单文件编译过不等于应用能启动.md
│   └── _drafts/
│       ├── README.md                            # 当前草稿数：16
│       ├── D-005_第三方库大版本升级的构造签名.md
│       ├── D-006_兼容分支用了高版本参数.md
│       ├── D-007_分页响应的两种形状.md
│       ├── D-008_重定向输出下的GBK日志.md
│       ├── D-009_显示口径不等于实际口径.md
│       ├── D-010_开工未查案例库重复踩已录坑.md
│       ├── D-011_Lua_newindex只挡不存在的键.md
│       ├── D-012_LuaJIT字节码dump反直觉事实.md
│       ├── D-013_案例只存形状不存操作知识.md
│       ├── D-014_提纯按文件名误删核心资产.md
│       ├── D-015_生成文本反斜杠转义成控制字符.md
│       ├── D-016_技能备份目录被二次加载.md
│       ├── D-017_Windows内联校验反引号被提前解析.md
│       ├── D-018_Git_Bash_反斜杠路径被_tar_吃掉.md
│       ├── D-019_必须询问被做成收尾附注.md
│       └── D-020_读码推断冒充实测结论.md
└── playbooks/
    ├── 00_playbooks_index.md                    # 5 本手册索引；3,165 字符；1,702 字符对账链
    ├── ai-dev-gate/                             # manual.md + assets/verify_refinement.py
    ├── android-media-recovery/                  # manual.md + assets/convert.js
    ├── joblens-docs/                            # manual.md + 18 个 assets 脚本
    ├── pdf-scan-verify/                         # manual.md + assets/render_pdf_pages.py
    └── slotbound/                               # manual.md + 16 个 assets（脚本/二进制/复盘）
```

包外配置与运行时：

```text
~/.ai-dev-gate/
├── cloud.json          # choice=gitee；private；repo=专用私有仓库；branch=ai-dev-gate-casebook
├── state.json          # status=synced；93 文件；390,705 字节；last_commit=d22e2f...
├── cloud.lock          # 云端备份/恢复互斥锁
└── sessions/
    └── <cwd-hash>.json # trigger_hint 的失败/重试计数（仅 cwd 哈希与次数，不存正文）
```

平台侧：

```text
~/.qoder/settings.json         # 当前 hooks = {}；无 Stop/UserPromptSubmit 登记
项目 AGENTS.md                 # 当前工作区不存在
~/.qoder/skills/ai-dev-gate/   # 安装副本；12 个脚本；含 .git（265 个文件系统中的文件）
```

---

## 四、文件职责分类

| 类别 | 文件 | 职责 | 备注 |
|---|---|---|---|
| 核心规则 | `SKILL.md` | 触发判定、P0-P5、开工查库、三节收尾、S1-S10、云备份边界 | 平台只注入名称与描述；正文需模型主动加载 |
| 规则细则 | `references/protocol-v3.4.md` | S1-S8、3.1-3.8、4.1-4.3、维护规则 | 文件名保留以免破坏引用 |
| 启动词 | `references/startup-prompt.md` | 20 条可粘贴动作口令 | 与 `wire_install` 命令块存在内容重复 |
| 示例 | `references/examples.md` | 三个 worked example | 含作者库编号 C-031 的示例 |
| 数据模板 | `assets/casebook_seed/` | 空库骨架、五列索引、维护规则、草稿 README | `init_casebook.py` 整树复制 |
| 外部引用清单 | `assets/external_case_ids.txt` | 允许本地缺失的作者库编号 | 26 个 C- 编号；不是案例数据 |
| 人工台账模板 | `assets/incident_ledger_template.md` | 批次现场清单 | 无脚本消费；纯人工模板 |
| 可执行脚本 | `scripts/*.py` | 见 `script-dependency-map.md` | 12 个，不是 13 个 |
| 平台适配 | `wire_install.py`、`stop_gate.py`、`trigger_hint.py` | AGENTS.md 命令块、Stop/UserPromptSubmit hook | 本机未接线；hook 不能代替 Skill 加载 |
| 测试 | 各脚本内嵌 `--selftest` / `--selftest-pipe` | 正反例自测 | 无独立 `tests/` 目录 |
| 发布与许可 | `CONTRIBUTING.md`、`LICENSE`、`.gitignore`、`.gitattributes` | 维护检查、MIT、忽略规则、LF 化 | `.gitattributes` 只约束仓库，不约束包外案例库 |
| 设计输入 | `ai-dev-gate2.0架构.md`、`ai-dev-gate2.0主控提示词.md` | 2.0 架构基线与阶段指令 | 当前未跟踪，位于仓库根，不在安装副本 |

---

## 五、可能的冗余、错位与卫生问题（仅记录，不处理）

1. **“13 个脚本”与实际的 12 个不一致**
   - `scripts/` 实际 12 个 `.py`；`git ls-tree HEAD` 也是 12 个；安装副本也是 12 个。
   - v1.1.0 曾有 `scripts/verify_exemption.py`，已在提纯版删除；`check_skill.py` 现在还断言它“不应存在”。
   - 包外案例库 `~/.ai-casebook/playbooks/ai-dev-gate/assets/verify_refinement.py` 是一个外部验证脚本，不属于 `scripts/`。
   - 结论：主控提示词中的“13 个”无法由当前工作区证实；第 13 个的统计口径待产品负责人确认，本文不猜测。

2. **2.0 设计文档放在仓库根且未跟踪**
   - 两份 2.0 文档不属于 v1.5.0 发布包；`check_skill.py --installed` 会把它们列为安装副本缺失项。
   - 若它们应随包分发，需要正式纳入 `REQUIRED` 与发布流程；若只是设计输入，建议后续放入 `docs/`（本阶段不移动）。

3. **README 目录树缺少 `trigger_hint.py`**
   - README 的目录树列了 11 个脚本，实际 12 个；`SKILL.md` 命令清单包含 `trigger_hint.py`。
   - 这是文档遗漏，不是脚本缺失。

4. **`check_all.py` 的检查范围与 README 描述不一致**
   - README 称 `check_all.py` 会做“用户案例库账目检查”。
   - 实际 `CHECKS` 只运行 `check_casebook.py --selftest` 与 `check_casebook.py --casebook assets/casebook_seed`；不检查 `~/.ai-casebook`。
   - 另一个覆盖缺口：`check_all.py` 没有运行 `trigger_hint.py --selftest`。

5. **`migrate_casebook_ascii.py` 是一次性历史工具**
   - 只处理四个中文文件名和引用重写；不是通用的 2.0 迁移工具。
   - 当前真实库已是 ASCII 布局；该脚本保留无害，但不应被误当作 2.0 迁移入口。

6. **`incident_ledger_template.md` 无脚本消费**
   - 是人工模板；与 2.0 “零日常维护”方向相反，但可作为可选资产保留。

7. **安装副本包含 `.git`**
   - `~/.qoder/skills/ai-dev-gate/.git` 使安装副本达到 265 个文件；源包 v1.5.0 跟踪文件仅 27 个。
   - `check_skill.py --installed` 的漂移比对跳过 `.git`，所以不会报告；但发布/搬移时若整目录复制，会把仓库历史一起带走。

8. **`scripts/__pycache__` 是本地缓存**
   - 4 个 `.pyc`，未被 Git 跟踪（`.gitignore` 覆盖）；发布检查 `--release` 会拒绝它们。
   - 不影响运行，但说明曾在源目录直接运行过脚本。

9. **CHANGELOG 存在“未发布”历史段落在已发布版本之下**
   - 顶部 v1.5.0 声称汇总 v1.4.0 之后的未发布批次，但下方仍保留多个“未发布”标题。
   - 不影响代码；会造成版本边界阅读困难。

10. **真实案例库的 `Rules_Structure.md` 落后于种子**
    - 真实库为 2026-11-24 的 189 行版本，种子为 2026-11-25 的更新版本；真实库仍写“丢弃不回退 Y”，而当前脚本 `discard` 执行 `Y-1`。
    - 详见 `data-model-audit.md` 与 `migration-risk.md`。

---

## 六、结论

- 源包结构清晰，核心资产与数据分离；案例库外置在 `~/.ai-casebook`，包内无真实案例数据。
- 三层结构在数据上已经存在：索引、案例（含草稿）、操作手册。
- 但当前实现是“质量闸门 + 事故记忆”，不是 2.0 定义的“可自动检索、自动沉淀、立即可用”的经验库。
- 本阶段未发现需要立即删除的文件；所有疑似冗余项都应先由产品负责人确认，再决定保留、归档或移动。
