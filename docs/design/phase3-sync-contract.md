# Phase 3 云同步契约（v1.0 · 已确认基线）

> 阶段：Phase 3 —— 云同步（单向推送 + 版本检测）
> 状态：**已由产品负责人确认（2026-11-25），含 2 处补充；本文件为 Phase 3 实现与验收依据**
> 依据：`ai-dev-gate2.0架构.md`（9.1~9.6、10.4、12.2）、Phase 1/2 契约、现有 `cloud_casebook.py` 的确定性能力、Phase 3 主控四条要求
> 范围：同步方向、版本检测、冲突与副本、非阻塞触发、重试上限、同步内容隐私扫描、凭据边界、离线测试与验收
> 数据安全：测试只使用临时裸仓库与临时案例库；**不访问真实远端**；不推送真实库或 `~/.ai-casebook-test`；不接 hook。
>
> **已确认补充：**
> 1. 增加 T13 并发触发：worker 持锁期间二次 trigger 立即返回、`pending=true`、无并行推送；锁释放后正常同步。
> 2. 明确“同步是完整快照镜像”：本地删除会反映到远端；第 8 节声明远端是镜像不是备份，不承诺保留本地已删除文件（Git 历史可能保留，但不作为承诺）。
> 3. 11.4 已裁决：BLOCK 维持“本次同步整体中止”，不改分文件规则；12 条确认清单全部确认。
> 4. 实现补充 T14（状态原子写中断）与 T15（删除镜像）作为验收关注点的可测回归。

---

## 0. 决策摘要（契约选择，待确认）

| 决策项 | 本契约选择 | 理由 | 影响 |
|---|---|---|---|
| 同步方向 | 只做本地 → 远端的单向推送；不 pull、不双向、不自动合并、不 rebase、不 force push | Phase 3 四条要求第 ② 条；单向是可验证的最小闭环 | 远端未知变更只能标记冲突，不能自动吸收 |
| 版本检测 | 记录上次成功推送的远端提交；推送前观察远端分支头，与记录不一致即冲突 | 显式版本比对比“看文件像不像”可靠 | 远端被其他设备更新时拒绝覆盖 |
| 冲突处理 | 远端不变、本地不变；在案例库外保留本地冲突快照与远端头信息 | “拒绝覆盖、标记冲突、保留副本” | 不产生自动合并，不静默丢失任何一侧 |
| 触发时机 | 本地 `create/update/status` 成功后启动独立同步 worker；主命令不等待 | 冻结决策：本地写入成功 ≠ 同步成功；同步不阻塞主线 | 主命令退出码只由本地事务决定 |
| 非阻塞 | worker 分离运行；有单次超时与总重试上限；启动失败只记 WARN 与 pending | 远端挂起/凭据不可用时任务仍能继续 | 同步结果通过状态文件异步可见 |
| 重试 | 单次同步运行最多 `max_attempts` 次；达到上限写 `failed`，不无限重试 | 满足“重试上限”断言 | 人工 `retry` 可发起新一轮，仍受同一上限 |
| 同步内容 | 案例库快照（含索引、规则、手册、草稿与归档历史），排除缓存、锁、备份、冲突副本与临时文件 | 要求 ③ 明确包含非案例文件 | 索引等文件同样过隐私闸 |
| 隐私闸 | 冻结快照后逐文件调用 `privacy_filter`；BLOCK 命中则本次同步整体中止，远端不变 | 防止索引引用未推送的案例，产生不一致远端；不自动改写内容 | 被拦文件留在本地，需人工删除/抽象后重试 |
| 凭据 | 配置 URL 不得内嵌账号/密码/令牌；日志与状态只保存脱敏错误；使用系统 Git 凭据或 SSH Agent | 要求 ③ | 凭据不进入案例库、日志、状态或远端快照 |
| 成功标准 | 只断言脚本行为：退出码、状态标记、重试次数、冲突/阻断文件清单 | 要求 ④；不承诺实时一致 | 远端内容核对只作诊断，不作为实时镜像承诺 |
| 测试环境 | 临时裸仓库 + 临时案例库；错误 URL 与超时注入制造失败；不依赖真实远端 | 要求 ①；沿用现有云自测模式 | 测试可离线、可重复、无凭据 |

