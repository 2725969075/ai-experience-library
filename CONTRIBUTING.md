# 维护与贡献指南

当前版本：v2.0.2（2026-11-27）。安装与发布 Tag 见 `AI_INSTALL_GUIDE.md`。

`ai-experience-library` 的核心资产是真实事故的形状和可复用操作知识，不是通用方法论。维护前先读：

- `references/protocol-v3.4.md`：验证闸门、事故触发和完成宣称约束；
- `~/.ai-casebook/Rules_Structure.md`：案例结构、编号和操作手册规范；
- `AI_INSTALL_GUIDE.md`：P1/P2 Hook、配置、核心组件和授权边界。

## 一、新增案例

### 1. 确认真实触发

至少命中一项：

- 同一问题调试超过两轮；
- 推翻自己先前的结论；
- 用户报障且第一判断不成立；
- “验证通过”后被推翻；
- 修复耗时超过预估两倍。

条目还必须能回答：“它能让 AI 多识别出哪类变体？”答不出就不入库。

### 2. 先查重

1. 用 `search_memory.py` 或 v2 索引查重；
2. 命中同形状 v2 案例时用 `manage_casebook.py update --note` 追加证据；
3. 两边都无匹配才准备正文并用 `create` 新建 C- provisional 案例；
4. legacy 库按旧索引只读；旧 D-/legacy C- 在 v2.0 中不更新。

### 3. 按模板写

正文至少包含信号、事故、根因、红线、检查和 `*变体*`；不要预写家族、命中次数或状态。检查动作必须能机械执行或明确复查。

### 4. 脱敏

不写入真实姓名、学号、工号、手机号、邮箱、账号、订单号、数据库表名、客户名称、内部地址、密钥或机器绝对路径。

### 5. 建稿与账目

```bash
python scripts/manage_casebook.py create --casebook <库路径> --source <正文.md> \
  --origin execution_failure --dedup-checked
```

脚本分配 C- 编号、状态 provisional、hit_count=0，并立即写入 v2 索引。每次写操作后运行 `python scripts/check_casebook.py --casebook <库路径> --mode auto`，退出码为 0。

### 6. 命中、转正与丢弃

- 后续证据：`update C-xxx --casebook <库路径> --note "日期 + 新证据"`；追加变体、hit_count+1、updated_at 更新。
- 可信度/生命周期：`status C-xxx --casebook <库路径> --to verified/superseded/archived --reason "<理由>"`；verified 需要 medium/high confidence。
- 旧 D-/legacy C- 与真实案例库在 v2.0 中保持只读；不再使用三次命中/promote/discard。测试库写入不得绕过 `sediment.py` 的路径守卫。
- 写操作失败回滚；索引由案例重建，失败不留下半套状态。

## 二、修改规则

1. 新规则必须直接服务于真实验证、事故检索或错误沉淀。
2. 通用开发方法论不进入本 Skill；需要时另建 Skill。
3. 能机器检查的规则必须给出脚本或明确检查命令。
4. 不能机器检查的规则必须给出正例、反例和复查方式。
5. 新增案例引用前先查索引；包内不存在的作者编号才可加入 `assets/external_case_ids.txt`。
6. 修改后必须做正反向验证，不能用脚本退出 0 冒充目标修复已验证。

## 三、云端备份

- 安装方必须向使用者提供选项（不启用/GitHub/Gitee）并记录选择：不启用运行 `choose local`，启用走 `setup`；未明确选择不得上传，不得代替使用者选择。
- 只连接用户提供的 GitHub/Gitee 专用仓库，默认私有分支或独立子目录；不索取或保存令牌。
- 上传前运行隐私检查，覆盖案例、手册和资产；发现问题即修复内容后重试，不绕过检查。
- 配置 `auto_sync=true` 时受管写命令触发分离同步；未启用自动同步时，直接改手册或资产后运行 `python scripts/cloud_casebook.py backup`。本地写成功不等于同步成功。
- 本地成功但云端失败返回 2，保留本地写入并标记待备份；不得强推覆盖远端。
- 恢复已有目录前先跑 `restore --dry-run`，确认后使用 `restore --yes`，原目录会整体移走备份。
- 云端自测只能使用临时裸仓库；`check_all.py` 不访问真实账号或仓库。

## 四、修改脚本

- 使用 Python 3.9+ 标准库；
- UTF-8 输出，Windows 控制台显式配置编码；
- 不写机器绝对路径，路径从 `__file__` 或参数推导；
- 每个新脚本带 `--selftest` 或可复现正反例；
- 退出码 0 表示通过，非 0 表示失败；
- 不在警告失败时返回 0。

## 五、重新发布前检查

- [ ] `python scripts/check_all.py`（core）退出码 0；
- [ ] `python scripts/check_all.py --integration --casebook <测试库>` 退出码 0（安装副本漂移默认只报告）；
- [ ] `python scripts/check_skill.py` 退出码 0；
- [ ] 发布包用 `git archive` 打包，或手工剔除 `.git`、`.idea`、`__pycache__`、`*.pyc/*.pyo`、`*.tmp/*.bak*/*.log`；
- [ ] 解压后 `python scripts/check_skill.py --release .` 退出码 0，并记录文件数；包内没有嵌套 `SKILL.md`；
- [ ] 新案例已脱敏、查重并更新 v2 索引；对账行与转正链一致；
- [ ] `python scripts/manage_casebook.py --selftest` 退出码 0；
- [ ] `python scripts/cloud_casebook.py --selftest` 退出码 0，且未访问真实账号；
- [ ] 包内没有真实案例库目录、个人日志、设备信息、测试数据或本地配置；
- [ ] `.gitignore` 已覆盖真实案例库、日志、测试数据和密钥，暂存区已逐项复核；
- [ ] `AI_INSTALL_GUIDE.md` 使用固定发布 Tag，并完整列出 P1 `recall_hook.py`、P2 `sediment_hook.py`、配置与核心组件；
- [ ] 未提交密钥、客户数据或机器绝对路径；
- [ ] 通用方法论仍留在 Skill 外部；
- [ ] 版本记录已说明变更和验证结果。

## 六、许可

贡献即表示同意以 [MIT](LICENSE) 许可发布。
