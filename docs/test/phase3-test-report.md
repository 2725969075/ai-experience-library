# Phase 3 测试报告（单向云同步）

> 阶段：Phase 3
> 日期：2026-11-25
> 契约基线：`docs/design/phase3-sync-contract.md` v1.0（含 T13 并发、镜像语义、T14/T15 回归；契约提交 `23c4379`）
> 测试环境：临时裸仓库 + 临时案例库；**不访问真实远端**；不推送真实库或 `~/.ai-casebook-test`
> 真实库：`~/.ai-casebook`，零写入
> 环境：Python 3.9.12 / Windows / Git Bash
> 范围：T1~T15、`check_core`、集成检查、SKILL/startup 同步指令；不接 hook、不迁移真实库、不分类旧草稿

---

## 一、结论摘要

- T1~T15 全部真实执行通过（`sync_memory.py --selftest` 42 PASS）；全部使用临时裸仓库与临时案例库，未访问真实远端。
- `check_core` 12 项退出 0；`check_integration` 退出 0；真实库与测试库 manifest 前后一致。
- 关键验收证据：
  - **T9 真实计时**：`manage create` 在远端挂起配置下实测 **0.511 秒**（上限 3 秒；另两次自测 0.476/0.764 秒），随后同步状态为 `failed/pending`，本地案例/索引完整。
  - **T6 索引编码复扫**：`00_index.md` 的 Base64 合成密钥被识别为 `secret-assignment`、`encoded=base64`，同步 `blocked`、退出 5、远端未创建；状态与结果不含完整值。
  - **T13 并发触发**：worker 持锁期间二次 trigger 实测 **0.453 秒**返回 `locked/pending`（另两次自测 0.547/0.485 秒）；锁释放后正常同步 `synced`。
  - **T14 状态原子写**：在 `syncing` 状态临时文件写完、`replace` 前强制进程退出（exit 17），主状态文件仍是旧的有效 JSON。
  - **T15 删除镜像**：本地删除文件后再次同步，克隆远端确认该文件不再存在。
- 本轮未发现同步推送逻辑失败；发现并修复 1 个测试夹具错误（T5 把 Path 传成字符串）和 1 个配置错误退出码问题（T7 端到端配置读取未包装为退出 2），修复后复跑全过。

---

## 二、按四分类的测试结果

### 2.1 已真实执行并通过

| 测试 | 证据 |
|---|---|
| `check_all.py`（core） | 退出码 0；12 项 core 检查全绿 |
| `sync_memory.py --selftest` | **42 PASS**（T1~T15 共 42 条断言） |
| `check_skill.py` | 退出码 0；SKILL 正文 336 行；触发短语/结构断言全绿 |
| `privacy_filter.py --selftest` | 47 PASS（规则与编码复扫未回归） |
| `manage_casebook.py --selftest` | 15 PASS（本地写命令语义未回归） |
| `search_memory.py --selftest` | 14 PASS（编号检索热修未回归） |
| `check_casebook.py --selftest` | 7 PASS |
| `migrate_casebook_ascii.py --selftest` | 10/10 PASS |
| `cloud_casebook.py --selftest` | 50/50 PASS（旧 backup/restore 未回归） |
| `check_all.py --integration --casebook ~/.ai-casebook-test` | 退出码 0；测试库索引可重建；安装副本漂移只读 WARN |
| T1 首次推送 | 退出 0；`status=synced`；`pending=false`；`retry_count=0`；归档备份不进入同步 |
| T2 远端不可达 | 退出 3；`failed`；`retry_count=2`；`pending=true`；本地摘要不变 |
| T3 超时注入 | 慢速 upload-pack；退出 3；有限时间返回；状态 `failed/pending` |
| T4 远端未知变更 | 退出 4；`conflict`；远端头保持未知变更新头；冲突副本含本地变更；本地未拉入远端内容 |
| T5 外部仓库内容 | 退出 4；`conflict`；外部 README 未进入本地、远端未被覆盖 |
| T6 隐私 BLOCK | 退出 5；`blocked`；远端未创建；`blocked_files` 含索引；状态/结果不含完整值或编码串 |
| T7 凭据 URL | 内嵌合成令牌的 URL 被拒绝；同步 CLI 使用含凭据配置退出 2；输出/状态不含令牌；无网络调用 |
| T8 重试上限 | `attempts=3`；`retry_count=3`；退出 3；无第 4 次尝试 |
| T9 非阻塞触发 | `manage create` 实测 **0.511s**（另两次 0.476s/0.764s）；退出 0；案例/索引完整；稍后同步状态 `failed/pending` |
| T9/T10 本地≠同步 | `manage` 输出无“synced/backed up”；status JSON 非 `synced`；本地事务未回滚 |
| T11 单向不拉取 | 远端新增文件后本地同步 → `conflict`；本地没有远端新增文件 |
| T12 禁用 | 退出 0；`disabled`；不创建远端分支 |
| T13 并发触发 | worker A 持锁；二次 trigger 实测 **0.453s** 返回 `locked/pending`（另两次 0.547s/0.485s）；A 超时结束；锁释放后同步 `synced` |
| T14 状态原子写中断 | worker 退出 17；主状态文件仍为 `{"status":"pending","pending":true,"marker":"old"}` 的有效 JSON |
| T15 删除镜像 | 新增文件同步 → 删除后同步 → 克隆远端确认文件不存在 |
| 真实库保护 | 93 文件 / 393,625 字节 / 摘要 `0fe1c61c…`，前后一致 |
| 测试库保护 | 100 文件 / 414,468 字节 / 摘要 `4cddba7a…`，前后一致 |

