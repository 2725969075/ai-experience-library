# Phase 5 待办与挂起项（2026-11-25）

## 产品负责人未执行的三项人工确认（切换前置）
1. 肉眼抽检 3~5 条 C 迁移后全文（staging 路径见测试报告）
2. 核对 16 行 D 分类最终动作（phase5-d-classification.md）
3. 验证 legacy 备份完整性（~/.ai-casebook-legacy-backup-20261125-220213，manifest 93 文件 / 0fe1c61c…）

## 待产品负责人裁决
- legacy_redline=true 迁移例外：23 旧 C + staging C-032/035/036/037；接受→staging 有效；拒绝→改写红线或保持 legacy，需重建 staging
- 31 条 C 的 source/scope 保守默认值（task_retrospective/global/provisional/low），抽检后可要求调整重建

## 环境缺陷修复（已执行 2026-11-25）
- Windows 下 selftest 超时注入用例杀 git 子进程产生 0x800700E8 弹窗；已定性为预期测试行为 + UI 瑕疵。
- 已对 scripts 内 12 个含 subprocess 的文件执行：36 个显式调用 + 2 个 kwargs 分支加 `CREATE_NO_WINDOW`；`check_all` 显式传 stdout/stderr 防止输出丢失。
- 重跑：sync_memory 53 PASS、check_platform 27 PASS、check_all 退出 0；窗口枚举 0 新增可见窗口；T9 0.535s、T13 0.453s。
- 判定口径：T9/T13 超时注入导致的 0x800700E8 为预期失败；非预期 spawn 失败单独计真实失败，不得混算。
- 安装副本未同步：只读检查显示 12 个脚本 + 报告文档差异，另缺待办文档；待授权后按 Phase 4 硬验收备份→同步→零漂移。

## 切换审批门禁（switch_casebook 真实执行前）
- owner_confirmed=true、3~5 条 C full_text_ok、16 行 D 核对、D 工作表哈希、
  pre/staging manifest、check_all 退出 0、legacy 备份路径/摘要
- 三项人工确认通过 → 生成审批文件 → 单独批准切换（本轮已确认契约，切换未执行）

## 长期挂起（跨阶段）
- 真实库 hook 启用：等 3~5 次真实编码任务遵循度样本（当前 n=3 全为元任务，query 0/3）
- 云同步真实远端接入、多设备并发、其他平台（Claude Code/Generic）验证
- 目录重构（global/projects）不在 Phase 5 范围