---

## 1. 角色与流程

### 1.1 职责边界

| 角色 | 负责 | 不负责 |
|---|---|---|
| 本地写入（`manage_casebook.py`） | 案例/索引/事务/本地校验 | 等待同步成功、回滚本地写入 |
| 同步 worker（`sync_memory.py`） | 快照、版本检测、隐私扫描、提交、推送、状态、重试、冲突副本 | 语义合并、改写案例内容、删除本地文件 |
| 远端（Git 仓库） | 保存上次推送的快照与提交历史 | 被强行覆盖、被双向拉取 |
| AI | 读出同步状态；不把本地成功说成同步成功；必要时提示用户处理冲突 | 直接改同步状态、手写远端内容 |

### 1.2 闭环

```text
本地写事务提交成功
   │
   ├── 同步未配置/禁用 ──→ 本地成功；status=disabled
   │
   └── 已配置 ──→ 启动分离 worker（主命令立即返回）
                        │
                        ▼
                 冻结案例库快照
                        │
                        ▼
                 账目校验 + privacy_filter 扫描
                        │
             ┌──────────┴──────────┐
             │ BLOCK               │ 通过
             ▼                     ▼
      status=blocked          远端版本检测
      远端不变                      │
                          ┌─────────┴─────────┐
                          │ 未知变更           │ 与记录一致/新远端
                          ▼                    ▼
                   status=conflict        建提交并推送
                   保留本地副本                 │
                          │              ┌─────┴─────┐
                          │              │ 成功       │ 失败/超时
                          │              ▼            ▼
                          │        status=synced  status=failed/pending
                          │              │            │
                          └──────────────┴────────────┘
                                         │
                                  状态文件异步可见
```

- “立即触发”指本地提交后立即启动同步任务，不等待同步成功（架构 9.1）。
- 同步失败不改变本地命令的退出码，也不回滚案例、索引或变体。

---

## 2. 两条冻结决策的可测试断言

### 2.1 D1：本地写入成功 ≠ 同步成功

**断言 D1-a**：`manage_casebook.py create/update/status` 的退出码和落盘结果只由本地事务决定。

- 构造：同步配置指向不可达的本地路径（错误 URL），本地执行一次合法 `create`。
- 期望：
  - `create` 退出 0，输出 `CREATED …` 与 `dedup-checked=yes`；
  - 案例文件与索引行存在，内容哈希正确；
  - `sync_memory.py status --format json` 的 `status` 不是 `synced`（为 `failed`/`pending`/`conflict`/`blocked`），`pending=true`；
  - 本地案例、索引、对账行均未被回滚或删除；
  - 主命令输出不出现“同步成功/已备份”类字样。

**断言 D1-b**：同步成功也不能反过来改变本地写入的结论。

- 构造：本地 `create` 因校验失败退出 1（例如红线超长），同步配置有效。
- 期望：同步 worker 不被启动；状态保持原值；不存在“本地失败但同步成功”的记录。

**断言 D1-c**：状态必须区分本地与远端。

- `status` 至少返回 `status`、`pending`、`last_pushed_commit`、`manifest_hash`、`local_digest`；
- `local_digest != manifest_hash` 时，即使上次推送成功，`pending` 也必须为 true（本地有新变更未推送）。

### 2.2 D2：同步不阻塞任务主线

**断言 D2-a**：远端挂起时，本地写入在固定时间内完成。

- 构造：临时裸仓库的 `pre-receive` 钩子 sleep（模拟远端挂起），同步超时设为 1 秒、尝试 1 次。
- 期望：本地 `create` 在 3 秒内返回，退出 0；案例与索引完整；同步 worker 稍后把状态写为 `failed`/`pending`。

