# NewPet 正式 API 与数据库规划

> `status: pending` · 正式环境执行规划，不替代仓库里的需求状态、冻结契约、迁移或发布准入。本文件不授权部署。

**v1.0 决策稿｜生产放量暂缓。** 先从已审计提交 `05d645c5718cae00cedd4c5f9ac14a6c8cde8e11` 准备可追溯的后端与双端正式候选，同时核验私网和备份恢复。SSH 登录只证明通路，CI 通过只证明代码检查；两者都不能代替正式制品、恢复演练或真机验收。**NewPet 不接线上支付：店员或老板记录已在线下发生的实收、充值与退款，不触发扣款或划款。**

## 1. 正式架构与容量

顾客端、店员端 → 同一批准的 HTTPS 网关 → 至少两个无状态 Spring Boot API 实例（Java 21） → 私网托管 MySQL 8.0 主库及跨可用区备节点。Redis 7.x 兼容服务用于加速、限频和唤醒；Worker 独立部署、授权和启停。私有对象存储与 KMS 按获批能力接入，平台 Web 后置。生产、测试、恢复演练的账号、链路、库和密钥分开。MySQL、Redis 和应用管理端口不暴露到公网。

如果现有轻量机仍是 **2 核 / 2 GB / 40 GB**，只作为 HTTPS 入口候选，不把 API、数据库、缓存和 Worker 全装上去。单入口本身仍是单点；要求高可用时使用有实测切换证据的入口。先确认规格和磁盘，再验证「网关→API」及「API、Worker→数据服务」的私网路由、DNS 与证书主机名，之后才选型。轻量机和普通 VPC 默认不因同地域就互通；按产品与代理版本确认 Redis 强制 TLS 和账号权限能力。以合成数据压测预约、并发结算、报表、备份并存和单实例摘除，记录 p95、错误率、JVM 峰值、连接池、锁等待和磁盘 I/O；未测不承诺容量。[仓库运行与恢复设计](https://github.com/potallllll/newpet/blob/05d645c5718cae00cedd4c5f9ac14a6c8cde8e11/docs/11-operations-and-recovery.md) · [腾讯云轻量内网互联](https://cloud.tencent.com/document/product/1207/56847) · [腾讯云 Redis TLS](https://cloud.tencent.com/document/product/239/140737)

## 2. API 范围、权限与变更

本规划原审计快照（05d645c）的 OpenAPI 3.1 文档版本为 `0.3.0`，统一基址 `/api/v1`。授权矩阵共 **147 个操作**：顾客专用 26、店员端受众专用 105、双受众 16。端别不是角色；105 项含老板专属操作，且不是生产开放数。发布清单按 operation_id 固定端别、角色、对象作用域、幂等、版本、开关、验收证据。[OpenAPI](https://github.com/potallllll/newpet/blob/05d645c5718cae00cedd4c5f9ac14a6c8cde8e11/contracts/openapi.batch-a.json) · [授权矩阵](https://github.com/potallllll/newpet/blob/05d645c5718cae00cedd4c5f9ac14a6c8cde8e11/contracts/authorization-matrix.csv)

| API 面 | 已有接口示例（相对基址） | 正式要求 |
| --- | --- | --- |
| 登录、会话 | `POST /auth/wechat/exchange`、`GET /auth/session` | 本环境只登记一个正式 AppID；后端与微信核验并绑定受众，按当前会话、任职与门店状态授权；不把同手机号或跨 AppID 同 OpenID 当作直接合并依据。 |
| 顾客预约、订单 | `POST /customer/stores/{store_id}/appointments`、`GET /customer/stores/{store_id}/orders` | 只读本人获准的投影或写本人业务；服务端确认宠物、门店、订单的关系，不能只信 URL。 |
| 门店查询 | `GET /staff/orders`、`GET /staff/orders/{order_id}` | 老板与在职店员按角色看本店范围；只读字段的新增不授予写权限。老板专属操作逐项鉴权。 |
| 手工账务 | `POST /staff/orders/{order_id}/settlements/{settlement_id}/payments` | 检查本店、原单、结算状态、金额和版本；实收登记与应收调价分开。充值和退款沿原钱包、原充值或原结算单核对。 |

按契约处理 401 未认证、403 无权限、私有对象 404 同形不可见、409 业务状态/版本/幂等冲突、429 限频、503 依赖不可用。返回脱敏 `request_id`。兼容性不能只看新增字段：新枚举、必填字段和金额格式也要跑旧版双端；破坏性变更单独版本化并设迁移期。超时成交补记（A_EVIDENCE）、正式发券、未验收媒体/AI、真实微信订阅按各自门禁关闭，不靠改配置临时放开。

统一应用当前授权矩阵为 148 个操作：顾客上下文专用 29、门店上下文专用 102、可用于两种上下文 17。这不是正式开放数。当前代码与鉴权、签收和回退请看[单 AppID 手册](unified-app-runbook.md)和[完整对照表](unified-api-map.csv)，勿用旧双包签收流程。

## 3. 数据模型与写入一致性

- **身份和归属。** 平台身份、微信绑定和会话由主库维护；任职限定门店。顾客私有资料、门店经营资料、授权媒体分对象核验。所有私有查询和写入检查真实归属，不把传入的 `store_id` 当作权限。

- **账务和库存。** 原单 → 结算 → 实收/退款记录及分摊；余额由钱包账本确定，库存由预占与流转事实确定。V003 的 `settlement_receivable_fact` 是追加式已核应收，不等于实收，也不是 M4 权威来源。金额沿契约与数据库使用十进制和分精度，本金、赠金和退款分摊分别留痕。事件时点存 UTC，经营口径用北京时间；寄养 03:00 截点不当成财务自然日。

- **同一笔只写一次。** 按权限作用域、动作、`Idempotency-Key`、规范化请求摘要做持久幂等。同键同参恢复原结果，同键异参拒绝；锁原单/结算、复核权限和版本，一次事务写业务、账本、必要审计、Outbox 与回执。外部调用在事务之外。已入账但回执丢失、随后余额也读不到时，显示「原单待核实」，保留原键和原单；恢复后查原回执，不开新单、不重记、不以余额猜测。外发结果未知转查询或人工，不盲重投。

- **故障与隐私。** Redis 失效时敏感新认证暂停，允许的既有请求以 MySQL 权威校验并保守限流；不能把 Redis 当金额、库存或撤销事实。主库不可用时不返回“空余额”冒充正常。日志、代理和 APM 用白名单：不记手机号、凭据、原件和带签名 URL。[技术与运行设计](https://github.com/potallllll/newpet/blob/05d645c5718cae00cedd4c5f9ac14a6c8cde8e11/docs/11-technical-architecture-and-runtime.md)

## 4. 数据库权限、迁移与灾备

**角色分开：** API、Worker、迁移、备份和审计只读分别授予最小权限；运行账号没有 DDL 权限。MySQL 走私网 JDBC TLS，校验 CA 与主机名；Redis 用私网强制 TLS、证书校验及分角色 ACL。密钥由受管服务发放，源码只留占位，不把真实值塞进启动参数、构建包或日志。

**冻结 V001 → V002 → V003：** 核心、运行基础、已核应收依序执行。三份 SQL 的建表定义分别为 54、9、1，不含 Flyway history；这是源码盘点，不是生产库盘点。分别对空库首装和存量升级演练；迁移前确认目标、版本、恢复点和 Flyway 历史校验和，迁移后核对约束、计数、账本和锁等待。未知版本、校验冲突或迁移中断即停止，不手改 history、不写生产种子、不手工 DROP。V004 或以后须另审批，提交来源、SQL、数据规模、锁影响和回退证据；采用先扩展、双版本兼容、核验后再单独收缩。[冻结迁移目录](https://github.com/potallllll/newpet/tree/05d645c5718cae00cedd4c5f9ac14a6c8cde8e11/backend/src/main/resources/db/migration)

**恢复目标而非既成结果：** MySQL 每日加密全备、持续异地归档 binlog，初始 PITR（按时间点恢复）窗口 14 天；RPO ≤ 5 分钟（可容忍数据丢失窗口），RTO ≤ 2 小时（恢复业务所需时间）。若启用私有媒体，对象存储目标 RPO ≤ 15 分钟、RTO ≤ 4 小时。PITR 窗口不替代业务档案保留期限。先在隔离库验证备份及 binlog 连续、原单金额守恒、对象引用，再换授权纪元、废止旧会话/票据并核对恢复点后的撤销。记录事故、恢复点和业务恢复的时间，实算 RPO/RTO；不直接覆盖仍在使用的库。[仓库恢复目标](https://github.com/potallllll/newpet/blob/05d645c5718cae00cedd4c5f9ac14a6c8cde8e11/docs/11-operations-and-recovery.md#L79-L102) · [腾讯云 MySQL 回档](https://cloud.tencent.com/document/product/236/7276)

## 5. 实施顺序与停点

1. **发布负责人：** 固定提交、后端和两个原生正式候选、三件摘要、受保护构建回执、启动配置和上一版兼容说明。没有获批正式产物就先本地构建，`server-test.zip` 与联调启动器不能改名顶替。

2. **云运维、DBA 和微信管理员：** 核对目标资源、私网链路、正式 HTTPS 域名和统一 AppID，核对唯一发布包与后端生效映射。若纳入寄养媒体，店员 `request(PUT)` 与顾客预览链路按实际域名另测。记录证据编号，不记录密钥。[双端发布交接](https://github.com/potallllll/newpet/blob/05d645c5718cae00cedd4c5f9ac14a6c8cde8e11/docs/execution/m5-3-offline-release-preparation.md)

   **域名记录（2026-12-20）：** 正式 API 拟使用 `newpet.icu`。腾讯云控制台显示根域名 A 记录状态为「正常」，HTTPS 为「未设置」；公网 DNS、证书和 API 可达性尚未独立验收。证书覆盖该主机名、HTTPS 网关及 `/api/v1` 路由验收通过后，再将 `https://newpet.icu` 登记为微信双端的 request 合法域名，客户端 API 基址使用 `https://newpet.icu/api/v1`。备案和双端真机校验仍待确认；本记录不代表已上线。

3. **DBA 与 QA：** 先跑迁移和恢复演练，再在隔离环境用合成门店 A/B、顾客 A/B 和老板/店员账号测越店拒绝、停用撤销、原单防重、回执丢失、DB/Redis 降级、微信双端冷启动与真机。出现越店可见、重复记账、未知结果盲重投、恢复后旧会话可用，直接停止放量。[G12 准入清单](https://github.com/potallllll/newpet/blob/05d645c5718cae00cedd4c5f9ac14a6c8cde8e11/docs/11-stage12-admission.md)

4. **发布负责人：** 获批后才执行独立迁移 → API 受控健康检查 → 核心业务小范围放量 → 逐项批准 Worker 与外部渠道。微信上传、提审、发布分别留回执；一端未过不能用另一端代签。

5. **回退负责人：** 先停受影响写入和外发，再摘除候选、切回与当前 schema 兼容的已验旧版。首次发布没有上一版，就回维护状态；已有新业务事实时先隔离回放、对账和修复授权，不直接拿旧库覆盖生产。

**现在可并行：** 准备正式候选三件套；核对现有云主机与私网路径；拟定隔离恢复演练。正式部署前必须同时收齐：**获批制品、目标资源与身份配置、容量/恢复/双端验收证据**。本规划不修改仓库、数据库或服务器。
