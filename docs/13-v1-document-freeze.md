# 13｜NewPet V1.0 文档冻结记录

> status: confirmed
> status_scope: stage13_confirmed_v1_document_baseline_only
> change_policy: record_required
> development_readiness: partial
> blocked_by: [DEC-EXEC-01, DEC-EXEC-02]
> version: V1.0
> freeze_date: 2026-12-01
> source_baseline: cfccc7be85c0cc3aa7aacb36dae564859adb9db7
> api_baseline: openapi_0.3.0
> migration_baseline: V001_and_V002_R3
> v002_sha256: 440db00c2c7f1bcb546bb16ddb9f470da866ff110700e98e3310463730b24865
> v001_sha256: c340be6abd87501f07f57a169bb5895162f7f4bf46505196f7188eed9392f632

## 1. 冻结结论

依据项目方正式冻结文档阶段的确认，锁定 `potallllll/newpet` 本次发布的 V1.0 已确认需求、首批技术契约、验收标准及交付顺序。来源提交已包含阶段 11 R3 与经核对的 M1～M7 路线图。冻结记录在主仓合并后，以主仓包含本记录的提交作为后续引用点。待定事项沿原模块状态和准入条件继续跟踪。 [来源提交](https://github.com/potallllll/newpet/commit/cfccc7be85c0cc3aa7aacb36dae564859adb9db7) · [当前状态](REQUIREMENTS-STATUS.md) · [总流程](00-project-workflow.md)

## 2. 冻结范围与版本处理

| 范围 | 锁定依据 |
|---|---|
| V1.0 必须实现 · 双端核心 | 以 [FRZ-01～05 与 A1-E2E-01～06](12-v1-acceptance-and-freeze.md) 为索引，沿 [角色与账号](02-roles-and-accounts.md)、[顾客端规范](03-customer-miniapp.md)、[页面地图](03i-customer-screen-blueprint.md)、[店员端规范](04-staff-miniapp.md)及各子模块的已确认规则。店员端布局和老板菜单排序按 [10d](10d-staff-layout-and-owner-menu-checklist.md)。 |
| V1.0 必须实现 · 后续接入 | 沿 FRZ-06 和 [文档地图](README.md) 中对应业务。双端稳定后推进 [阶段 05 平台 Web](05-platform-web-admin.md)，平台审核与前台回写按对应能力签收。 |
| V1.1 预留／V2.0 未来 | 后续版本按 FRZ-07 和各原模块待定范围管理。既定延后事项保留原状态，具体归属 V1.1 或 V2.0 时在相应版本立项记录。 |
| 已退役 | FRZ-08 与 [字段注册表](FIELD-REGISTRY.md)继续约束历史兼容和新写入。跨店档案或服务史导入、线上申诉、直接改余额、覆盖已结算金额等流程维持退役边界。 |

## 3. 工程底座与交付顺序

- 阶段 08 锁定 [OpenAPI 0.3.0](../contracts/openapi.batch-a.json)、[授权矩阵](../contracts/authorization-matrix.csv)、[字段追踪](../contracts/field-trace.csv)和 [HTTP 参数追踪](../contracts/parameter-trace.csv)。现有 144 个操作按路线图分到 M1～M4，M1 首条 23 项涵盖冷启动会话回查。
- 阶段 09 V001 与阶段 11 V002 R3 按原迁移版本与文件指纹固定。后续附加迁移按对应阶段发起评审，M7 平台账号的 V003 计划仍依阶段 05 契约与既有数据检查。 [迁移手册](11-v002-migration-runbook.md) · [技术架构](11-technical-architecture-and-runtime.md)
- 先交付顾客预约 → 门店确认 → 到店检查并开工 → 服务完成 → 登记线下收款 → 顾客回看原账单。再依次接双端剩余业务，按 M5～M6 完成环境、提审及试点验收，平台 Web 随 M7 后置。 [M1～M7 路线图](12-a1-core-monorepo-kickoff.md)

## 4. 冻结后的待办与证据

| 项目 | 当前处理 |
|---|---|
| 正式开工与阶段 14 | 阶段 14 开发总提示词待产出。DEC-EXEC-01／02 仍待登记实际开发分支、授权、实施与验收负责人、联调和部署环境以及测试／正式 AppID。按 [执行标准](execution/deepseek-execution-standard.md)和路线图处理。 |
| 混合状态事项 | 各模块 `pending_scope` 及依赖保持原判定，包括平台账号与动作契约、受门槛限制的字段映射、首页争议精确视觉和后续业务边缘流程。相应功能按正式设计与上线路径逐项收口。 |
| 已有验证 | 308 个契约样例、19 个 AppID 合成门禁、MySQL 8.0.46 和 8.4.9 各 61 项阶段 11 探针有独立证据。 [契约验证](08-contract-verification.md) · [运行验证](11-runtime-verification.md) |
| 真实应用验收 | 双端首链、真实微信、目标环境 Flyway／Redis、私有对象和备份恢复仍按 G12 及 M5～M6 取证。未执行标 `not_run`，环境阻塞标 `blocked`。 [阶段 12 验收清单](12-v1-acceptance-and-freeze.md) · [技术准入](11-stage12-admission.md) |

## 5. 变更记录

已冻结规则的变更应提交到对应正式模块，并在 Git 记录旧规则、新规则、受影响端、字段／接口、迁移与验收用例；同步更新状态页或本索引中受影响的范围。交付批次、证据和待决项按相应文档更新，后续实现从当前主仓正式文件读取。 [文档地图和变更规范](README.md)