**断言 D2-b**：手动同步也有硬超时，不存在无限等待。

- `sync_memory.py sync --timeout <n>` 对每个 Git 操作设置硬超时；远端不响应时在有限时间内返回非 0；
- 禁止交互式凭据提示（Git 终端提示关闭），凭据缺失必须快速失败，不得挂起等待输入。

**断言 D2-c**：同步启动失败不得回落为“同线程阻塞”。

- 若分离 worker 无法启动，只写 `WARN sync: ...` 与 `pending=true`，不改为同步执行，不影响本地退出码。

---

## 3. 同步模型

### 3.1 单向推送

- 本地案例库是唯一知识源；远端只接收推送，不被拉入本地案例库。
- 同步 worker 可以为了构建提交而克隆远端到**临时工作区**，但不得把远端内容复制进本地案例库，也不得在本地案例库执行 merge/rebase。
- 禁止 `git push --force`、`--force-with-lease`、`push -f`；非快进推送失败一律按冲突处理。
- 现有 `restore_casebook` 是独立手动工具，不属于同步流程；同步 worker 不得调用它。

### 3.2 触发机制

- 配置启用且 `auto_sync=true` 时，`manage_casebook.py` 在本地事务提交成功后调用 `sync_memory.py trigger`：
  - `trigger` 只负责启动分离 worker 并立即返回，不读取/不等待远端；
  - 主命令不因 trigger 的失败改变退出码；
  - 通过 `AI_DEV_GATE_SYNC_CONFIG`（非秘密环境变量）可指定测试配置，默认 `~/.ai-dev-gate/cloud.json`。
- 未配置或禁用：不启动 worker，不提示用户选择；`status=disabled/not_configured`。
- 直接改文件（绕过 `manage`）不自动触发；需要用户手动运行 `sync_memory.py sync`。这是指令与 CLI 的边界，不是 hook。
- 并发触发：worker 使用独占锁；锁被占用时新 trigger 只标记 `pending=true` 后退出，不并行推送。T13 覆盖“持锁期间二次触发立即返回、锁释放后正常同步”。
- 分离 worker 的 stdout/stderr 写入 `~/.ai-dev-gate/sync.log`（仅脱敏摘要），或丢弃；状态文件是唯一权威结果。

### 3.3 版本检测与冲突

同步 worker 在推送前：

1. 观察远端分支头 `remote_head`；记录在状态中（不写入案例库）。
2. 与状态中的 `last_pushed_commit` 比较：
   - 远端分支不存在且从未推送过 → 允许首次推送；
   - `remote_head == last_pushed_commit` → 继续；
   - 远端内容摘要与本地快照摘要相同 → 视为已同步，不重复提交；
   - 其他情况 → `ConflictError`，状态 `conflict`。
3. 远端分支已有内容但没有本工具标记（`.ai-dev-gate-backup.json`）→ 冲突，拒绝覆盖外部内容。
4. 推送不使用 force；推送前若远端再次变化（non-fast-forward）→ 冲突。

冲突时：

- 远端分支头保持不变；
- 本地案例库保持不变；
- 在案例库外写冲突快照：`~/.ai-dev-gate/conflicts/<时间戳>/`，包含本地快照副本与 `manifest.json`（本地摘要、远端头、上次推送提交、时间、原因）；
- 状态写 `conflict`、`pending=true`，并记录快照路径；
- 不自动合并、不自动解决、不删除任何一侧；人工处理后可显式 `retry`，仍走同一版本检测。

### 3.4 重试与上限

- `max_attempts` 默认 3，可由配置或 CLI 覆盖；每次运行最多尝试该次数。
- 每次尝试记录 `retry_count`；达到上限后写 `failed`、`pending=true`，停止自动重试。
- 退避间隔有上限；测试可设 `--backoff 0` 或等价参数以避免等待。
- 一次成功运行把 `retry_count` 归零；一次失败运行保留 `retry_count=attempts`。
- 人工 `retry` 发起新一轮运行，仍受 `max_attempts` 限制；不会无限循环。
- 错误摘要进入状态前必须脱敏；不得拼接完整命令、URL 凭据或文件内容。