#### T6 索引编码复扫证据

```text
PASS T6 索引文件编码复扫命中（encoded=base64）
T6_INDEX_HIT {"path": "00_index.md", "rule": "secret-assignment", "encoded": "base64"}
PASS T6 隐私 BLOCK：退出5/blocked
PASS T6 远端未创建
PASS T6 blocked_files 含索引
PASS T6 状态/结果不含完整值
```

- 索引文件在塞入 Base64 片段后仍通过 `check_casebook`：说明扫描发生在账目校验之后、远端接触之前。
- 同步结果只记录相对路径、规则名和 `encoded=base64` 标签，不含完整值、掩码预览或文件内容。

#### T9 真实计时证据

```text
T9_LOCAL_CREATE_SECONDS 0.511
PASS T9 本地 create < 3s（真实计时 0.511s）
PASS T9 本地写入成功且有 dedup 行
PASS T10 本地输出不宣称同步成功
PASS T9 稍后状态 failed/pending，非 synced
PASS T9 status JSON failed/pending
```

- 计时使用 `time.perf_counter()` 包住真实 `manage_casebook.py create` 子进程；远端为慢速 upload-pack（挂起注入），同步超时 1 秒、尝试 1 次。
- 本地命令返回后案例与索引已存在；同步 worker 异步执行，状态稍后为 `failed/pending`。3 秒上限是本机实测，不是跨机器 SLA。

#### T13 并发触发证据

```text
PASS T13 worker A 持锁中
T13_SECOND_TRIGGER_SECONDS 0.453
PASS T13 二次 trigger 立即返回 locked/pending
PASS T13 worker A 超时结束
PASS T13 锁释放后正常同步
```

- 第二个 trigger 在锁被占用时只写 `pending=true` 并返回 `reason=locked`，没有并行推送；worker A 结束后，把配置切到可用远端再同步成功。

#### T14 状态原子写中断证据

```text
PASS T14 状态写入中断退出 17
T14_STATE_AFTER {"status": "pending", "pending": true, "marker": "old"}
PASS T14 主状态文件仍是旧的有效 JSON
```

- 测试专用环境变量让 worker 在 `syncing` 状态临时文件写完、`os.replace` 前强制退出；主状态文件未被半份 JSON 覆盖。
- 这是进程级中断，不是断电/内核崩溃；验证的是“临时文件 + fsync + 原子替换”的写入顺序。

#### T15 删除镜像证据

```text
PASS T15 首次镜像同步
PASS T15 新增文件同步
PASS T15 删除后同步
PASS T15 远端不再包含已删除文件
```

- 对应契约 4.1/第 8 节：远端是完整快照镜像，本地删除会反映到远端；不承诺保留已删除文件。

### 2.2 已真实执行但失败

| 问题 | 现象 | 处理 | 复跑 |
|---|---|---|---|
| T5 测试夹具调用错误 | 首次运行 `sync_memory --selftest` 在 T5 抛出 `AttributeError: 'str' object has no attribute 'with_name'` | `cloud.seed_remote` 需要 `Path`，测试传了字符串；改为 Path | 全量 42 PASS |
| T7 配置错误退出码 | 含凭据配置的 sync CLI 首次返回 1，与契约“参数/配置错误退出 2”不符 | `cloud.load_config` 内部已校验并抛 `CloudError`，sync 包装只包住第二次校验；改为包装整个读取调用 | T7 两项通过，全量 42 PASS |
| 安装副本漂移 | 集成检查报告安装副本缺少 19 个文件、17 个文件内容不同 | 预期：安装副本未同步；Phase 4 前需授权 | 集成层退出 0，仅 WARN |

说明：T5 是测试代码错误；T7 是配置读取异常未包装的产品错误，已修复；同步推送逻辑未发现失败。

### 2.3 仅静态检查

