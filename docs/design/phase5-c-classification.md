# Phase 5 C 迁移工作表（真实库 staging）

> 31 条旧 C 的迁移结果。`updated_at` 全部为同一个迁移时间（补充②）。
> 本表是真实库 staging；测试库同号 C-001~C-031 是另一份副本。
> 31 条 C 的 `source` 均为 `task_retrospective` 推断值（`source_inferred=true`）；`status` 均 provisional、`confidence` 均 low、`scope` 均 global；无 verified。
> `legacy_redline=true` 是迁移例外：保留旧长红线原文，checker 只 WARN；新写案例仍 ≤30。该例外需产品负责人 staging 复核确认。

| ID | 名称 | scope | status | confidence | source | created_at | created_at_source | updated_at | tags | related | playbook | hit_count | legacy_redline | body_hash_before | body_hash_after | equal |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C-001 | 环境检测假阳性 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 假阳性家族 |  |  | 0 | true | 72ff3d0739ebd0e3 | 72ff3d0739ebd0e3 | OK |
| C-002 | 注释里的断言撒谎 | global | provisional | low | task_retrospective | 2026-11-22 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 假阳性家族 |  |  | 0 | false | 82a94c133e013869 | 82a94c133e013869 | OK |
| C-003 | 陌生电脑四个根因 | global | provisional | low | task_retrospective | 2026-11-07 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 假阳性家族 |  |  | 0 | true | 565cfaefde3d11a9 | 565cfaefde3d11a9 | OK |
| C-004 | detached起应用跑完不管 | global | provisional | low | task_retrospective | 2026-11-23 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 测量工具撒谎 |  |  | 0 | true | 37bdfff1345138b2 | 37bdfff1345138b2 | OK |
| C-005 | 环境继承开关改行为 | global | provisional | low | task_retrospective | 2026-11-22 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 测量工具撒谎 |  |  | 0 | false | 40530c4a163546a6 | 40530c4a163546a6 | OK |
| C-006 | 工具盲区被当没发生 | global | provisional | low | task_retrospective | 2026-11-07 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 测量工具撒谎 |  |  | 0 | true | fe6f9d9acf355db1 | fe6f9d9acf355db1 | OK |
| C-007 | 窗口不可见时路由对DOM错 | global | provisional | low | task_retrospective | 2026-11-22 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 测量工具撒谎 |  |  | 0 | true | 90385a3d8a74561b | 90385a3d8a74561b | OK |
| C-008 | 退出码撒谎 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 假绿 |  |  | 0 | false | 914625a9ddd2a8c0 | 914625a9ddd2a8c0 | OK |
| C-009 | 读不存在字段的断言永远绿 | global | provisional | low | task_retrospective | 2026-11-03 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 假绿 |  |  | 0 | false | d9697c1e5085a543 | d9697c1e5085a543 | OK |
| C-010 | 阴性对照缺失 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 假绿 |  |  | 0 | true | f59c589cc71c4b58 | f59c589cc71c4b58 | OK |
| C-011 | 收尾挂死后面没跑过 | global | provisional | low | task_retrospective | 2026-11-25 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 假绿 |  |  | 0 | true | ea790d58ce42f232 | ea790d58ce42f232 | OK |
| C-012 | 跑没跑要AB变种 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 假绿 |  |  | 0 | false | 29a5353fd22f6e25 | 29a5353fd22f6e25 | OK |
| C-013 | 校验挡在写盘之后 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 假绿 |  |  | 0 | false | 5d021db88322e129 | 5d021db88322e129 | OK |
| C-014 | 184块变45块旧产物 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 最后一公里 |  |  | 0 | true | 2ac2bbf31ab1a87e | 2ac2bbf31ab1a87e | OK |
| C-015 | 构建期注册的资产 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 最后一公里 |  |  | 0 | true | 7354074c58774833 | 7354074c58774833 | OK |
| C-016 | 规则被抢判分被劫持 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 判分与反馈 |  |  | 0 | true | e1625691f84d434a | e1625691f84d434a | OK |
| C-017 | 诊断卡与判分漂移 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 判分与反馈 |  |  | 0 | true | 71f2546eb236253d | 71f2546eb236253d | OK |
| C-018 | 推拉共用闸门锁死自救 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 判分与反馈 |  |  | 0 | true | 0fbf0c2c0d109c81 | 0fbf0c2c0d109c81 | OK |
| C-019 | 编行号 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 判分与反馈 |  |  | 0 | true | e433214ac2e30351 | e433214ac2e30351 | OK |
| C-020 | 同名不同物假重复 | global | provisional | low | task_retrospective | 2026-10-26 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 同名不同物 |  |  | 0 | true | ca4f9979d5aa6b57 | ca4f9979d5aa6b57 | OK |
| C-021 | 194节满绿漏了半壁江山 | global | provisional | low | task_retrospective | 2026-11-03 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 批量生成的覆盖度 |  |  | 0 | true | 1da7ba63e2afb5de | 1da7ba63e2afb5de | OK |
| C-022 | 关键词计数两个反例 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 批量生成的覆盖度 |  |  | 0 | true | 8d6a030e73fd1c40 | 8d6a030e73fd1c40 | OK |
| C-023 | 术语被比喻挤掉 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 批量生成的覆盖度 |  |  | 0 | true | 39a886a990bcfdd3 | 39a886a990bcfdd3 | OK |
| C-024 | 深色模式死角 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 项目特例区 |  |  | 0 | true | b3b82870f3be08d9 | b3b82870f3be08d9 | OK |
| C-025 | 资产流水线陷阱 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 项目特例区 |  |  | 0 | true | b233619f67e5c62d | b233619f67e5c62d | OK |
| C-026 | 分发实测先量再承诺 | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 项目特例区 |  |  | 0 | true | 10b988afb08f24ad | 10b988afb08f24ad | OK |
| C-027 | 落盘编码与BOM | global | provisional | low | task_retrospective | 2026-11-25 | migration_date | 2026-11-25T22:00:00+08:00 | legacy, 项目特例区 |  |  | 0 | true | 18a67893adfd6b69 | 18a67893adfd6b69 | OK |
| C-028 | 测量工具先自检 | global | provisional | low | task_retrospective | 2026-10-26 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 测量工具撒谎 | C-006, C-007, C-008, C-027 |  | 0 | false | bbebe5be4d7886d2 | bbebe5be4d7886d2 | OK |
| C-029 | 全绿收尾漏掉沉淀自检 | global | provisional | low | task_retrospective | 2026-10-27 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 沉淀循环失效 | C-014, C-020, C-028 |  | 0 | true | de19b34331f9d6ba | de19b34331f9d6ba | OK |
| C-030 | 0%候选人先拆口径再删数据 | global | provisional | low | task_retrospective | 2026-10-27 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 测量工具撒谎 | C-006, C-020 |  | 0 | false | 33997544565d2bad | 33997544565d2bad | OK |
| C-031 | 单文件编译过不等于应用能启动 | global | provisional | low | task_retrospective | 2026-10-25 | body_date | 2026-11-25T22:00:00+08:00 | legacy, 引用与存在/自证与实证 | C-014, C-015, C-028 | playbooks/slotbound/manual.md | 0 | true | d030f26500fca95f | d030f26500fca95f | OK |