### 3.5 状态机

状态标记固定为：

| 状态 | 含义 | pending |
|---|---|---|
| `disabled` | 用户选择纯本地或配置禁用 | false |
| `not_configured` | 没有配置记录 | false |
| `pending` | 本地有变更待同步，或上次失败待重试 | true |
| `syncing` | worker 持有锁、正在执行 | true |
| `synced` | 上次推送成功且本地摘要等于已推送摘要 | false |
| `failed` | 本次运行达到重试上限或不可重试错误 | true |
| `conflict` | 远端未知变更/外部内容，拒绝覆盖 | true |
| `blocked` | privacy_filter BLOCK，本次同步中止 | true |

- 有效状态由存储状态 + 当前本地摘要计算：存储 `synced` 但本地摘要已变化 → 对外显示 `pending`。
- 状态写入必须原子替换；worker 崩溃不得留下半份 JSON。

### 3.6 退出码

`sync_memory.py sync` / `retry`：

| 退出码 | 含义 | 典型状态 |
|---|---|---|
| 0 | 成功、已一致、禁用或未配置（本地放行） | `synced` / `disabled` / `not_configured` |
| 1 | 未预期内部错误 | `failed` |
| 2 | 参数/配置错误 | 不写状态或保持原状态 |
| 3 | 同步失败/超时/达到重试上限；本地数据完整 | `failed`/`pending` |
| 4 | 冲突；远端未覆盖，本地副本已保留 | `conflict` |
| 5 | 隐私 BLOCK；本次推送中止，远端不变 | `blocked` |

- `status` 默认退出 0（可读即成功），用 JSON 的 `status` 字段区分；配置不可读退 2。
- `trigger` 默认退出 0（已排队/无需同步）；`--wait` 时返回 worker 的同步退出码，仅供测试/CLI 显式使用。
- `manage` 永远忽略 trigger 的退出码与同步状态。

---

## 4. 同步内容与隐私

### 4.1 同步集（完整快照镜像）

同步是**完整快照镜像**：每次成功推送都让远端分支等于当次本地快照。本地删除文件后，下一次成功推送会让该文件从远端快照中消失；本地重命名同理。需要长期保留的历史版本应另行归档，不能依赖本同步流程“保留已删除文件”。

同步内容包含：

- `cases/C-*.md`、`cases/_drafts/**`（legacy 草稿保留，不改写）；
- `playbooks/**`（含 `00_playbooks_index.md`、手册与资产）；
- `00_index.md`、`Rules_Structure.md`；
- `config/settings.json`（仅检索配置，不含凭据）；
- `archive/ledger-history.md` 等知识历史。

排除：

- `.git/`、`__pycache__/`、系统临时文件、`*.tmp`、`*.bak`、锁文件；
- `archive/index-backup-*`、冲突副本目录、同步临时工作区；
- 任何凭据文件（见 4.4）。

### 4.2 冻结快照

- 同步开始时把案例库复制到临时快照；后续账目校验、隐私扫描、摘要计算、提交内容全部针对同一份字节。
- 扫描之后对实时案例库的并发写入不得进入本次推送；它们只会让本地摘要与已推送摘要不同，下一次 trigger 再同步。
- 每次推送前对快照运行 `check_casebook --mode auto`（测试库可能含 legacy）或 strict（纯 v2 库），失败则不推送。

### 4.3 privacy_filter 扫描

