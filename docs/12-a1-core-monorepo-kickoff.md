# 12｜首批单仓开工与 V1.0 上线路线图

> status: mixed
> status_scope: stage12_a1_core_kickoff_plan
> confirmed_scope: repository_layout_delivery_order_and_first_slice_acceptance
> pending_scope: formal_implementation_start_environment_delivery_owners_and_full_rollout_schedule
> development_readiness: partial
> blocked_by: [DEC-EXEC-01, DEC-EXEC-02]
> planning_baseline: 2eae5df5ceec8dc1914adfae5af6716811b294eb

## 1. 首条交付与全程里程碑

在 `potallllll/newpet` 单仓推进。第一条可运行链路是**顾客预约 → 门店确认 → 到店检查并开工 → 服务完成 → 登记线下实收 → 顾客回看原账单**。K0～K5 是 M1 的开工步骤；M2～M7 继续覆盖双端剩余功能、发布和后置的平台 Web。M2～M7 的具体日期、负责人和环境随各批次登记。开工分支建议为 `codex/a1-core-init`。本路线图引用现行业务规则和阶段 08 契约，已确认的 V1.0 文档见[阶段 13 冻结记录](13-v1-document-freeze.md)，DEC-EXEC-01／02 的剩余事项按状态页执行。 [冻结清单](12-v1-acceptance-and-freeze.md) · [技术架构](11-technical-architecture-and-runtime.md) · [当前状态](REQUIREMENTS-STATUS.md)

| 里程碑 | 交付 | 进入下一步的证据 |
|---|---|---|
| M1 · 预约与收款首链 | 执行 K0～K5，同时启动外部准备。首链选择 23 个已登记操作，优先验证单宠、单项目、单笔真实线下渠道。 | 同一预约、原服务、原结算及顾客账单一致。重复提交、越权、过期会话和错误应收均有前后状态证据。 |
| M2 · 双端服务与寄养 | 补营业配置、店员及档案、预约改期／终止、快开、洗美与护理、寄养多宠和分批离店、挂单、站内通知。 | 多宠只结本批、未收可按规则修正离店时间、结算后时间和原账目受保护。店员停用后旧会话失效，站内消息可读。 |
| M3 · 商品、钱包与原单账务 | 补单 SKU、购物车、商品需求、预占和超时扫描、手录入库、消费补收与退款、充值／充值退款、选券及业绩核对。 | 库存、钱包、券、资金和审计能按原单对账。锁、超时、重试、原路退款及赠送权益已用的分支通过。 |
| M4 · 按依赖开放的能力 | 接入私有媒体四步、真实收款凭证和超时商品补记、邀请码、AI 拍照入库／洗护报告，以及已获微信授权的订阅通知。 | 真实供应商或微信证据齐全后逐项开开关。未满足依赖的功能按契约显示原状态；无图服务和手录入库仍可用。 |
| M5 · 预发布验收 | 对拟发布范围做并发压测、故障注入、备份及 PITR、版本回滚、真机和发布配置检查。 | 验收记录能复跑，首批拟发布的操作和业务用例逐项签收。阻断问题全部关闭，拟延后能力明确范围、依赖和关闭状态。 |
| M6 · 统一小程序提审、灰度与正式放量 | 一个 AppID、一份构建、一次小程序提审；获得对应批准后进入受控试点，完成 7 天并行记账核对，再独立放量。 | 统一小程序审核、真实构建和回执一致；试点日报、账务和业务状态对齐，故障回退已演练。 |
| M7 · 平台 Web | 双端稳定后，评审后续迁移和平台 API，完成 `apps/platform-web/` 的建设及独立域名发布。 | 平台身份、导出、受限修复等按阶段 05 验收；平台 Web 停用时双端核心链正常。 |

### 1.1 本轮开工与待实测分账

本轮只统计开发、修复、隔离复验和验收准备，不执行真实门店、微信真机、外部服务或目标环境实测。已有代码或测试工具、且所列事项本身只剩真实环境执行的，移入 **待实测**，不计入本轮待完成。这个状态既不是实测通过，也不是正式验收或上线。

