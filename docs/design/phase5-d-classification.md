# Phase 5 D 分类工作表（Draft 0.1）

> 对象：真实库 `~/.ai-casebook/cases/_drafts/` 的 16 条 D（D-005~D-020）。
> 状态：**候选方向，非最终裁决**；迁移实施前必须逐文件复核并填写“最终动作”列。
> 规则：见 `docs/design/phase5-migration-contract.md` 第 4 节（四类动作、证据分级、同根因 `link_archive`、不改旧 C）。
> 安全：本表只写 ID/标题/证据类型/候选重叠，不复制正文、路径、凭据或个人信息。
> 约束：D 文件原字节不改；`new_case` 的 D 正文段哈希必须等于新 C 正文段哈希；D 归档不删除。

| ID | 形状名 | 当前元数据 | 证据候选 | 重叠候选（需比对根因） | 候选动作 | 最终动作（待复核） | 目标/新 C | status/confidence/source | 正文段哈希（D/新 C） | 复核备注 |
|---|---|---|---|---|---|---|---|---|---|---|
| D-005 | 第三方库大版本升级的构造签名 | 家族 | 真实事故（正文含日期 2026-11-03） | 与 D-006 同域（版本/API） | new_case | 待定 | 新 C；若与 D-006 同根因改 link_archive | provisional / low-medium / execution_failure 候选 | 待脚本计算 | 先比对 D-006 |
| D-006 | 兼容分支用了高版本参数 | 家族 | 需复核 | D-005 同域 | link_archive | 待定 | 归档；related D-005 或新 C | — | — | 与 D-005 根因比较后再定 |
| D-007 | 分页响应的两种形状 | 家族 | 需复核 | 无明显 C | new_case | 待定 | 新 C | provisional / low-medium / 待定 | 待脚本计算 | — |
| D-008 | 重定向输出下的 GBK 日志 | 家族 | 需复核 | C-027 落盘编码 / C-028 测量编码 | link_archive | 待定 | 归档；related C-027/C-028 或新 C | — | — | 编码域，先比对根因 |
| D-009 | 显示口径不等于实际口径 | 家族 | 需复核 | C-017 诊断卡/判分口径 | link_archive | 待定 | 归档；related C-017 或新 C | — | — | 比对“显示≠判分”是否同根因 |
| D-010 | 开工未查案例库，重复踩同日已录坑 | 家族 | 需复核 | C-029 收尾沉淀自检（不同阶段） | new_case | 待定 | 新 C | provisional / low / self_detected 候选 | 待脚本计算 | 开工查库与收尾自检不同 |
| D-011 | Lua __newindex 只挡不存在的键 | 家族 | 需复核 | 无 | new_case | 待定 | 新 C | provisional / low-medium / 待定 | 待脚本计算 | — |
| D-012 | LuaJIT 字节码 dump 的三个反直觉事实 | 家族 | 需复核 | 无 | new_case | 待定 | 新 C | provisional / low-medium / 待定 | 待脚本计算 | — |
| D-013 | 案例只存形状不存操作知识，同项目续作复用不了 | 家族 | 需复核 | C-015 构建期资产 / C-029 收尾沉淀（部分相关） | new_case | 待定 | 新 C | provisional / low / task_retrospective 候选 | 待脚本计算 | 方法论/Playbook 结构类 |
| D-014 | 提纯按文件名误删核心资产 | 家族 | 需复核 | C-025 资产流水线 / C-030 按分数删数据 | link_archive | 待定 | 归档；related C-025/C-030 或新 C | — | — | 比对“按名字删资产”根因 |
| D-015 | 生成文本反斜杠转义成控制字符 | 家族 | 需复核 | C-027 编码/BOM | new_case | 待定 | 新 C | provisional / low-medium / 待定 | 待脚本计算 | 转义 ≠ 编码，倾向分开 |
| D-016 | 技能备份目录被二次加载 | 草稿；创建日期 2026-11-24；命中 1 | 有真实操作经过 | 无（Phase 4 安装/ hook 域，非旧 C） | new_case | 待定 | 新 C；created_at 用 2026-11-24 | provisional / low-medium / execution_failure 候选 | 待脚本计算 | 与 Phase 4 安装规则相关 |
| D-017 | Windows 内联校验反引号被提前解析 | 草稿 | 需复核 | 无 | new_case | 待定 | 新 C | provisional / low-medium / 待定 | 待脚本计算 | — |
| D-018 | Git Bash 反斜杠路径被 tar 吃掉 | 草稿 | 需复核 | 无 | new_case | 待定 | 新 C | provisional / low-medium / 待定 | 待脚本计算 | — |
| D-019 | 必须询问被做成收尾附注 | 草稿 | 需复核 | C-013 校验挡在写盘后 / C-018 推拉闸门（均不直接同名） | new_case | 待定 | 新 C | provisional / low / task_retrospective 候选 | 待脚本计算 | 追问流程类 |
| D-020 | 读码推断冒充实测结论 | 草稿 | 需复核 | C-002 注释断言 / C-009 断言永远绿 / C-010 阴性对照 | link_archive | 待定 | 归档；related C-002/C-009/C-010 或新 C | — | — | 读码≠实测的元教训可能独立成 C |

## 候选统计（非最终）

- `new_case` 候选：11 条（D-005、D-007、D-010~D-013、D-015~D-019）。
- `link_archive` 候选：5 条（D-006、D-008、D-009、D-014、D-020）。
- `archive_only` / `blocked` 候选：0 条（需逐文件复核；发现无价值/敏感再改）。
- D-D：D-005/D-006 需先定主次；其余未见明显 D-D 重复。

## 复核要求（迁移实施前必须完成）

1. 逐条读 D 正文，填“最终动作”、目标 C/新 C、status/confidence/source、理由；证据级别 E1/E2/E3 写入复核备注。
2. 同根因一律 `link_archive`，不得改旧 C 正文/变体；如确需合并，另批确认。
3. 新 C 正文段哈希与 D 正文段哈希相等；D 归档哈希不变。
4. 隐私 BLOCK / 无根因红线 / 无可复用价值 → `blocked` 或 `archive_only`，不硬造 C。
5. 16 行全部有最终动作与证据后，才可进入切换前 staging 基线；产品负责人确认后才能执行切换。

**工作表状态：DRAFT，未执行迁移。**