- 对快照内**每个文件**调用 `privacy_filter.scan_bytes`（复用 Phase 2 规则与编码复扫），不区分案例/非案例；索引、规则、手册、草稿、历史全部覆盖。
- 额外文件级 BLOCK：`.env*`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`id_rsa`、`id_ed25519`、`credentials.json` 等凭据文件名；即使内容未命中正则也拒绝。
- WARN 规则（私网 IP、其他机器绝对路径）不阻止同步，但记录相对路径与规则名。
- BLOCK 命中：
  - 记录相对路径与规则名（不记录值、不记录掩码预览到状态/日志）；
  - **本次同步整体中止**：状态 `blocked`、退出 5、远端不变；
  - 本地文件不改写、不删除；由 AI/用户删除或抽象后重试；
  - 不自动把被拦文件排除后推送其余文件——避免索引引用未推送的案例，产生不一致远端。此选择待确认（见第 11 节）。
- 日志/状态只保存相对路径与规则名；不得保存完整值、掩码预览或文件内容。

### 4.4 凭据边界

- 配置 URL 必须无账号、密码、令牌、端口、查询参数、片段；沿用现有 `validate_repo_url` 的 HTTPS/SSH 校验。
- 凭据只来自系统 Git 凭据管理器或 SSH Agent；禁止把令牌写入：
  - 案例库任意文件；
  - `cloud.json`/`state.json`/`sync.log`；
  - remote URL、`.git/config`、命令行参数、错误输出。
- Git 子进程必须关闭交互提示（`GIT_TERMINAL_PROMPT=0`、`GCM_INTERACTIVE=Never`），凭据缺失时快速失败。
- 错误摘要使用现有 `compact_error` 的脱敏规则；状态只保存脱敏后的字符串。
- 同步内容扫描到凭据文件或密钥内容 → 按 4.3 BLOCK 处理，不上传。

---

## 5. CLI、配置与状态

### 5.1 `sync_memory.py` 命令

```text
python scripts/sync_memory.py trigger --casebook <库路径> [--config <path>] [--wait]
python scripts/sync_memory.py sync    --casebook <库路径> [--config <path>] \
  [--timeout 20] [--max-attempts 3] [--backoff 1] [--format json]
python scripts/sync_memory.py retry   --casebook <库路径> [--config <path>] [.. 同 sync]
python scripts/sync_memory.py status  [--casebook <库路径>] [--config <path>] [--format json]
```

- `sync`/`retry` 为前台 worker，用于手动同步、CI 与离线测试；
- `trigger` 默认分离启动同一 worker；`--wait` 仅用于测试/显式前台调用；
- `--config` 默认 `~/.ai-dev-gate/cloud.json`；测试可用 `AI_DEV_GATE_SYNC_CONFIG` 覆盖；
- setup/choose/disable 仍由现有 `cloud_casebook.py` 负责，本阶段不新增 UI；
- `--format json` 输出：`status`、`pending`、`exit`、`attempts`、`retry_count`、`max_attempts`、`last_pushed_commit`、`remote_head`、`blocked_files`、`conflict`、`last_error`（脱敏）。

### 5.2 配置（沿用现有位置）

`~/.ai-dev-gate/cloud.json` 扩展字段：

```json
{
  "version": 1,
  "enabled": true,
  "provider": "github",
  "repo": "https://github.com/<owner>/<repo>.git",
  "branch": "ai-dev-gate-casebook",
  "subdir": "",
  "visibility": "private",
  "auto_sync": true,
  "max_attempts": 3,
  "timeout_seconds": 20
}
```

- 配置文件在案例库外；不保存任何凭据；`repo` 必须是凭据自由的 URL。
- 未配置/禁用：`sync` 退出 0，状态 `not_configured`/`disabled`，不报错、不提示选择。

### 5.3 状态（沿用现有位置）

`~/.ai-dev-gate/state.json`（由 `cloud.json` 派生）扩展示例：

