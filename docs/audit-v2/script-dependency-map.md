# Phase 0 · 脚本职责与依赖地图（Script Dependency Map）

> 审计对象：`scripts/` 下全部脚本。
> 审计口径：逐个读取源码（共 4,902 行），只读运行内嵌自测/校验；未修改任何脚本。
> 重要事实：**实际是 12 个脚本，不是 13 个**。见文末“脚本数量差异”。

---

## 一、总表

| 脚本 | 核心职责 | 输入 | 输出 | 调用方 | 依赖 | 文件副作用 | 迁移建议 |
|---|---|---|---|---|---|---|---|
| `check_all.py`（59 行） | 一键串行运行 11 项自检/闸门 | 无参数；硬编码 `CHECKS` | stdout；退出 0/1 | 人、CONTRIBUTING、发布流程 | `subprocess`；调用 9 个其他脚本（`check_skill`/`check_casebook` 各两次） | 无持久副作用；自测使用临时目录；设置 `PYTHONDONTWRITEBYTECODE` | **修改**：补真实案例库检查、安装副本漂移检查、`trigger_hint` 自测；保留总闸门定位 |
| `check_casebook.py`（376 行） | 案例库账目完整性校验：对账行、编号唯一、健康行、转正链、断链、孤儿、变体小节、正文编号、草稿计数、草稿数、协议引用、手册索引/指针 | `--casebook`、`--protocol`（可重复）、`--selftest` | stdout；退出 0/1 | 人、`manage_casebook`（写后校验）、`cloud_casebook`（备份/恢复前）、`migrate_casebook_ascii`（迁移后）、`check_all` | `os/re/glob`；selftest 导入 `manage_casebook`；读取 `assets/external_case_ids.txt`、协议文件 | 只读；selftest 写临时目录 | **修改（核心保留）**：扩展为 2.0 数据模型校验；拆出索引校验/案例校验；加 LEGACY 兼容模式；补“索引可重建”检查 |
| `manage_casebook.py`（1076 行） | 案例生命周期：`create`/`hit`/`promote`/`discard`/`status`；D-/C- 编号分配；索引行、对账行、健康行、转正链、草稿数更新；事务提交/回滚；写后自动云备份 | `--source`、`--family`、`--dedup-checked`、`D-xxx`、`--note`、`--reason`、`--casebook`、`--cloud-config`、`--no-cloud`、`--quiet`、`--selftest` | 草稿/正式案例文件、索引、草稿 README、stdout；退出 0/1/2 | 人/AI、`cloud_casebook`（selftest 调 `create`/`hit`）、`migrate`（selftest 导入 `source_text`）、`check_casebook`（selftest） | `check_skill.find_abs_paths`（导入）、`check_casebook.py`（子进程）、`init_casebook.py`（selftest）、`cloud_casebook.py`（子进程）、标准库 | **写**：案例文件、索引、草稿 README、提升时改写其他案例/草稿/手册中的 D→C 引用；删除草稿；临时 `.tmp`；触发云端 git 推送 | **修改（核心保留）**：去掉“3 次命中才转正”；支持 C- 案例追加证据/变体；增加 scope/status/confidence/source；增加并发锁；保留事务、编号、回滚、索引更新 |
| `cloud_casebook.py`（1481 行） | Git 快照备份/恢复/状态/选择/停用；隐私扫描；配置与状态；互斥锁；冲突检测；远端提交核对 | `setup`/`choose`/`status`/`backup`/`restore`/`disable`；`--casebook`、`--config`、`--repo`、`--provider`、`--branch`、`--subdir`、`--confirm-private`、`--allow-public`、`--yes`、`--dry-run`、`--selftest` | `cloud.json`、`state.json`、`cloud.lock`；临时 clone/worktree；远端 git 提交；stdout；退出 0/1/3（status 无选择） | 人、`manage_casebook`（写后自动 `backup`）、`check_all`（selftest） | `check_skill.scan_text_leaks`/`text_views`（导入）、`check_casebook.py`（子进程）、`manage_casebook.py`（selftest）、`git`、`ctypes/msvcrt/fcntl` | **写**：配置/状态/锁；临时目录；远端分支；恢复时移动现有案例库；失败写 `last_error` | **修改 + 拆分**：拆为 Sync Manager / Git 适配器 / 隐私扫描；补后台非阻塞、增量、重试调度、冲突副本；保留本地优先、冲突停止、显式恢复、配置外置 |
| `init_casebook.py`（108 行） | 从 `assets/casebook_seed/` 复制空库骨架；`--force` 删除重建；保护危险目录 | `--target`、`--force` | 目标案例库目录；stdout；退出 0/1 | 人、`manage`/`check_casebook`/`migrate` 的 selftest | `assets/casebook_seed/`、`shutil` | **写**：创建目标目录；`--force` 删除现有目录 | **修改**：2.0 种子（config/runtime/索引 v2）；`--force` 前强制备份；保留默认目标与种子复制 |
| `migrate_casebook_ascii.py`（251 行） | 一次性把 `00_索引.md`、`维护规则_结构条款.md`、`00_手册索引.md`、`手册.md` 改为 ASCII 名，并重写文本引用 | `--casebook`、`--dry-run`、`--selftest` | 重命名/重写后的案例库；stdout；退出 0/1 | 人、`check_all`（selftest） | `check_skill.TEXT_EXT`（导入）、`check_casebook.py`（子进程）、`manage`（selftest） | **写**：重命名/重写案例库文件；无自动备份 | **保留（一次性历史工具）**：当前库已是 ASCII；2.0 迁移另建工具；不删除，标记为历史兼容 |
| `check_report_sediment.py`（135 行） | 报告含完成宣称时，检查全文是否有“新坑/旧线/资产”三节 | `<report.md>...`、`--selftest` | stdout；退出 0/1/2 | 人、`check_all`、`wire_install` 命令块 | `stop_gate.has_completion_claim`（导入） | 只读 | **废弃主线 / 保留可选**：2.0 取消强制三节汇报；保留为兼容工具，待产品负责人确认是否退出默认接线 |
| `check_forbidden_patterns.py`（128 行） | 扫描代码中的 S2 静默成功模式（`?? true`、`|| true`、`catch { return true }`、`except: pass` 等） | 路径列表、`--selftest` | 命中清单；退出 0/1/2 | 人、`check_all`、`wire_install` 命令块 | 标准库 | 只读 | **保留**：独立质量工具；不接入记忆主流程，可作为可选验证模块 |
| `check_skill.py`（670 行） | 包结构/元数据/触发短语/TODO/密钥/绝对路径/控制字符/发布卫生/同名 Skill/嵌套 SKILL/安装漂移；同时**充当共享扫描库** | `SKILL_DIR`、`--selftest`、`--release`、`--installed` | stdout；退出 0/1 | 人、`check_all`、`cloud_casebook`（导入扫描）、`manage_casebook`（导入绝对路径检查）、`migrate`（导入 `TEXT_EXT`） | 标准库；无本地脚本依赖 | 只读；selftest 写临时目录 | **修改 + 拆分**：把 `scan_text_leaks`/`text_views`/`find_abs_paths`/`TEXT_EXT` 抽成共享模块；包校验器保留；避免“校验器同时是库”的耦合 |
| `stop_gate.py`（255 行） | Stop hook：最后一条助手消息含完成宣称却缺三节，或本机无云端选择记录时退出 2 阻断；`stop_hook_active` 防循环；坏输入 fail-open | stdin JSON（`last_assistant_message`、`stop_hook_active`）；`--selftest`、`--selftest-pipe` | stderr 提醒；退出 0/2 | Qoder Stop hook（本机未接线）、`check_all`（管道自测） | 标准库；读取 `~/.ai-dev-gate/cloud.json`（可用 `AI_DEV_GATE_CONFIG` 隔离） | 只读配置；不写文件 | **修改 / 待确认**：2.0 不要强制三节；可改为可选“记忆反思提醒”或仅保留云端选择提醒；在决定前保留 |
| `trigger_hint.py`（156 行） | UserPromptSubmit hook：每轮注入触发卡；按 cwd 累计失败/重试信号，升级为强制加载提示；24h TTL；坏输入 fail-open | stdin JSON（`prompt`、`cwd`）；`--selftest` | stdout `hookSpecificOutput.additionalContext`；退出 0 | Qoder UserPromptSubmit hook（本机未接线） | 标准库 | **写**：`~/.ai-dev-gate/sessions/<cwd-hash>.json`（仅 cwd 哈希、次数、时间） | **保留 / 修改**：作为平台适配层的提示组件；补入 `check_all` 自测；不要把它当作自动加载保证 |
| `wire_install.py`（207 行） | 安装接线：幂等写项目 `AGENTS.md` 命令块；可选写 `settings.json` 的 Stop/UserPromptSubmit hook，写前备份并核对 SHA-256 | `--project-root`、`--with-hooks`、`--with-prompt-hook`、`--scope`、`--dry-run` | `AGENTS.md`、`settings.json`、备份文件；stdout；退出 0/1 | 人/安装方、`check_all`（dry-run） | `stop_gate.py`/`trigger_hint.py` 路径、`json`、`hashlib`、`shutil` | **写**：项目 `AGENTS.md`；用户级/项目级 `settings.json`；`.bak-时间戳` 备份 | **修改**：改造为平台适配器安装器（Qoder/Claude Code/Generic）；保留幂等命令块、备份、SHA-256 校验；hook 能力分级声明 |

