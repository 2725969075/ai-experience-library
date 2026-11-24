---
name: ai-dev-gate
description: AI 辅助开发的防假修复、真实验证与事故记忆 Skill。接到新任务准备动手、准备宣称“已修复/验证通过/测试全绿/完成”、同一问题调试超过两轮、结论被推翻，或需要把错误沉淀为案例和操作手册时使用。通过机器可检验规则、开工查库、反向验证和收尾账目，阻止假绿与重复犯错。
when_to_use: 开工前查案例库和操作手册；完成宣称前做真实验证；调试超过两轮或结论被推翻时沉淀事故；需要创建、归并或检索案例时。
---

# AI 开发质量闸门

## 唯一主线

这个 Skill 只做三件事：

1. **真实验证**：没跑过、没解析结果、没验过闸门本身，就不许说“通过”。
2. **事故记忆**：开工先查案例库和操作手册，避免重复踩坑。
3. **错误沉淀**：犯过的错必须落到案例草稿、既有案例变体或操作手册，不能只留在聊天里。

不覆盖架构设计、性能优化、成本控制或通用开发方法论。

## 何时使用

- 接到新任务，准备定方案或写代码。
- 准备说“已修复”“验证通过”“测试全绿”“完成”。
- 同一问题调试超过两轮，或推翻了自己先前的结论。
- 闸门全绿，但产物或行为仍可疑。
- 需要把一次错误写成可检索案例或可复用操作手册。

## 强制工作流

### 1. 开工查库

1. 读 `~/.ai-casebook/00_index.md` 全文，按项目名和关键词检索 `cases/` 与 `cases/_drafts/`。
2. 读 `~/.ai-casebook/playbooks/00_playbooks_index.md`（若存在），查本项目操作手册。
3. 命中后先读对应案例详情或手册，再定方案。
4. 方案写明命中编号/手册名；没有命中就写“已查，无匹配”。
5. 调试中踩到环境或工具坑，先回索引对形状，再继续试错。

首次使用先运行 `python scripts/init_casebook.py`。空案例库是合法状态，种子账目为 `0 = 0`。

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

### 4. 收尾并沉淀

1. 逐条过触发清单：调试超两轮、推翻结论、用户报障且首判不成立、验证通过后被推翻、修复耗时超预估两倍。
2. 汇报必须带“新坑 / 旧线 / 资产”三节。
3. 命中触发条件时，先查正式索引和草稿区；同形状草稿用 `manage_casebook.py hit --note` 累计次数，新形状用 `create` 建草稿并计 1，未命中写“无”，禁凑数。
4. 草稿第 2 次命中仍为草稿，第 3 次由脚本自动转正；不足 3 次由人工 `promote` 或 `discard`，旧草稿不猜历史次数。
5. 产出可复用操作知识时，固化到 `playbooks/<项目名>/manual.md` 和 `assets/`，登记手册索引。
6. 更新索引对账行、健康行、转正链和草稿数，运行 `python scripts/check_casebook.py`。
7. 启用云端备份后，直接修改 `playbooks/` 或 `assets/` 时必须运行 `python scripts/cloud_casebook.py backup`；受管写命令会自动触发。出现 `CLOUD BACKUP PENDING` 或退出码 2 时，只能报告“本地已写入、云端待备份”，不得报告全部完成。

没有三节，不许说“已修复”；没有真实验证证据，不许说“验证通过”。

## 机器红线

- **S1 禁静默跳过**：没验过必须写“未验证”；跳过必须显式记录。
- **S2 成功只有一条路**：真跑 + 退出码 0 + 解析出预期结果。
- **S3 判据独立**：期望输出不能来自被验证代码自身；判分与错误解释分离。
- **S4 反向验证**：关键闸门先种坏值见红，再信它的绿。
- **S5 产物闸门**：真读最终产物，禁止静默使用旧产物。
- **S6 探针可信**：先验环境、前提和工具本身；前提不成立时退出码非 0。
- **S7 过程收尾**：启动的进程、端口和外部调用必须关闭并复核。
- **S8 完成宣称焊接**：完成宣称必须同时具备真实验证证据和沉淀三节。
- **S9 开工必查**：案例和操作手册必须先取后用，只存不取等于死账。
- **S10 操作知识固化**：手册结论逐条标【实测】/【推算】/【未决】，资产拷贝到持久目录。

## 案例库怎么用

- `cases/`：跨项目可复用的“形状层”案例；`playbooks/`：项目专属操作手册和脚本资产。
- 新案例先查索引全文和草稿区；同形状草稿用 `hit` 追加变体并加 1，不建双编号。
- 没有同形状时才用 `create --source <正文> --family <族名> --dedup-checked` 新建草稿，次数从 1 开始。
- 第 2 次命中仍是草稿，第 3 次由脚本自动转正；不足 3 次由人工 `promote` 或 `discard`。
- 草稿不进正式索引，转正前不作为规则依据；旧草稿没有计数时不得猜测。
- 每条案例必须能回答：“它能让 AI 多识别出哪类变体？”答不出就不入库。
- 索引尾部固定对账行、健康行和转正链；每次写操作后跑账目校验。