```json
{
  "status": "conflict",
  "pending": true,
  "last_pushed_commit": "<sha>",
  "last_remote_head": "<sha>",
  "manifest_hash": "<sha256>",
  "file_count": 36,
  "total_bytes": 414468,
  "retry_count": 3,
  "max_attempts": 3,
  "last_attempt_at": "2026-11-25T20:00:00+08:00",
  "last_success_at": "2026-11-25T19:00:00+08:00",
  "last_error": "<脱敏摘要>",
  "conflict": {
    "at": "2026-11-25T20:00:00+08:00",
    "remote_head": "<sha>",
    "last_pushed_commit": "<sha>",
    "snapshot": "~/.ai-dev-gate/conflicts/<timestamp>"
  },
  "blocked_files": [
    {"path": "Rules_Structure.md", "rule": "secret-assignment"}
  ]
}
```

- 状态不含凭据、完整文件内容或掩码预览；只含路径、规则名与脱敏错误。
- 原子写入；写入失败不影响本地案例库。
- `pending` 由“本地摘要 != manifest_hash”或“上次运行失败/冲突/阻断”共同决定；`status` 命令返回有效状态。

### 5.4 冲突副本

- 位置：`~/.ai-dev-gate/conflicts/<timestamp>/`（案例库外，避免被同步/扫描）。
- 内容：冲突时刻的本地快照（至少包含本地变更文件与 `manifest.json`）。
- `manifest.json`：时间、本地摘要、远端头、上次成功推送提交、冲突原因、协议版本。
- 副本不自动清理；用户确认后可手动删除；不进入远端。

---

## 6. 离线测试设计（T1~T12）

### 6.1 测试环境规则

- 全部使用 `tempfile` 临时目录 + 临时裸仓库；不访问网络、不使用真实 GitHub/Gitee、不推送真实库或测试库。
- 错误 URL：指向不存在的本地路径，制造快速失败。
- 超时注入：临时裸仓库的 `pre-receive` 钩子 sleep，或对 `ls-remote` 使用慢速 upload-pack 包装；通过 `--timeout 1`/`AI_DEV_GATE_GIT_TIMEOUT=1` 注入。
- 状态原子写中断：测试专用环境变量让 worker 在“临时文件写完、`os.replace` 之前”退出（如 exit 17），断言主状态文件仍是旧的有效 JSON；该变量只用于测试，不进入生产路径。
- 测试可用环境变量把同步日志与冲突目录指向临时目录；生产默认仍为 `~/.ai-dev-gate/`。
- 隐私样本与凭据样本全部运行时拼接，禁止真实密钥；测试结束删除临时草稿与含合成密钥的快照。
- 分离 worker 测试需等待状态落盘并清理残留子进程；不允许测试永久挂起。

### 6.2 测试矩阵