---

## 二、调用关系图

```text
[人 / AI / 安装方]
   │
   ├─ init_casebook.py ───────────────> assets/casebook_seed/
   │
   ├─ manage_casebook.py
   │     ├─ import check_skill.find_abs_paths
   │     ├─ subprocess check_casebook.py --casebook <base>      # 写后账目校验
   │     ├─ subprocess cloud_casebook.py backup ...             # 写后自动备份
   │     ├─ subprocess init_casebook.py --target ...            # selftest
   │     └─ subprocess manage_casebook.py ...                   # selftest
   │
   ├─ cloud_casebook.py
   │     ├─ import check_skill.scan_text_leaks / text_views
   │     ├─ subprocess check_casebook.py --casebook <snapshot>  # 上传/恢复前
   │     ├─ subprocess manage_casebook.py create/hit            # selftest
   │     └─ git clone / init / add / commit / push / ls-remote
   │
   ├─ migrate_casebook_ascii.py
   │     ├─ import check_skill.TEXT_EXT
   │     ├─ subprocess check_casebook.py --casebook <base>      # 迁移后
   │     └─ import manage_casebook (selftest)
   │
   ├─ check_report_sediment.py
   │     └─ import stop_gate.has_completion_claim
   │
   ├─ check_all.py
   │     └─ subprocess 其余 9 个脚本的 selftest / 种子校验 / 接线 dry-run
   │
   ├─ wire_install.py
   │     ├─ 写 <project>/AGENTS.md
   │     └─ 可选写 ~/.qoder/settings.json 或 <project>/.qoder/settings.json
   │           └─ hook command -> stop_gate.py / trigger_hint.py
   │
   └─ 平台 hook（本机未接线）
         ├─ Stop -> stop_gate.py
         └─ UserPromptSubmit -> trigger_hint.py
```

