# CASEBOOK v2 · 维护规则与结构条款（ai-experience-library v2.0.0）

> 本文件规定 v2 案例、索引、状态与写入闸门。
> 数据契约以 Skill 包内 `SKILL.md`、`references/protocol-v3.4.md` 与实际脚本为准。
>
> 不使用三次命中、不维护健康行 X/Y/Z、不把草稿排除在检索之外。
> 新案例写入即 provisional 并进入索引；真实库与旧 C-/D- 保持只读，自动写入只限测试根下的独立 v2 库。

---

## 一、存储结构

```text
<casebook>/
├── 00_index.md              ← 索引 v2：扁平表 + 对账行 + 转正链
├── Rules_Structure.md       ← 本文件
├── cases/
│   ├── C-xxx_短名.md        ← 正式案例命名空间（新案例一律 C-）
│   └── _drafts/             ← 旧草稿兼容区（v2 不新建、不改写）
├── playbooks/               ← 操作知识层（可缺省）
│   ├── 00_playbooks_index.md
│   └── <项目名>/
│       ├── manual.md
│       └── assets/
├── archive/
│   ├── ledger-history.md    ← 旧对账历史/健康行归档
│   └── index-backup-*.md    ← rebuild-index 前的索引备份
└── config/
    └── settings.json        ← 可选阈值配置
```

---

## 二、案例文件 v2

元数据使用标题后的 `>` 块；新案例固定写入：

```markdown
# C-032 形状名

> schema：2
> id：C-032
> name：形状名
> scope：global
> project：null
> status：provisional
> confidence：low
> source：execution_failure
> created_at：YYYY-MM-DDTHH:MM:SS+08:00
> updated_at：YYYY-MM-DDTHH:MM:SS+08:00
> hit_count：0
> tags：null
> related：null
> playbook：null

**信号**：……
**事故**：……
**根因**：……
**红线**：……
**检查**：可选
**迁移判据**：可选
**操作知识**：可选

---

*变体*：
```

- 必需：id / name / scope / project / status / confidence / source / created_at / updated_at。
- 可选：hit_count / tags / related / playbook / family。
- status：provisional / verified / superseded / archived。
- source：user_correction / self_detected / execution_failure / successful_method / task_retrospective / knowledge_update。
- 正文必需：信号、事故、根因、红线、`*变体*`；检查/迁移判据/操作知识可省略。
- 红线：新写入按“去首尾空白后的完整字符串长度（含空格标点）”≤30；旧文件超长只告警、不截断。
- `**事故**（日期）：` 旧式标签可解析；新写入推荐 `**事故**：`。
- 更新只追加变体并更新 hit_count/updated_at；不得重写事故/根因/红线。

---

## 三、索引 v2

```markdown
| 编号 | 形状名 | 信号（什么现象=踩了这个坑） | 红线（新案≤30字） | scope | status | 详情 |
|---|---|---|---|---|---|---|
| C-001 | 形状名 | 信号 | 红线 | global | provisional | [C-001](cases/C-001_形状名.md) |
```

- 单一扁平表；不再按家族分区。
- provisional 同表可检索；superseded/archived 保留但默认不检索。
- 尾部只保留：

```markdown
**对账行**：索引条目数 = N = 详情文件数（不含 _drafts/）= N。最后核对：日期（说明）
**转正链**：D-xxx→C-xxx；……
```

- 不再写健康行；旧健康行/对账历史移入 `archive/ledger-history.md`。
- 旧 `D-005 ~ D-020` 不进入 v2 索引；`D-001 ~ D-004` 的转正链保留。
- 索引可从案例重建；`rebuild-index --check` 必须与案例一致。

---

## 四、编号与状态

- `C-`：主案例命名空间；新案例从现有最大 C 编号 +1，永不复用。
- `D-`：历史草稿命名空间；v2 不新建；旧草稿只读。
- 状态迁移：

```text
provisional -> verified / superseded / archived
verified    -> superseded / archived
superseded  -> archived
archived    -> 终态
```

- `verified` 要求 confidence 为 medium/high。
- 状态迁移需要非空理由；不改变编号/正文。
- legacy C-/D- 拒绝 update/status；真实库保持只读。测试库写入不得绕过 `sediment.py` 的路径守卫和显式授权。

---

## 五、命令

```bash
python scripts/manage_casebook.py create --casebook <path> --source <正文.md> \
  --origin execution_failure --scope global --confidence low --dedup-checked

python scripts/manage_casebook.py update C-032 --casebook <path> --note "日期 + 新证据"
python scripts/manage_casebook.py status C-032 --casebook <path> --to verified \
  --reason "复现两次" --confidence medium
python scripts/manage_casebook.py list --casebook <path>
python scripts/manage_casebook.py rebuild-index --casebook <path> --write --migrate-history
python scripts/manage_casebook.py rebuild-index --casebook <path> --check

python scripts/search_memory.py --casebook <path> --query "关键词" \
  [--project <name>] [--limit 5]
python scripts/check_casebook.py --casebook <path> --mode auto --index-rebuild-check
```

- `create` 分配 C- 编号、状态 provisional、hit_count=0，立即写入索引。
- `update` 只接受 v2 C-；追加变体、hit_count+1、updated_at 更新。
- `search_memory` 小索引返回精简 entries；大索引返回候选 candidates（≤5）；默认排除 inactive。
- `check_casebook --mode auto` 同时兼容 v2 与 legacy 案例；`--mode strict` 仅 v2；`--mode legacy` 旧索引。

---

## 六、写入闸门

1. 所有写操作在同一锁内完成；写前重读；事务失败回滚。
2. 索引由案例重建；不得手写索引行绕过 create/status/rebuild。
3. 新案例查重：脚本做规范化名称精确查重；语义查重由 AI 负责，`--dedup-checked` 是自证。
4. 新案例红线 ≤30；旧案例超长只告警。
5. `related` 引用不存在时输出 `WARN: <id> related -> <target> not found`，退出码不变。
6. 不写机器绝对路径；不写密钥/客户数据；不把旧正文重写。
7. 每次写后运行 `check_casebook`；失败回滚。

---

## 七、操作知识层（playbooks）

- 一本手册 = `playbooks/<项目名>/manual.md` + `assets/`。
- 手册索引五列：项目名 / 适用范围 / 内容概要 / 关联案例 / 手册。
- 结论逐条标【实测】/【推算】/【未决】；资产是拷贝，不引用临时目录。
- 跨项目判断法进 cases；项目细节进 playbooks。
- `check_casebook` 校验手册索引、孤儿目录和案例指针。

---

## 八、v2.0 边界

- 不改真实库 `~/.ai-casebook`；测试使用 `~/.ai-casebook-test`。
- 不做 hook、云同步改造、平台适配器、旧草稿分类。
- 不强制三节汇报；`stop_gate.py`/`check_report_sediment.py` 保留但不进默认检查。