| # | 场景 | 构造 | 通过断言（只断言脚本行为） |
|---|---|---|---|
| T1 | 首次推送成功 | 临时裸仓库 + 干净临时案例库 | `sync` 退出 0；`status=synced`；`pending=false`；`retry_count=0`；`last_pushed_commit` 非空（远端提交仅作诊断） |
| T2 | 远端不可达 | 配置指向不存在的本地路径；`--max-attempts 2 --timeout 1` | `sync` 退出 3；`status=failed`；`retry_count=2`；`pending=true`；本地案例/索引未变；总耗时有限 |
| T3 | 远端超时 | 裸仓库 `pre-receive` sleep；`--timeout 1 --max-attempts 1` | `sync` 退出 3；`status=failed/pending`；在超时上限附近返回；远端头不变；本地完整 |
| T4 | 远端未知变更 | 第二个克隆向裸仓库推送新提交；本地也有变更 | `sync` 退出 4；`status=conflict`；远端头保持未知变更新头；冲突快照存在且含本地变更；本地未拉入远端内容 |
| T5 | 外部仓库内容 | 裸仓库预置无标记文件 | `sync` 退出 4；`status=conflict`；远端内容未被覆盖 |
| T6 | 隐私 BLOCK | 在案例与非案例文件（索引/规则/手册）写入合成密钥；含 Base64 片段 | `sync` 退出 5；`status=blocked`；远端头不变；`blocked_files` 含相对路径+规则名；stdout/state/log 不含完整值或编码串；本地文件保留 |
| T7 | 凭据 URL | `setup` 传入含合成令牌的 URL（不入库） | 退出非 0；配置未写入；stdout/stderr/state/log 不含令牌；无网络调用 |
| T8 | 重试上限 | 持续失败远端；`--max-attempts 3 --timeout 1 --backoff 0` | 退出 3；`attempts=3`；`retry_count=3`；无第 4 次尝试；`pending=true` |
| T9 | 非阻塞触发 | 远端挂起；通过 `manage create` 触发；`--timeout 1 --max-attempts 1` | `create` 退出 0 且 3 秒内返回；案例/索引存在；稍后状态为 `failed/pending`，不是 `synced` |
| T10 | 本地≠同步 | T9 同时检查输出/状态 | `create` 输出无同步成功字样；`status` 非 `synced`；本地事务未回滚 |
| T11 | 单向不拉取 | 上次同步后远端新增文件；本地执行同步 | 退出 4；`status=conflict`；本地案例库没有远端新增文件；远端头不被覆盖 |
| T12 | 禁用/未配置 | 配置 `enabled=false` 或不存在 | `sync` 退出 0；`status=disabled/not_configured`；不创建远端分支；本地写入退出 0 |
| T13 | 并发触发 | worker A 持锁做慢速远端操作；其间触发 worker B；A 结束后把配置切到可用远端再同步 | B 立即返回（有限时间）；`pending=true`；B 结果 `locked`；无并行推送；A 结束后锁释放；下一次同步 `synced` |
| T14 | 状态原子写中断 | 在 `syncing` 状态写入的临时文件完成后、`replace` 前让 worker 进程退出 | worker 退出非 0；主状态文件仍是旧的有效 JSON；不存在半份 JSON |
| T15 | 删除镜像 | 同步一次后新增文件再同步，删除该文件后再同步，克隆远端核对 | 远端不再包含已删除文件；本地删除反映到远端快照 |

补充断言：

- T6 另设扫描单元测试：直接对含合成密钥的 `00_index.md` 快照调用扫描函数，证明索引文件被覆盖（不依赖完整同步）。
- T7 的令牌只以运行时拼接形式存在；测试断言其完整形式不出现在任何捕获输出与状态文件。
- T4/T11 的“远端头不变”是“拒绝覆盖”的脚本行为断言，不是实时一致性承诺。

---

## 7. 验收映射（四条要求）

| 要求 | 契约落点 | 测试 |
|---|---|---|
| ① 离线可测：错误 URL/超时注入，不依赖真实远端 | 6.1 环境规则；T2/T3/T4/T8 | T2、T3、T4、T8 全部使用临时裸仓库/错误本地路径 |
| ② 只单向推送+版本检测；未知远端变更拒绝覆盖、标记冲突、保留副本；不自动合并/不双向 | 3.1、3.3、3.4；5.4 | T1、T4、T5、T11 |
| ③ 凭据不入案例库/日志；同步内容（含索引等非案例文件）过 privacy_filter；BLOCK 中止 | 4.1~4.4 | T6、T7（另加索引扫描单元测试） |
| ④ 成功标准只断言脚本行为（退出码、状态标记、重试上限），不承诺实时一致 | 2、3.5、3.6、6.2 | 全部测试；远端内容只作诊断 |

---

## 8. 成功标准与不承诺项

**通过标准只看脚本行为：**

1. 退出码符合 3.6；
2. 状态文件的 `status`/`pending`/`retry_count`/`blocked_files`/`conflict` 符合场景；
3. 主命令（`manage`）在同步失败/挂起时仍以本地事务结果退出；
4. 重试次数不超过 `max_attempts`；
5. 冲突时远端头不变、本地副本存在；BLOCK 时远端不变、本地文件保留。

**明确不承诺：**