| 单独排期的事项 | 本轮状态 | 已有依据与实测范围 |
|---|---|---|
| 顾客消费历史真机复验 | 待实测 | [后端 #28](https://github.com/potallllll/newpet/pull/28)、[前端 #29](https://github.com/potallllll/newpet/pull/29) 已合入；用测试 AppID 和真机核对分页、切店及跳转原单。只标记这一项真机复验，不代表整套顾客端签收。 |
| 寄养加餐及入住联动真机复验 | 待实测 | [按钮修复 #25](https://github.com/potallllll/newpet/pull/25)、[联动修复 #34](https://github.com/potallllll/newpet/pull/34) 已合入；用测试账号复验店员端加餐入口和顾客端购物车、站内消息联动。 |
| DeepSeek 独立供应商测试冒烟 | 待实测 | 独立工具已有本机模拟验证；仅在测试环境用合成素材验证调用，不启用真实门店数据或生产接口。AI 产品报告读写、任务恢复及联调仍另计待完成。 |

READ-01 业绩手机号漏查仍待修复和隔离回归；A2 仍待补冷首访、索引撤回期间的并发证据与迁移审核。私有照片正式相册及授权投影、微信跨实例授权和外发闭环、AI 产品接入、恢复控制面以及凭证正式接入，均不因存在隔离证据而移入「待实测」。备份、回退、双端构建配置等未完成的验收准备仍单独跟踪。M6 提审、试点和放量按原发布门禁后置。

正式验收口径不变：M5.1 仍为 0/59，G12 仍为 0/12。本次更新只调整跟踪分类，不修改契约、代码、迁移或正式发布条件。

## 2. M1 单仓初始化与首链

| 步骤 | 交付与通过条件 |
|---|---|
| K0 · 准备 | 从当前 `main` 固定阶段 08 OpenAPI 0.3.0 和阶段 11 V001／V002 R3，登记开发分支、双端与后端负责人、联调和验收负责人、部署目标及选择的环境。区分本地占位、有效测试号和生产正式 AppID；只登记密钥引用和变量名。 |
| K1 · 骨架与联调数据 | 建 `backend/`（Java 21、Spring Boot 3.5 系列、Maven Wrapper、Flyway）、`apps/miniapp/`（顾客主包及工作台分包）（uni-app Vue 3），预留 `apps/platform-web/`。MySQL 8.0、Redis 7.x 兼容，锁定实际版本及构建命令。空库和带存量迁移均检查 Flyway 历史。独立测试种子按下文执行，验收从全新检出完成构建、种子重跑及健康检查。 |
| K2 · 身份、冷启动和预约 | 双端接微信与手机号认证，会话回查先于进入需要权限的页面。顾客选门店和本人宠物发预约，店员从列表进入详情并确认。实测冷启动时的有效会话、已过期凭证、店员停用及恢复，旧会话不会复活；另验跨店、错误受众及同键重试。 |
| K3 · 到店、开工、完成 | 原预约转唯一服务单，逐宠检查后手动开始。完成时确认有无新增异常，照片和普通说明依规则选填。完成后顾客能从原服务读回，账单显示实收尚未登记；按原规则提交审计和站内通知事件。 |
| K4 · 原单收款和回看 | 员工从原订单结算范围登记实际线下渠道与发生时间，写入一笔初始付款，按真实归属记账；顾客从本人订单及服务回查。收款请求只断言服务端当前应收，金额、版本或权限不符无业务副作用。 |
| K5 · 首链签收 | 关闭完整平台 Web，跑 A1-E2E-01～06 并保留真实端、请求和数据库证据。验证断线回原单、重复和并发、越店、员工停用及异常检查。测试号无法提供的真实微信能力单独标记 `blocked`。 |

### K1 联调种子与环境边界

- 提供可按稳定业务标识重跑的独立种子脚本，放在 Flyway 迁移目录外。空库先跑原 V001／V002，再显式执行种子。仅接收经过校验的本地库或隔离联调库，生产及未列入许可的目标立即退出。脚本只处理本轮创建的联调记录，保留执行日志，不覆盖已有业务、口令或密钥。
- 最少包括每环境一个可信应用与 V004 的 `auth_miniapp_issuer` 登记（历史 `auth_wechat_app` 行不授权）、1 家可预约门店、1 个有效老板或店员身份及任职关系、2 个启用洗护项目。本地用独立合成顾客与 1 只自有宠物，另准备不同门店或不同顾客的负例身份。首次执行、重复执行和换用空库执行的结果均须可复验。建店和项目维护在契约中属 `A2_ENABLER`，K2 可直接使用已准备的测试门店。
- 本地 AppID 占位值沿现有配置。Spring 合成认证实现用 `@Profile("local")` 隔离；启动配置校验同时拒绝联调或生产启用合成认证，CI 检查生产配置及真实构建。隔离真机联调从环境注入本环境唯一有效测试 AppID，测试顾客通过真实微信与手机号认证建立身份，店员通过已验证的测试身份关联任职。合成结果只记本地证据。 [AppID 配置](../infra/wechat/development-appids.json) · [发布检查](../scripts/check_miniapp_release.py)

### K2～K4 接口交接

| 步骤 | 契约操作 | 关键验证 |
|---|---|---|
| K2 · 双端与目录 | `exchangeWeChat`、`verifyWeChatPhone`、`getSessionContext`、`listPublicStores`、`getPublicStore`、`listPublicAppointmentServices`、`listOwnedPets`、`createOwnedPet` | 两端冷启动持已有凭证访问 `GET /auth/session`，按服务端当前用户及经营关系进入对应页面；无凭证或确定失效则重新认证。网络或依赖故障提示重试，不沿用旧任职。 |
| K2 · 顾客预约到门店 | `createAppointment`、`getOwnAppointment`、`listStaffAppointments`、`getStaffAppointment`、`confirmAppointment` | 服务端确定门店、顾客和父对象，同键仅提交一次。 |
| K3 · 店员履约 | `convertAppointment`、`getStaffService`、`startService`、`completeService` | 原预约和服务版本符合条件才推进，服务完成才进入收款。 |
| K4 · 收款及回看 | `getStaffOrder`、`getStaffSettlement`、`recordInitialPayment`、`getOwnService`、`listOwnOrders`、`getOwnOrder` | `final_receivable_amount` 用于断言，外部渠道提交实际 `payment_occurred_at`，顾客读取同一原单。 |

后端验证当前会话、端受众、门店／本人、父对象、状态及版本。业务事实、审计和 Outbox 行在同一事务提交。M1 验主链原事件与站内最小投影；M2 接消息列表和已读，M4 再启微信订阅。端上断线先查原单或重用原幂等键，提交成功或退出按原规则清理本地临时缓存。 [OpenAPI](../contracts/openapi.batch-a.json) · [授权矩阵](../contracts/authorization-matrix.csv) · [验收用例](08-acceptance-matrix.md)

## 3. M2～M4 剩余功能执行顺序

| 顺序 | 实施与验证 |
|---|---|
| M2.1 · 身份、配置、预约补全 | 依次接任职邀请与入职管理、营业设置、服务项目及本店资料，再补顾客／店员预约列表、改期提议、撤销、拒绝和未到店。访问权限使用当前有效会话；跨端换绑须有可信微信分组证据。 |
| M2.2 · 洗美护理和寄养 | 扩展快开、项目加项、历史、取消／中止与合法补改。寄养先入住和日常照护，再多宠独立记录及分批离店；已离店未收款可按版本修正实际离店时间并重算原批，保留首次确认事实。挂单与离店分离，挂单解除后保留历史。无图路径先通，M4 接媒体。 |
| M3.1 · 商品和库存 | 先单 SKU、分类和库存校正／人工入库，再顾客需求、店员确认预占、结算出库、取消／超时扫描，最后实际退货回库。扫描和收款使用同一原单和预占事实竞争；不依据历史扫描结果覆盖已成交记录。寄养加餐沿有在住关联的普通商品。 |
| M3.2 · 钱包、优惠与账务 | 先储值与账本读回，再券模板及发券，最后结算选券、锁券、释放和成功后核销。原单调价、免单、补收和消费退款按支付原渠道及钱包原组成处理；充值退款区分标准与老板协商模式，已用赠送权益不得静默进入自动计算。补齐订单归属和实际实收减退款的业绩取数。依赖外部凭证的补记在 M4 开放。 |
| M4.1 · 媒体与凭证 | `createMediaUploadIntent` → 客户端上传本次对象 → `completeMediaUpload` 校验真实类型／尺寸／内容及不可变版本 → 父对象授权挂接后 `getAuthorizedMediaDownload`。验跨店、过期、对象替换和旧链接；寄养健康资料可直接挂原 `boarding_stay`，营业执照保留正式可见范围。外部收款证据和超期商品补记联验时间、分摊上限、原单、库存及幂等。 |
| M4.2 · 渠道及受条件能力 | 验 Outbox 领取、租约回收、旧令牌拒回写、单次入站通知；微信订阅按真实授权和不确定投递规则降级。邀请码验证单次兑换、期限及密封回执。AI 拍照识别只回填原入库表单；AI 洗护报告按顾客发起及同单一次规则，广告或识别依赖未通过时保持对应能力关闭。 |

操作清单在附录中逐个登记。上传动作、后台扫描、Outbox worker 和实际部署环节是工程交付，也纳入验收记录。当前未进入 OpenAPI 首批契约的业务，按归属模块、字段登记与冻结清单另行交付。 [寄养与店员端](04-staff-miniapp.md) · [原单账务](03d-customer-orders.md) · [钱包与券](03c-customer-wallet.md) · [商品与入库](03e-customer-products.md) · [运行恢复](11-operations-and-recovery.md)

## 4. 外部前置与并行安排

以 K0 为起点开办外部事项，每项登记实际负责人、发起日、预计日、回执、阻塞及替代的可验证范围。计划以依赖和回执推进，审核周期按地区、主体和服务商实际进度更新。

| 事项 | 何时启动 | 最晚所需证据及未完成时的安排 |
|---|---|---|
| 域名、备案与 TLS | K0 并行确认 API、下载、平台 Web 所用域名及部署地区，核对域名 ICP 和统一小程序备案适用要求并提早报送。 | M5 确认预发布域名、证书和微信合法域名配置；M6 提审／公开访问前按适用要求拿回执并配好正式域名。平台独立域名的手续同步准备，开通在 M7。 |
| 统一小程序主体和类目 | K0 核对发布主体、管理员、本环境唯一正式 AppID、微信要求的企业认证及适用宠物服务类目所需资料。同步准备体验号、隐私保护指引和审核路径。 | K2 真机联调使用有效测试环境；M6 校验统一小程序主体、类目、两个操作上下文的隐私覆盖与唯一正式制品。只按实际官方审核结果放行。 |
| 微信开放平台／UnionID | K0 核对账号归属、历史关联资格及可信开放平台命名空间，申请相应权限。 | M2～M4 仅在旧应用绑定有待识别时核对可信同一命名空间归组证据。缺乏证据时不自动归并历史账号；保留原数据，按统一应用认证与个案核验流程处理。 |
| 云 MySQL／Redis／私有对象存储 | K0 并行申请隔离联调和生产预发资源、网络、数据库备份归档、私有桶、KMS、告警及账户权限。 | K1 有可用 MySQL／Redis，M4 有私有存储、权限及授权下载，M5 有目标规格预发布、备份与恢复环境。生产凭证经受保护环境注入。 |

## 5. M5～M6 验收、提审与灰度

| 节点 | 执行动作及验收证据 |
|---|---|
| M5.1 · 全范围回归与并发 | 以阶段 08 的 59 条用例和 G12 技术准入为基准，逐条标明拟发布范围和实测结果。用并发连接试最后一件商品、同一张券和同一订单的券锁、同一退款余额／赠送权益、重复收款、预占到期与商品成交竞争。检查唯一业务事实、真实出入库和金额总额守恒；留准确的并发量、吞吐量、P95／P99、错误率与 DB 锁等待，按批准负载验收。 |
| M5.2 · 故障与恢复 | 隔离预发模拟 Redis 断连、超时或清空，验证当前鉴权、限频降级、Outbox 与预占扫描继续、旧租约不能回写、库存／资金／券无重复写入。生产同规格预发跑第一次加密 MySQL 全备和连续 binlog PITR，恢复到独立实例并排除停止点后的事务；核对实收、退款、余额、库存、券、权限和对象版本。MySQL 目标 RPO ≤ 5 分钟、RTO ≤ 2 小时，私有对象目标 RPO ≤ 15 分钟、RTO ≤ 4 小时。演练记录故障时点、恢复点、可恢复服务时点，以及应用回退或前向修复处置。 |
| M5.3 · 发布候选签收 | CI 做契约、迁移、后端测试、统一主分包构建和 A1 冒烟；独立验证正式发布 AppID 及构建摘要回执、生产关闭合成认证、隐私和日志脱敏。真机走首链、门店关闭、停用会话和依赖降级，建立版本、开关和回退记录。 |
| M6.1 · 统一小程序向微信提审 | 登记正式 AppID、类目、隐私保护指引、协议及数据用途、合法域名、审核账号／体验入口和最短审核路径。记录唯一制品提交、补件与通过的版本，分列顾客/员工/老板的验收路径。获得所需批准后，使用已验签同一构建进入灰度。 |
| M6.2 · 试点 7 天并行对账 | 在批准的少量社区门店运行连续 7 天。线下收付款只实际发生一次，店主用既有台账和 NewPet 独立核对事实；NewPet 每笔按原单入账一次。每日按原单及真实发生时间对预约、完成、收款、退款、余额和库存，登记差异、服务中断、责任人及修复版本；客流不足时补做实际样本再签收。 |
| M6.3 · 放量或暂停 | 统一应用审核通过且两个业务上下文签收、试点对账无未解释差异、发布范围无阻断问题且回退演练通过后放量。发现越权、错账、重复收款或主链不可用时暂停扩大，按已批准回退方案保全原单和审计。修正后重跑受影响用例、对账并恢复放量。 |

验收台账分别记录文档／Schema、合成数据库探针、实际接口、真机和目标环境。每条含提交 SHA、构建及迁移版本、环境、用例与请求 ID、预期、实测、脱敏证据及负责人。未执行记 `not_run`，环境通不过记 `blocked`。 [阶段 08 联测矩阵](08-acceptance-matrix.md) · [G12 技术准入](11-stage12-admission.md) · [运行与恢复目标](11-operations-and-recovery.md)

## 6. M7 平台 Web 后置建设

1. **先冻结平台契约与迁移方案。** 双端 M6 稳定后，按阶段 05 收口平台账号发放、重置、会话、导出留存和动作契约。平台 Web 迁移须在 V001～V004 之后按届时实际未用版本另行评审，先建 `platform_admin`，再按阶段 09 终审 §9 为 `payment_record.actor_platform_id`、`refund_record.actor_platform_id`、`refund_request.editing_platform_id` 三处专属列同批补到平台账号主键的外键。先核对已有非空值和孤立引用，建立必要索引，验收引用约束后再开放平台代办及退款草稿入口。所有已入库迁移按原版本原字节保留。`idempotency_record.actor_kind/actor_id` 和 `audit_log.actor_type/actor_id` 继续按各自的身份类型追溯经办人。平台账号使用独立账号密码，多账号统一权限，审计保留实际经办人。 [V001 SQL](../backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql) · [平台规范](05-platform-web-admin.md)
2. **再上线平台能力。** 在 `apps/platform-web/` 按阶段 05 的三组九项逐批建设。优先账号鉴权、首页待办和按门店导出，再开放平台审核、客服及店员端异常受限修复。金额代办在授权条件满足时沿原单复用补收或退款，原账本与实际经办保留。每批联验跨端回写、敏感导出权限及中断时的业务降级。 [阶段 05 页面和权限](05-platform-web-admin.md)
3. **独立域名、灰度及回退。** 完成平台 Web 域名、适用备案和 TLS，按平台权限配置独立会话、入口和告警。先在预发验证增量迁移、账号停用、导出与审计，再限量开放给平台人员。验收包括关闭平台 Web 或审核接口后的客户端与店员端回归。平台依赖的前台能力在对应平台动作与回写通过后单独开放。 [平台发布顺序](05-platform-web-admin.md) · [部署恢复](11-operations-and-recovery.md)

## 7. 接口分批附录

阶段 08 OpenAPI 0.3.0 共 **144 个操作**，契约标签为 **A1_CORE 103、A2_ENABLER 32、A_DEPENDENT 9**。下表按交付里程碑归档，每个操作只列一次；A2 的门店、项目或券模板能力可作为本批功能的先决工作，能力开放仍按契约 `x-release-gate` 判定。M5～M7 是验收、发布和后置平台动作，平台新增接口另行登记。

交付分布为 **M1 23 项、M2 61 项、M3 51 项、M4 9 项**。

| 里程碑 | 工作组 | 操作数 | OpenAPI 操作标识 |
|---|---|---:|---|
| M1 | 首链 K2～K4 | 23 | `exchangeWeChat`、`verifyWeChatPhone`、`getSessionContext`、`listPublicStores`、`getPublicStore`、`listPublicAppointmentServices`、`listOwnedPets`、`createOwnedPet`、`createAppointment`、`getOwnAppointment`、`listStaffAppointments`、`getStaffAppointment`、`confirmAppointment`、`convertAppointment`、`getStaffService`、`startService`、`completeService`、`getStaffOrder`、`getStaffSettlement`、`recordInitialPayment`、`getOwnService`、`listOwnOrders`、`getOwnOrder` |
| M2 | 认证与任职 | 11 | `confirmWeChatRebind`、`logoutSession`、`previewStaffInvitation`、`acceptStaffInvitation`、`registerOwnerStore`、`createStaffInvitation`、`listStoreStaff`、`disableStaff`、`restoreStaff`、`removeStaff`、`changeOwnDisplayName` |
| M2 | 门店与档案 | 14 | `getPublicBusinessHours`、`getBusinessSettings`、`replaceBusinessSettings`、`listStoreServiceItems`、`createServiceItem`、`updateServiceItem`、`disableServiceItem`、`restoreServiceItem`、`editOwnedPet`、`listStoreCustomers`、`createLocalCustomer`、`getLocalCustomer`、`createLocalPet`、`getStaffWorkbench` |
| M2 | 预约 | 10 | `listOwnAppointments`、`rejectAppointment`、`cancelCustomerAppointment`、`proposeCustomerReschedule`、`decideCustomerReschedule`、`cancelStaffAppointment`、`proposeStaffReschedule`、`decideStaffReschedule`、`matchQuickOrderAppointment`、`markAppointmentNoShow` |
| M2 | 洗美与护理 | 8 | `listStaffServices`、`createQuickServiceOrder`、`addCareToWash`、`editServiceResult`、`cancelService`、`interruptService`、`reopenService`、`acknowledgeOwnService` |
| M2 | 寄养 | 10 | `listStaffBoarding`、`getStaffBoarding`、`createBoardingOrder`、`correctBoardingRate`、`recordBoardingCare`、`editBoardingCare`、`confirmBoardingCheckout`、`correctBoardingCheckoutTimes`、`listOwnBoardings`、`getOwnBoarding` |
| M2 | 订单查询、金额及挂单 | 6 | `listStaffOrders`、`listStaffHolds`、`adjustSettlementReceivable`、`holdSettlement`、`releaseSettlementHold`、`recordHoldContact` |
| M2 | 站内消息 | 2 | `listOwnMessages`、`readOwnMessage` |
| M3 | 原单资金与业绩 | 11 | `confirmWaiver`、`recordSupplement`、`createRefundRequest`、`getCurrentRefundRequest`、`editRefundRequest`、`confirmConsumptionRefund`、`changeOrderAttribution`、`getOwnPerformance`、`getStorePerformance`、`closeRefundRequest`、`listOwnPerformanceOrders` |
| M3 | 钱包与券 | 16 | `getOwnWallet`、`listOwnCoupons`、`getStaffWallet`、`listRecharges`、`recordRecharge`、`recordRechargeRefund`、`listGrantableTemplates`、`createCouponTemplate`、`updateCouponTemplate`、`listStaffCustomerCoupons`、`grantCustomerCoupons`、`removeUnusedCoupons`、`listSettlementCoupons`、`lockSettlementCoupon`、`releaseSettlementCoupon`、`listOwnWalletLedger` |
| M3 | 商品与库存 | 24 | `listPublicProducts`、`getPublicProduct`、`getCart`、`replaceCart`、`submitProductRequest`、`submitBoardingSnackRequest`、`createCounterProductOrder`、`confirmProductOrder`、`editRequestedProductItems`、`cancelUnsettledProductOrder`、`recordActualProductReturn`、`listStaffProducts`、`createStoreProduct`、`updateStoreProduct`、`deleteUnusedProduct`、`listStoreProductCategories`、`createStoreProductCategory`、`editStoreProductCategory`、`removeStoreProductCategory`、`adjustInventory`、`listStockIntakes`、`startStockIntake`、`getStockIntake`、`postStockIntake` |
| M4 | 真实收款证据与超时补记 | 2 | `createExternalCollectionEvidence`、`recoverExpiredProductSale` |
| M4 | 邀请码 | 2 | `createInviteCode`、`redeemInviteCode` |
| M4 | 私有媒体 | 3 | `createMediaUploadIntent`、`completeMediaUpload`、`getAuthorizedMediaDownload` |
| M4 | 洗护 AI 报告 | 2 | `getOwnWashAiReport`、`startOwnWashAiReport` |

## 8. 开工前登记

DEC-EXEC-01 待登记正式开发授权、实际分支和交付责任；DEC-EXEC-02 待登记联调与部署环境、测试／正式 AppID 及账号配置责任。当前验收证据限于阶段 11 SQL、AppID 合成门禁和阶段 08 契约检查。沿用下列已可执行命令，应用和双端的实际构建命令随 K1 交付登记。

```powershell
python -B tests/verify_contract.py --standards --v001 backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql
python -B tests/verify_release_guard.py
```

[执行标准](execution/deepseek-execution-standard.md) · [阶段 11 复验命令和结果](11-runtime-verification.md)