---

## 三、依赖矩阵

行 = 调用方；列 = 被依赖方。`I` = 导入模块；`S` = 子进程调用；`P` = 仅路径/命令引用。

| 调用方 \ 被依赖 | check_all | check_casebook | check_forbidden | check_report | check_skill | cloud | init | manage | migrate | stop_gate | trigger_hint | wire_install |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| check_all | — | S | S | S | S | S | — | S | S | S | — | S |
| manage_casebook | — | S | — | — | I | S | S | S(selftest) | — | — | — | — |
| cloud_casebook | — | S | — | — | I | — | — | S(selftest) | — | — | — | — |
| migrate_casebook_ascii | — | S | — | — | I | — | S(selftest) | I(selftest) | — | — | — | — |
| check_report_sediment | — | — | — | — | — | — | — | — | — | I | — | — |
| check_casebook | — | — | — | — | — | — | — | I(selftest) | — | — | — | — |
| wire_install | — | — | — | — | — | — | — | — | — | P | P | — |
| 平台 hook | — | — | — | — | — | — | — | — | — | P | P | — |

关键耦合：

1. **`check_skill.py` 是事实上的公共库**
   - `manage_casebook.py` 用它检查机器绝对路径；
   - `cloud_casebook.py` 用它做编码解码与隐私扫描；
   - `migrate_casebook_ascii.py` 用它决定文本扩展名。
   - 风险：修改包校验规则会意外改变写入闸门、云上传闸门和迁移范围；2.0 应拆出独立 `privacy_scan.py` / `text_scan.py`，避免校验器与运行时库耦合。