- 不承诺远端在任意时刻与本地实时一致；状态可能滞后于本地写入；
- **远端是镜像不是备份**：不承诺保留本地已删除的文件；Git 历史可能保留旧提交，但不作为产品承诺；
- 不承诺自动解决冲突、自动合并或自动拉取；
- 不承诺所有远端/网络错误都能分类到具体原因；只保证稳定的状态/退出码边界；
- 不承诺凭据缺失时自动获取凭据；
- 不把“推送命令返回 0”单独当作知识已持久化的唯一证据，状态与本地数据同样要核对。

---

## 9. 实施范围与文件计划（确认后执行）

| 文件 | 变更 |
|---|---|
| `scripts/sync_memory.py` | 新增：trigger/sync/retry/status、分离 worker、状态机、重试上限、冲突副本、离线自测 |
| `scripts/cloud_casebook.py` | 复用 Git/配置/状态/冲突检测；隐私扫描改为 `privacy_filter`；增加 `blocked` 状态与同步结果 JSON；保留 restore 手动工具 |
| `scripts/manage_casebook.py` | 本地写成功后按配置触发分离 worker；退出码/事务不变；支持测试配置环境变量 |
| `scripts/privacy_filter.py` | 提供文件/快照扫描入口；规则本身不改 |
| `scripts/check_all.py` | core 增加 `sync_memory.py --selftest`（全部临时裸仓库） |
| `SKILL.md` / `references/startup-prompt.md` | 增加同步状态读取与“不把本地成功当同步成功”的指令；不接 hook |
| `docs/test/phase3-test-report.md` | 后续实现完成后新增四分类报告 |

不改动：案例格式、索引语义、`search_memory.py`、`check_casebook.py` 校验语义、真实库、安装副本；Phase 3 不接 hook、不迁移真实库、不做双向同步。

---

## 10. Phase 3 不做什么

- 不做双向同步、pull、merge、rebase、自动冲突合并。
- 不做 force push、强制覆盖远端。
- 不把远端内容写回本地案例库（restore 仍是独立手动工具）。
- 不接 hook；不改 `settings.json`。
- 不在测试中使用真实远端、真实库或真实凭据。
- 不把令牌写入案例库、日志、状态、remote URL、命令行或 `.git/config`。
- 不承诺实时一致；不以“远端看起来一样”作为成功标准。
- 不迁移真实库、不分类旧草稿、不自动更新 Playbook。
- 不同步安装副本（留到 Phase 4 前授权）。

---

## 11. 契约确认清单（请产品负责人确认）

1. 单向推送，远端未知变更只记冲突、不拉取、不合并、不强推。
2. 冲突副本放在案例库外的 `~/.ai-dev-gate/conflicts/`，远端保持原样。
3. 本地写成功后分离触发同步；主命令不等待，退出码只由本地事务决定。
4. BLOCK 命中时**本次同步整体中止**（不是只排除该文件继续推送）；理由见 4.3。**已裁决：维持整体中止，不改分文件规则。**
5. 同步内容包含索引、规则、手册、草稿与历史；排除缓存、锁、备份、冲突副本、凭据文件。
6. 隐私扫描复用 `privacy_filter` 的 BLOCK/WARN；状态/日志只保留路径与规则名。
7. 配置与状态沿用 `~/.ai-dev-gate/cloud.json`/`state.json`，新增 `auto_sync`、`max_attempts`、`timeout_seconds`。
8. 重试上限按“单次同步运行”计；人工 `retry` 开启新一轮，仍受上限。
9. 退出码 0/2/3/4/5 与状态标记按 3.5/3.6。
10. 测试全部离线：临时裸仓库、错误本地路径、pre-receive 超时注入；不访问真实远端。
11. 成功标准只断言退出码/状态/重试/冲突与阻断清单；不承诺实时一致。
12. `restore` 保留为独立手动工具，不属于同步验收范围；安装副本同步留到 Phase 4 前授权。

12 条确认清单已全部确认；补充 T13 与镜像语义后，本文件冻结为 Phase 3 实现基线。

**契约状态：v1.0 已确认基线；按第 9 节实施。**
