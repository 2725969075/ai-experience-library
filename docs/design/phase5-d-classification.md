# Phase 5 D 分类工作表（逐文件复核 · 真实库 staging）

> 16 条 D 的逐文件复核结果，随 staging 交付，待产品负责人核对 16 行后才进入切换确认。
> 编号口径：C-001~C-031 为真实库旧案例；C-032~C-042 为真实库 staging 新编号；测试库同号不同物。
> 正文段哈希：D 原文与新 C 的正文段必须相等；D 归档原字节不变。
> `legacy_redline=true` 为迁移例外：保留原长红线，checker 只 WARN；新写案例仍 ≤30。该例外需产品负责人 staging 复核确认。

| ID | 形状名 | 当前元数据 | 证据 | 重叠 | 最终动作 | 目标/新 C | status/confidence/source | legacy_redline | D_body_hash | new_C_body_hash | equal | 理由 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D-005 | 第三方库大版本升级的构造签名 | 家族 §A；无创建日期/状态 | 真实事故（2026-11-03）；升级后仍按旧构造签名调用，静态导入未覆盖真实连接路径 | D-006 同域；D-005 为主 | new_case | C-032 | provisional/medium/execution_failure | true | 2f639687c4f38414 | 2f639687c4f38414 | OK | 有真实事故与修复路径；根因是依赖大版本签名变化未被真实构造路径覆盖；new_case |
| D-007 | 分页响应的两种形状 | 家族 §C；无创建日期/状态 | 真实分页接口两种形状；测试只验状态码，消费端字段未验 | 无明显旧 C 同根因 | new_case | C-033 | provisional/low/execution_failure | false | 31fd79fe3572b736 | 31fd79fe3572b736 | OK | 可分案；根因是响应形状未统一+断言未覆盖消费端字段；new_case |
| D-010 | 开工未查案例库，重复踩同日已录坑 | 家族 §J；无创建日期/状态 | 开工未读索引，重复踩同日已录坑；读侧无强制消费动作 | C-029 收尾沉淀自检（写侧）；本项是读侧 | new_case | C-034 | provisional/low/self_detected | false | f30ca10326dc0a80 | f30ca10326dc0a80 | OK | 读侧循环缺口独立成案；related C-029；new_case（real staging C-034，与测试库 C-034 不同） |
| D-011 | Lua __newindex 只挡不存在的键 | 家族 §I；无创建日期/状态 | 自验只读对了；__newindex 只拦 raw 缺失键，已有键写不被拦 | 无明显旧 C 同根因 | new_case | C-035 | provisional/low/self_detected | true | 314ae7743cc28520 | 314ae7743cc28520 | OK | 语言机制陷阱独立成案；长红线保留 legacy_redline；new_case |
| D-012 | LuaJIT 字节码 dump 的三个反直觉事实 | 家族 §I；无创建日期/状态 | 字节码 dump 的 proto0/索引方向/lua_dump strip 三点反直觉事实 | 无明显旧 C 同根因 | new_case | C-036 | provisional/low/self_detected | true | 7c907fb308761a42 | 7c907fb308761a42 | OK | 格式契约类知识独立成案；长红线 legacy_redline；new_case |
| D-013 | 案例只存形状不存操作知识，同项目续作复用不了 | 家族 §J；无创建日期/状态 | 开工真查库仍复用不了；案例只存形状不存同项目操作知识 | C-029 沉淀自检（写侧质量）；本项是读侧内容质量 | new_case | C-037 | provisional/low/task_retrospective | true | 67ccd7af757b5caf | 67ccd7af757b5caf | OK | 同项目续作知识层缺失独立成案；related C-029；长红线 legacy_redline；new_case |
| D-015 | 生成文本反斜杠转义成控制字符 | 家族 §B；无创建日期/状态 | 生成文本反斜杠被当转义；落盘出现不可见控制字符 | C-027 落盘编码/BOM（相关但不同：转义 vs 编码） | new_case | C-038 | provisional/low/execution_failure | false | 292be00d63a0f99d | 292be00d63a0f99d | OK | 转义完整性独立成案；related C-027；new_case |
| D-016 | 技能备份目录被二次加载 | 家族 §K；状态草稿；创建日期 2026-11-24；命中 1 | 备份放到 skills/ 下被二次注册；移出后消失 | 无旧 C；Phase 4 安装/hook 域 | new_case | C-039 | provisional/medium/execution_failure | false | d8a6cd4cf2d6f710 | d8a6cd4cf2d6f710 | OK | 真实操作经过；独立成案；new_case（real staging C-039） |
| D-017 | Windows 内联校验反引号被提前解析 | 家族 §B；状态草稿；创建日期 2026-11-24 | python -c 内联校验含反引号，shell 先解析；独立脚本可隔离 | 无旧 C | new_case | C-040 | provisional/low/execution_failure | false | cede40db85d88de8 | cede40db85d88de8 | OK | Windows/Git Bash 参数边界陷阱独立成案；new_case |
| D-018 | Git Bash 反斜杠路径被 tar 吃掉 | 家族 §B；状态草稿；创建日期 2026-11-24 | Windows 反斜杠路径传 GNU tar 被转义；POSIX 路径可复现 | 无旧 C | new_case | C-041 | provisional/low/execution_failure | false | f44528fb9ec25ed9 | f44528fb9ec25ed9 | OK | 路径/参数转换层陷阱独立成案；new_case |
| D-019 | 必须询问被做成收尾附注 | 家族 §J；状态草稿；创建日期 2026-11-24 | 必须询问被压缩成收尾附注；用户指出才暴露 | C-013/C-018 流程相关，但非同一根因 | new_case | C-042 | provisional/low/task_retrospective | false | c2f6d31003901d99 | c2f6d31003901d99 | OK | 交互步骤被陈述吞掉独立成案；new_case（real staging C-042） |
| D-006 | 兼容分支用了高版本参数 | 家族 §A；无创建日期/状态 | fallback 分支按新版 API 写，未在目标旧版本真跑 | 与 D-005 同根因（版本兼容未在真实目标版本验证） | link_archive | C-032 | provisional/low/execution_failure | false |  |  | - | 同根因不合并进旧 C（正文零改动）；归档并 related real-staging C-032 |
| D-008 | 重定向输出下的 GBK 日志 | 家族 §B；无创建日期/状态 | 重定向日志触发 GBK 编码错误；终端显示正常不代表输出目标可写 | C-027 落盘编码；C-028 测量编码；同编码未显式固定域 | link_archive | C-027 | provisional/low/execution_failure | false |  |  | - | 同根因不合并进旧 C；归档并 related C-027 |
| D-009 | 显示口径不等于实际口径（数字不自解释） | 家族 §I；无创建日期/状态 | 显示数字（权重×100）被当成概率解读；未追溯公式 | C-017 诊断卡与判分口径漂移（显示≠实际） | link_archive | C-017 | provisional/low/task_retrospective | false |  |  | - | 同根因不合并进旧 C；归档并 related C-017 |
| D-014 | 提纯按文件名误删核心资产 | 家族 §J；无创建日期/状态 | 提纯按文件名删除核心资产；未列用户用途/依赖 | C-030 清理按身份/空数据；C-025 资产流水线 | link_archive | C-030, C-025 | provisional/low/task_retrospective | false |  |  | - | 同删除范围/资产域；不合并进旧 C；归档并 related C-030/C-025 |
| D-020 | 读码推断冒充实测结论 | 家族 §I；状态草稿；创建日期 2026-11-24 | 读码推断被写成实测结论；真跑发现不成立 | C-002 注释断言；C-009 断言永远绿；C-010 阴性对照 | link_archive | C-002, C-009, C-010 | provisional/low/task_retrospective | false |  |  | - | 同读码/实测证据等级族；不合并进旧 C；归档并 related C-002/C-009/C-010 |