- `SKILL.md` 与 `references/startup-prompt.md` 的同步指令是文本规则；尚未在全新 Qoder 会话中验证模型是否主动读取同步状态、是否避免把本地成功说成同步成功。
- 旧 `cloud_casebook.py backup` 仍使用旧的 `scan_privacy` 路径；Phase 3 自动同步走 `sync_memory.py` + `cloud.scan_sync_snapshot`（基于 `privacy_filter`）。旧命令保留为兼容手动工具，不在 Phase 3 自动同步验收路径内。
- `sync_memory.py` 未加入 `check_skill.REQUIRED`；它由 `check_all` 的 `sync memory` 自测覆盖。发布包文件完整性由 `check_skill --release` 另行检查（本轮未跑发布包构建）。
- 安装副本同步只做只读漂移报告，未覆盖；按约定留到 Phase 4 前授权。
- `manage` 的 `update/status` 触发与 `create` 共用同一 `trigger_sync`，但 T9 只对 `create` 做了 3 秒计时；`update/status` 未分别计时。
- `manage` 对 trigger 子进程设 2 秒保护超时；T9 的 0.511s/0.476s/0.764s 包含该调用。超时只产生 WARN，不改变本地退出码。
- T14 验证的是进程级中断，未验证断电、内核崩溃或文件系统损坏等硬件级中断。
- T9 的 3 秒上限仅在本机实测（三次：0.511s、0.476s、0.764s），不是跨机器性能承诺。

### 2.4 尚未测试

- 真实 GitHub/Gitee 远端、真实网络、真实凭据与 OAuth/SSH Agent。
- 多设备并发写、真实远端竞争与人工冲突处理流程。
- POSIX 文件锁/分离进程分支（本机 Windows 已测）。
- 超过 200 条案例、大资产文件或慢磁盘下的同步耗时与上下文经济性。
- 真实库迁移后的同步（Phase 5）。
- 安装副本同步（Phase 4 前授权）。
- 旧 `cloud_casebook.py backup/restore` 对真实远端的端到端行为（只在临时裸仓库自测）。
- 电源中断/内核崩溃下的状态文件持久性（只测进程退出）。
- 真实新会话中模型对同步状态的读取与汇报遵循度（观察项，非门禁）。
- Playbook 内容专门同步用例；当前由快照整体覆盖，未单列内容断言。

---

## 三、契约补充的落地

| 补充 | 落地 | 证据 |
|---|---|---|
| T13 并发触发 | `sync_memory.sync_once` 使用独占锁；锁被占用返回 `locked/pending`；T13 自测 | T13 二次 trigger 0.453s（另两次 0.547s、0.485s）；A 结束后锁释放并同步成功 |
| 完整快照镜像 | `attempt_push` 清空目标后复制完整快照；契约 4.1/8 声明镜像非备份 | T15 删除文件后远端不再包含 |
| 11.4 整体中止 | `SyncBlocked` 在远端接触前抛出；状态 `blocked`、退出 5、远端不变 | T6 索引/规则命中后远端未创建，无分文件推送 |
| T14 状态原子写 | 临时文件 + `fsync` + `os.replace`；测试专用崩溃环境变量 | exit 17 后主状态仍为旧有效 JSON |
| T15 删除镜像 | 快照整体替换；T15 自测 | 删除后克隆远端无该文件 |

---

## 四、Phase 3 变更文件清单

### 新增

- `scripts/sync_memory.py`：trigger/sync/retry/status、分离 worker、版本检测、冲突副本、隐私阻断、重试上限、状态原子写、T1~T15 自测。
- `docs/design/phase3-sync-contract.md`：v1.0 契约基线（Draft 后 2 处补充 + T13/T14/T15）。
- `docs/test/phase3-test-report.md`：本报告。

### 修改

- `scripts/cloud_casebook.py`：`run_git` 支持动态超时；新增 `scan_sync_snapshot`（基于 `privacy_filter`）；旧 backup/restore 业务逻辑未改。
- `scripts/manage_casebook.py`：本地 create/update/status 成功后触发分离同步；主命令退出码与事务不变；测试可禁用/覆盖配置。
- `scripts/privacy_filter.py`：新增 `scan_file` 入口；规则未改。
- `scripts/check_all.py`：core 增加 `sync_memory.py --selftest`。
- `SKILL.md` / `references/startup-prompt.md`：增加云同步状态、单向镜像、隐私/凭据与不承诺实时一致的指令；不接 hook。

### 未修改

- 案例格式、索引语义、`search_memory.py`、`check_casebook.py` 校验语义、真实库、测试库、安装副本、云端配置。
- 未访问真实远端；未推送真实库或测试库。

---

## 五、回滚说明

1. **源码**：Phase 3 新增文件可移除；`cloud_casebook`/`manage`/`privacy_filter`/`check_all`/`SKILL`/`startup-prompt` 的改动可按提交回退。
2. **测试数据**：T1~T15 全部在系统临时目录；临时裸仓库与案例库可丢弃；真实库/测试库 manifest 未变。
3. **状态/配置**：测试只写临时配置目录；未改 `~/.ai-dev-gate/cloud.json`/`state.json`。
4. **安装副本**：未同步；漂移是预期的。

---

## 六、停止声明

Phase 3 交付完成：契约 v1.0、`sync_memory.py`、自动分离触发、隐私/凭据边界、T1~T15 离线测试与四分类报告。

- 未接 hook、未访问真实远端、未迁移真实库、未同步安装副本。
- 成功标准只断言脚本退出码、状态标记、重试上限与冲突/阻断清单；不承诺远端实时一致。
- 等待产品负责人验收；验收前不继续增强功能。
