# Phase 4 安装副本同步报告

> 日期：2026-11-25
> 授权：产品负责人本轮授权立即执行；作为 Phase 4 硬验收项。
> 范围：只同步 Skill 包；不涉及案例库、同步配置、hook 设置或真实远端。
> 路径：安装副本为 `~/.qoder/skills/ai-dev-gate`（git 工作副本，保留 `.git`）。

---

## 一、同步前只读漂移（初始快照）

命令：

```text
python scripts/check_skill.py --installed ~/.qoder/skills/ai-dev-gate
```

初始快照（Phase 4 文档写入前）：

```text
源包：47 文件 / 774,371 字节 / 摘要 77ce967e46237cf3fa5ba7c138134f822385d426894ba6aeac4e158c43d64e71
安装副本：27 文件 / 335,674 字节 / 摘要 d7923408ca5084017053f2488e414bf159ade3398e0fe1c90514cda350e72cf5
缺少：20 个文件
内容不同：17 个文件
多出：0 个文件
check_skill --installed 退出码：1
```

缺少文件（20）：

```text
ai-dev-gate2.0主控提示词.md
ai-dev-gate2.0架构.md
assets/reflection_draft_template.md
docs/audit-v2/architecture-gap-analysis.md
docs/audit-v2/data-model-audit.md
docs/audit-v2/migration-risk.md
docs/audit-v2/phase-0-summary.md
docs/audit-v2/project-inventory.md
docs/audit-v2/script-dependency-map.md
docs/audit-v2/workflow-audit.md
docs/design/phase1-data-contract.md
docs/design/phase2-reflection-contract.md
docs/design/phase3-sync-contract.md
docs/test/phase1-test-report.md
docs/test/phase2-test-report.md
docs/test/phase3-test-report.md
scripts/casebook_model.py
scripts/privacy_filter.py
scripts/search_memory.py
scripts/sync_memory.py
```

内容不同（17）：

```text
CONTRIBUTING.md
README.md
SKILL.md
assets/casebook_seed/00_index.md
assets/casebook_seed/Rules_Structure.md
assets/incident_ledger_template.md
references/examples.md
references/protocol-v3.4.md
references/startup-prompt.md
scripts/check_all.py
scripts/check_casebook.py
scripts/check_skill.py
scripts/cloud_casebook.py
scripts/init_casebook.py
scripts/manage_casebook.py
scripts/migrate_casebook_ascii.py
scripts/wire_install.py
```

最终同步前（加入本契约、遵循度日志与本报告后）实测：源包 50 文件；缺少 23 个、内容不同 17 个、多出 0 个。最终只读日志保存在备份目录（`final-pre-sync.log` / `final-pre-sync.json`），作为“同步前留痕”。

---

## 二、备份

- 旧安装副本整体备份到 skills 目录之外：`~/.qoder/backups/ai-dev-gate-install-sync-20261125-210259/old-installed`。
- 备份包含 `.git`；备份目录不在 `~/.qoder/skills/` 下，避免被平台当成第二个 Skill。
- 备份目录同时保存初始漂移 JSON 与 `check_skill --installed` 原始日志。

---

## 三、同步方法

1. 只读比对与备份完成后才开始修改安装副本。
2. 镜像源包到安装副本：保留安装副本 `.git`；复制其余文件；排除 `.git`、`__pycache__`、`.idea`、`.pytest_cache`、`*.pyc`、`*.pyo`；删除源包中不存在的旧文件。
3. 不写案例库、不写 `~/.ai-dev-gate/cloud.json`、不访问网络、不修改真实 hook 设置。

---

## 四、同步后验收（硬门禁）

命令：

```text
python scripts/check_skill.py --installed ~/.qoder/skills/ai-dev-gate
python scripts/check_all.py --integration --casebook ~/.ai-casebook-test
```

通过标准：

- `check_skill --installed` 退出 0；[installed] 源包与安装副本一致；漂移为零。
- `check_all --integration` 退出 0；安装副本漂移不再作为 WARN。
- 源包与安装副本的文件数一致（源包 50 个文件；实际以 post-sync 日志为准）。

实际执行结果记录在 `~/.qoder/backups/ai-dev-gate-install-sync-20261125-210259/post-sync.log` 与交付回执中；不在此处预填未执行的结果。

---

## 五、Phase 4 硬验收

- 本轮同步完成后，Phase 4 期间任何影响安装内容的变更（脚本、SKILL、文档、配置模板）都必须重跑：
  - 只读漂移报告 → 备份 → 镜像同步 → `check_skill --installed` 零漂移 → 集成检查无安装 WARN。
- 任一环节不满足，Phase 4 验收失败。
- 安装副本同步不替代案例库/云端同步；它只是 Skill 包部署。

---

## 七、Hook 实现后同步先行（补充①）

- 2026-11-25，hook/E2E 实现完成后**第一个运行动作**是备份 → 同步 → 零漂移；H/E2E 与遵循度样本都在此之后运行，不留旧包运行窗口。
- 备份：`~/.qoder/backups/ai-dev-gate-hook-sync-20261125-212154/old-installed`（含 `.git`）。
- 预同步：源 52 文件 / 安装 50 文件；缺少 2（`scripts/check_platform.py`、`scripts/hook_observe.py`）；内容不同 8（SKILL、Phase 4 契约、遵循度日志、启动词、check_all、sync_memory、trigger_hint、wire_install）；多出 0。
- 同步后：`PASS [installed] 源包与安装副本一致（52 个文件）`，退出 0；post-sync 日志与 pre-sync 日志保存在该备份目录。
- 此后才运行 H1~H6 与 E2E；新增遵循度样本记录在同步后的新 SKILL 上。
- Phase 4 报告/日志写入后还会再同步一次并复核零漂移；最终验收以最后一次为准。

## 八、边界

- 未修改真实案例库、真实 `settings.json`/AGENTS.md、云端配置或远端仓库。
- 未启用真实库 hook；hook 测试留待契约确认后在测试环境进行。
- 备份与日志只在本机，可人工删除；删除前确认不再需要回滚。