2. **`check_casebook.py` 在导入时就执行检查**
   - 文件顶层直接解析 `sys.argv` 并运行校验，没有 `main()` 或 `if __name__ == "__main__"` 保护。
   - 当前只有 selftest 内部 `import manage_casebook`，没有反向导入；但 2.0 若把它当库复用，会在导入时跑完整检查并可能 `sys.exit`。
   - 迁移建议：改成 `main(argv)` 入口，校验逻辑函数化。

3. **`manage_casebook.py` 的写路径同时触发三个外部动作**
   - 写本地文件 → 跑 `check_casebook` → 跑 `cloud_casebook backup`。
   - 本地写成功但云端失败时返回 2，并打印 `LOCAL WRITE PASS; CLOUD BACKUP PENDING`；这是正确的本地优先设计，但同步动作是同步等待（最长 300 秒），不是 2.0 要求的后台非阻塞。

4. **`check_all.py` 不是“全库检查”**
   - 它只跑自测和空库种子，不跑 `~/.ai-casebook` 的真实账目；
   - 不跑 `trigger_hint.py --selftest`；
   - 不跑安装副本漂移；
   - 因此 `check_all` 全绿只证明“源包脚本自测与空库模板可用”，不证明真实知识库或运行版可用。

5. **`wire_install.py` 只负责“接线”，不负责“自动加载”**
   - 它写 `AGENTS.md` 和可选 hooks；hook 不能代替模型调用 Skill。
   - 本机当前 `settings.json` 的 `hooks` 为空，工作区无 `AGENTS.md`；因此当前会话的实际触发仍只靠模型读取 `description` 后的自主判断。

---

## 四、逐脚本审计要点

### 1. `check_all.py`

- 输入：无 CLI 参数；`CHECKS` 固定 11 项。
- 输出：子进程 stdout；最终 `✓ ALL CHECKS GREEN` 或失败清单；退出 0/1。
- 副作用：设置 `sys.dont_write_bytecode` 与 `PYTHONDONTWRITEBYTECODE`；子脚本自测使用临时目录；cloud selftest 使用临时裸仓库；`wire_install --dry-run` 不落盘。
- 覆盖缺口：真实案例库、安装副本、`trigger_hint`、hook 实际登记状态、云端真实远端（设计上不访问）。
- 迁移建议：保留为总入口；2.0 可拆为 `check_core`（离线）与 `check_integration`（真实库/安装/同步），避免日常任务被全量检查绑架。

### 2. `check_casebook.py`

- 校验项：对账行、编号唯一、健康行单调性、转正链、断链、孤儿、变体小节、正文编号、草稿编号/计数/记录、草稿 README 数、协议引用、D- 引用、手册索引/孤儿/指针。
- 输入：`--casebook` 默认 `~/.ai-casebook`；`--protocol` 可覆盖；`--selftest`。
- 输出：stdout；退出 0/1。
- 副作用：只读；selftest 写临时库。
- 数据依赖：索引五列表、健康行格式、转正链格式、草稿 README 的“当前草稿数”、协议 `[案 C-xxx]`、`assets/external_case_ids.txt`、`playbooks/` 链接格式。
- 迁移风险：2.0 若改索引列、把 ledger 历史移出索引、或把草稿变成可检索，现有正则与计数口径都会失效；必须保留兼容层或先改校验器。
- 迁移建议：核心保留；拆成 `validate_index` / `validate_cases` / `validate_playbooks` / `validate_protocol_refs`；增加 legacy 模式；增加“索引可重建”校验。

