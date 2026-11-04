# Changelog

## v1.1.0 — 2026-11-04

案例库外置与文档边界补齐。

- 案例库唯一真源改为 `~/.ai-casebook/`，skill 包不再携带案例数据。
- 新增 `scripts/init_casebook.py` 与 `assets/casebook_seed/`：一条命令生成空骨架；已存在不覆盖，`--force` 才重建。
- `check_casebook.py` 默认校验 `~/.ai-casebook/`，新增 `--casebook <path>` 覆盖；目录缺失退出非 0 并给 init 提示。
- 路径引用全量改为用户级语义；`check_skill.py` 改为断言包内不应存在案例库，并把 init/seed 纳入必需文件。
- README 增「在场性边界」「转正裁决人」两节；协议九章正文未改，仅更新头部路径注释。

## v1.0.0 — 2026-11-04

首个开源版本。

- 新增标准 skill 结构：`SKILL.md` + `references/` + `scripts/` + `assets/`。
- 协议 V3.4 移入 `references/protocol-v3.4.md`；新增 `references/startup-prompt.md`（23 条启动词）与 `references/examples.md`（四个 worked example）。
- 案例库随 v1.0.0 包分发（31 条正式案例 + 4 条草稿）；项目名、账号、岗位号、表名、内部路径已脱敏。
- 新增 `scripts/check_skill.py`（结构/密钥/绝对路径）、`scripts/check_forbidden_patterns.py`（S2 禁词扫描）、`scripts/check_all.py`（一键全检）。
- 现有 `check_casebook.py` / `check_report_sediment.py` / `verify_exemption.py` 适配新目录结构，支持跨平台运行。
- 新增 `README.md`、`LICENSE`（MIT）、`CONTRIBUTING.md`、`.gitignore`。

### 协议 V3.4 历史

- 2026-10-26：D-001 自动转正为 C-028（测量工具先自检）。
- 2026-10-27：D-004 转正为 C-029（全绿收尾漏掉沉淀自检）；新增 S12「批次收尾先过 9.1」与 9.2 落点判据。
- 2026-10-27：D-002/D-003 转正为 C-030/C-031；建立 §I「引用与存在/自证与实证」。
- 2026-10-27：补 9.7 反向验证 `verify_exemption.py`；新增 S12 报告扫描器 `check_report_sediment.py`；`check_casebook.py` 增转正链与 `*变体*` 小节校验。