## 脚本

```bash
python scripts/init_casebook.py
python scripts/manage_casebook.py create --source <草稿正文> --family <族名> --dedup-checked
python scripts/manage_casebook.py hit D-xxx --note "日期 + 新变体证据"
python scripts/manage_casebook.py promote D-xxx --reason "<审查理由>" --dedup-checked
python scripts/manage_casebook.py discard D-xxx --reason "<丢弃理由>"
python scripts/manage_casebook.py status
python scripts/manage_casebook.py --selftest
python scripts/cloud_casebook.py choose local
python scripts/cloud_casebook.py setup --repo <GitHub/Gitee链接> --confirm-private
python scripts/cloud_casebook.py status
python scripts/cloud_casebook.py backup
python scripts/cloud_casebook.py restore --dry-run
python scripts/cloud_casebook.py restore --yes
python scripts/check_all.py
python scripts/check_casebook.py
python scripts/migrate_casebook_ascii.py --casebook <旧中文案例库> --dry-run
python scripts/check_report_sediment.py <report.md>
python scripts/check_forbidden_patterns.py <path>
python scripts/check_skill.py
python scripts/wire_install.py --project-root <项目根> --dry-run
python scripts/stop_gate.py --selftest-pipe
```

`check_all.py` 只验证 Skill 自身、案例账目和闸门脚本，不替代目标项目的真实测试、构建或运行验证。

## 完成汇报格式

```markdown
## 新坑
本轮新踩的坑；有则写 D- 编号或归入的 C- 变体，无则写“无”。

## 旧线
触碰了哪条红线或案例；写编号，并说明是差点违反还是被挡住。

## 资产
本轮产出的可复用脚本、断言或操作手册；附持久路径。
```

收尾再答三问：

1. 本轮命中哪些触发条件？
2. 命中项是否已落到 D- 草稿、草稿变体、C- 变体或操作手册；是否已自动/人工转正？
3. 索引对账行、健康行、转正链和草稿数是否已更新？

## 云端备份（可选）

- 安装方必须向使用者提供选项（不启用/GitHub/Gitee）并记录选择：不启用运行 `cloud_casebook.py choose local`，启用走 `setup`。未记录选择时 Stop hook 会拦截完成宣称；不得代替使用者选择，未明确选择不得上传。
- `status` 三态：无选择记录退出 3；已选纯本地退出 0；已配置按同步状态输出。
- 启用时只接受用户提供的 GitHub/Gitee 专用仓库，默认私有分支 `ai-dev-gate-casebook`；复用已有仓库时用独立子目录。
- 使用系统 Git 凭据管理器或 SSH Agent，不索取、不保存、不把令牌写进仓库链接、配置或日志。
- 上传前检查整个案例库（含手册、资产与 `.js` 等代码文件）的密钥、个人信息和机器绝对路径（反斜杠与正斜杠盘符路径都匹配，URL 不误报）；发现问题即阻止上传，不自动改写内容。
- 备份采用快照提交并核对远端，禁止强推；远端与本地同时变化时停止并报告冲突。
- 恢复必须先验证远端快照；目标已有案例库时先整体移走备份，用户明确加 `--yes` 后才替换。

## 强制触发通道

Skill 被安装不等于规则会自动执行。按强度接线：

1. 项目 `AGENTS.md` 写入开工查库和收尾闸门。
2. 用户级记忆写入同样的动作口令。
3. 可选 Stop hook 在完成宣称缺三节或未记录云端备份选择时阻止停止。

运行 `python scripts/wire_install.py --project-root <项目根>` 写入项目命令块；只有使用者明确同意后才可加 `--with-hooks` 修改 `settings.json`。

Stop hook 只检查三节关键词和云端选择记录是否存在，不证明案例内容、验证证据或询问本身为真；实质验收仍靠真实证据和 `check_casebook.py`。

## 参考

- `references/protocol-v3.4.md`：机器红线、事故触发、沉淀结构与验收细则。
- `references/startup-prompt.md`：可直接粘贴的短版启动词。
- `references/examples.md`：假绿、白屏和空库创建案例示例。
- `assets/incident_ledger_template.md`：事故现场清单。
- `assets/casebook_seed/`：空案例库种子。

## 边界

- 不替代测试框架、CI 或代码审查。
- 不保证代码绝对正确；只要求验证过程真实、可复查、可追责。
- 全绿自测只证明闸门脚本工作，不证明目标项目已经修好。