### 3. `manage_casebook.py`

- 事务：`Transaction` 先记录原字节，再写 `.tmp`，`os.replace` 原子替换；失败恢复原字节；`commit_and_check` 失败回滚。
- 编号：`next_id` 取文件最大号与索引中出现的最大号 + 1；D-/C- 均如此。
- 校验：`validate_case` 要求标题、非空信号/事故/根因/红线/检查、红线 ≤30 字、`*变体*`、受管元数据完整、无机器绝对路径。
- 生命周期：`create`（1 次）→ `hit`（2 次仍草稿）→ 第 3 次自动转正；`promote` 人工；`discard` Y-1。
- 索引更新：`insert_index_row` 按家族 section 插入；`set_ledger` 追加历史；`set_health`；`append_chain`；`update_draft_count`。
- 云备份：`backup_after_write` 子进程 300 秒超时；失败返回 2。
- 迁移风险：3 次门槛是 2.0 明确禁止的；没有 C- 案例 hit/update；没有 scope/status/confidence/source；没有锁；旧案例字段格式不被 `validate_case` 接受。
- 迁移建议：保留事务/编号/索引/回滚；改生命周期与字段模型；增加 C- 案例更新、归档/替代、并发锁；考虑拆分 `case_store` 与 `index_store`，但不要为了数量而合并。

### 4. `cloud_casebook.py`

- 备份：冻结快照 → 账目校验 → 隐私扫描 → digest → 远端 head → clone/init → 兼容性检查 → 清空目标 → 复制 → marker → commit → push → 核对远端提交。
- 恢复：clone → marker 校验 → 账目校验 → 复制快照 → digest → 若本地相同则跳过 → `--dry-run` → 目标存在且无 `--yes` 拒绝 → 整体移走旧目录 → 替换 → 校验失败回滚。
- 冲突：远端变化且本地变化时 `ConflictError`，不强推；不生成冲突副本。
- 状态：`state.json`；失败 `mark_failure` 写 `status=error/conflict`、`pending=true`、`last_error`。
- 副作用：配置/状态/锁/临时目录/远端提交；恢复会移动本地目录。
- 迁移风险：同步是全量快照复制 + 全库隐私扫描；无后台、无重试调度、无冲突副本、无增量事件；本地写入后命令会等待云备份完成。
- 迁移建议：保留本地优先、配置外置、隐私扫描、冲突停止、显式恢复；拆分并补 2.0 的 Immediate 非阻塞、增量、重试、冲突副本。

### 5. `init_casebook.py`

- 行为：检查种子必需文件 → 保护 `~`、根目录、源包根 → 已存在且无 `--force` 拒绝 → `--force` 删除 → 复制种子 → 创建 `cases/`、`_drafts/` → 复检。
- 风险：`--force` 无自动备份；2.0“迁移先备份”要求下需要补。
- 迁移建议：保留；更新 2.0 种子与目录；增加备份/回滚提示。

### 6. `migrate_casebook_ascii.py`

- 行为：收集重命名计划与引用重写计划；新旧名并存则中止；`--dry-run` 只打印；执行后跑 `check_casebook`；不备份。
- 适用范围：仅历史中文名；不是 2.0 数据迁移工具。
- 迁移建议：保留为历史工具；2.0 迁移另建独立迁移器（备份、映射、校验、回滚）。

### 7. `check_report_sediment.py`

- 行为：共享 `stop_gate.has_completion_claim`；有宣称则要求三节；只验标签，不验内容。
- 2.0 冲突：2.0 明确取消强制三节汇报；该脚本不应继续作为默认完成闸门。
- 迁移建议：退出主线；保留可选兼容，待产品负责人确认。

### 8. `check_forbidden_patterns.py`

- 行为：只扫代码扩展名；排除自身；7 类模式；selftest 覆盖带参/无参 catch、`good.js` 不误报。
- 与记忆系统的关系：独立质量工具，不属于记忆引擎。
- 迁移建议：保留为可选验证模块；不接入 2.0 记忆主流程。

### 9. `check_skill.py`

- 行为：结构/元数据/触发短语/正文行数/必需文件/旧案例库/旧豁免脚本/发布卫生/同名 Skill/嵌套 SKILL/密钥/绝对路径/控制字符/安装漂移。
- 共享库：`scan_text_leaks`、`text_views`、`find_abs_paths`、`TEXT_EXT` 被其他脚本导入。
- 迁移风险：它是包校验器，又是运行时隐私/路径闸门；改一处影响多处。
- 迁移建议：拆出共享扫描模块；保留包校验器；新增 2.0 必需文件与适配器校验。

### 10. `stop_gate.py`

- 行为：读 stdin JSON；`stop_hook_active` 放行；`has_completion_claim` 判定；缺三节或无云端选择记录 → exit 2；坏输入 fail-open。
- 边界：只验关键词与选择记录，不验内容真伪；`last_assistant_message` 字段依赖平台。
- 2.0 冲突：强制三节；2.0 要轻量反思。
- 迁移建议：改为可选适配器；保留云端选择提醒（如果仍需要）；三节闸门应退出默认主线，待确认。

### 11. `trigger_hint.py`

- 行为：按 cwd 哈希累计失败/重试信号；24h TTL；首次基础卡，`attempts>=2` 强制卡；只注入上下文。
- 边界：关键词子串判定，不是语义判断；无法捕获工具执行失败/退出码；只覆盖用户 prompt。
- 迁移建议：保留为平台提示组件；若平台提供 PostToolUseFailure/命令事件，改用事实事件；补入 `check_all`。

### 12. `wire_install.py`

- 行为：幂等替换/追加 `AGENTS.md` 标记块；可选写 hooks；写前字节备份并校验 SHA-256；只追加不覆盖已有 hook；`--dry-run` 不落盘。
- 风险：hook 命令使用安装时解释器绝对路径；Python 迁移/升级会使 hook 失效；写 `settings.json` 属敏感操作，必须用户明确同意。
- 迁移建议：改造为平台适配器安装器；按 2.0 第 11 章声明每个平台能力等级；保留幂等与备份。

---

## 五、脚本数量差异（13 vs 12）

- 当前 `scripts/`：12 个 `.py`。
- `git ls-tree -r HEAD`：12 个。
- 安装副本：12 个。
- 历史：v1.1.0 有 `scripts/verify_exemption.py`，后已删除；当前 `check_skill.py` 断言该文件不得存在。
- 包外：`~/.ai-casebook/playbooks/ai-dev-gate/assets/verify_refinement.py` 是案例库资产，不是包内脚本。
- 结论：主控提示词中的“13 个”没有当前工作区证据；第 13 个可能是历史脚本、包外资产或统计口径差异。**标记为待产品负责人确认，不猜测、不补造。**

---

## 六、迁移建议汇总

| 建议 | 脚本 | 理由 |
|---|---|---|
| 保留 | `init_casebook.py`、`check_forbidden_patterns.py`、`migrate_casebook_ascii.py`（历史工具） | 职责清晰、可复用；最后一个只做历史兼容 |
| 修改 | `check_all.py`、`check_casebook.py`、`manage_casebook.py`、`cloud_casebook.py`、`check_skill.py`、`wire_install.py`、`trigger_hint.py` | 保留核心能力，补 2.0 数据模型/检索/同步/适配器 |
| 拆分 | `cloud_casebook.py`、`check_skill.py` | 同步管理器/Git 适配/隐私扫描分离；校验器/扫描库分离 |
| 合并 | 暂不建议合并 | 四个案例库相关脚本职责不同（写入、校验、同步、初始化），合并会放大耦合 |
| 废弃（主线） | `check_report_sediment.py`、`stop_gate.py` 的三节强制部分 | 2.0 取消强制三节汇报；是否保留为可选工具待产品负责人确认 |
| 待确认 | 第 13 个脚本的统计口径 | 当前证据不支持“13 个” |
