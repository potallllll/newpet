# 需求文档阅读指南

本目录收录 `potallllll/newpet` 的现行正式需求。当前批次和开发准入只读 `REQUIREMENTS-STATUS.md`。

## 1. 对人和 AI 都适用的规则

1. 聊天记录、临时原型、旧 AI 方案、外部参考和其他仓库内容，不自动成为正式需求。
2. 只有 `status: confirmed` 的范围才能作为正式依据；`status: mixed` 必须同时读取 `confirmed_scope`、`pending_scope` 和 `blocked_by`，不得把整份文件视为已确认。
3. 状态字段使用稳定英文枚举：`discussing`、`pending`、`confirmed`、`mixed`、`future`；中文解释见 `REQUIREMENTS-STATUS.md`。
4. 若已确认文档之间出现明确冲突，不得自行推断，必须提出并通过需求变更解决。
5. 需求修改必须记录原规则、新规则和影响范围。
6. 涉及字段命名、API、DTO、事件、缓存 Key、数据映射、数据库字段或跨模块取数时，必须读取 `FIELD-REGISTRY.md`；已经存在同义字段时不得自行创造第二个字段名。

机器读取时还必须检查：`status_scope`、`confirmed_scope`、`pending_scope`、`development_readiness` 和 `blocked_by`。`development_readiness: partial` 表示只允许实现不依赖待决项的范围，不能用页面隐藏、临时默认值或 Mock 绕过阻塞决策。

## 2. 文档职责与优先级

- `REQUIREMENTS-STATUS.md`：当前阶段、完成状态和基线摘要。
- `FIELD-REGISTRY.md`：全项目字段唯一注册表；固定永久注册号、统一逻辑字段名、字段解释、别名映射与禁止混用规则。业务规则仍以所属正式模块为准。
- `00-project-workflow.md`：需求治理、开发流程和全局交互原则。
- `01-project-positioning.md`：产品边界、多租户和跨模块原则。
- `02-roles-and-accounts.md`：角色、账号归属和员工生命周期；§7.1员工列表仅老板读当前在职／停用人员的称呼手机号状态，称呼仅本人修改、老板不可代改；§6.0～6.0.1员工入职邀请12小时且单人使用，无老板撤销；确认页显示门店名称地址及本人认证手机号、必填可改称呼，明确确认后加入，未使用按原截止自动过期，与顾客活动邀请码／佐证卡分开；小程序统一微信登录、手机号认证、按认证号码识别身份及确认换绑见`03g`§3.1，店员端映射见04§3.0.3.4。公开浏览不强制登录，账号主键与微信凭据／手机号码分开，具体绑定与会话数据契约实施前先登记。
- `03-customer-miniapp.md`：当前客户端总纲。
- 结算锁定、原单补收、消费退款及0元免单见`03d`§10～12；充值退款见`03c`§4.3。跨业务混结禁止见04§4.1.1，原洗美内护理加项保留。V1不提供跨店档案／服务历史导入，原FIELD-CSH仅供旧历史兼容。
- 寄养每日照护记录由本店老板／有效员工在店员端留痕修改见04§5.5；食品风险与奖励自提内部备注填错走客服、无门店直接修改见03h§2.4、03f§13.3与03k§8.6，其他业务备注按原规则。
- 消费争议和跨店顾客风险均无自助申诉，异议只提示联系客服，见03h；食品问题由平台直接联系厂家，门店只收知悉通知、不参与核实。积分实物的领取门店停用时自动取消、退回积分并向顾客发送重要通知，不提供改选门店，见03k§8。
- 最终员工业绩金额只读04§3.0.10：实际消费实收减已确认退款的净消费，退款只扣减一次；原收款／退款记录与列表实收含义保留，期间仍按实际收退款日期，不新造业绩账本。
- 消费部分退款分配唯一算法来源为`03c`§5.1：各原渠道分别填金额、钱包先退原剩余本金再赠送，适用全部门店消费订单，`03d`§12与04§4.4.1引用。退款原因必填；结算成功后的原金额、付款拆分和时间不得通过“更正收款”覆盖。
- `03a`～`03g`：预约、宠物、钱包、订单、商品、消息、身份详细规则；其中`03e`同时是门店商品／SKU／库存及商品入库／AI拍照入库的唯一业务来源；两入口当前无会员验证，后期AI会员验证另行接入，§15六项、§15.1双入口（AI填原表单点击生效、无核对页）、库存管理纠错及§15.1.6拍照入库五项、§15.2入库记录及§15.3商品分类／上下架／误建删除及§15.4店员商品管理列表与§15.5精简库存查看／修改／自动留痕及§15.6每商品唯一规格为已定范围（不新增库存变动查询页，原入库记录保留），其余技术契约／未来商业化按mixed读取。
- `03h-customer-risk-feedback.md`：消费争议、门店 / 宠物食品投诉、平台裁决、食品集中反馈、批量审核与跨店风险信息边界。
- `03i-customer-screen-blueprint.md`：当前客户端主产品页面蓝图。
- `03j`～`03m`：上门喂养、平台积分、养宠顾问、激励广告权益详细业务规则。
- `03o-customer-home-banner-ad.md`：首页底部微信 Banner 曝光广告。
- `03p-customer-launch-cover-ad.md`：小程序启动封面广告，支持自定义图片 / 视频 / 微信官方广告。
- `10a-customer-ui-design-system.md`：客户端通用视觉基线。
- `10b-customer-homepage-ui-spec.md`：首页 UI 详细规格。
- `10c-customer-launch-cover-ad-ui-spec.md`：启动封面广告 UI / 调试规格。
- [店员端页面布局与老板菜单排序锁定清单](10d-staff-layout-and-owner-menu-checklist.md)：店员端布局与菜单顺序的唯一 UI 清单，复用10a通用配色、字体与触控底线，业务规则继续读04及对应子模块。
- `04-staff-miniapp.md`：店员端正式需求入口。工作台聚焦当天事项，快捷入口承载四个常用动作，洗美列表归“业务 → 洗美”。服务项目管理与两种快速开单共用洗护／美容／其他三类。门店日常经营和老板设置均在小程序内，网页后台只给平台使用；不做门店侧Web经营后台。店员端必须遵守本批无审批、原因范围、自动审计、结算锁定、充值退款、待办归门店和员工完整手机号可见规则。
- [05 平台 Web 后台](05-platform-web-admin.md)：平台专用后台及页面规格。§5.2 按门店导出，§6 店员端异常直接修复与受限代办，§7 操作权限。账号生命周期、接口及数据契约按元数据收口。
- [08 首批 API 与鉴权契约](08-api-and-authorization.md)：双端核心闭环的 [OpenAPI](../contracts/openapi.batch-a.json)、[授权矩阵](../contracts/authorization-matrix.csv)、[字段追踪](../contracts/field-trace.csv)、[联测用例](08-acceptance-matrix.md)和[已执行验证](08-contract-verification.md)。依赖条件见 08 §9～10。
- [11 技术架构与运行设计](11-technical-architecture-and-runtime.md)：单仓、AppID、身份、会话、媒体与事务。配套 [V001／V002 迁移](11-v002-migration-runbook.md)、[运行恢复](11-operations-and-recovery.md)、[技术准入](11-stage12-admission.md)和[已执行验证](11-runtime-verification.md)。
- [12 V1.0 验收与冻结清单](12-v1-acceptance-and-freeze.md)：冻结范围、首条链路六步验收与证据状态。[单仓开工与上线路线图](12-a1-core-monorepo-kickoff.md)为 M1～M7 工程交付顺序。
- [13 V1.0 文档冻结记录](13-v1-document-freeze.md)：冻结基线、范围、待决事项和冻结后的变更管理。
- `execution/deepseek-execution-standard.md`：AI执行、分批交付和独立验收约束；不新增业务规则，不替代阶段14最终开发总提示词。
- `execution/deepseek-start-prompt.md`：上述标准的可复制启动/整改提示词。
- [PRD 独立审计标准](standards/PRD-INDEPENDENT-AUDIT-STANDARD-V1.0.md)：范围、维度、证据、问题等级及结论。第 13 节提供可复制的只读审计模板。

同一业务范围内，详细子模块解释总纲；页面结构以当前 `03i` 为统一收口，新增详细场景按对应子模块和 UI 规格执行。若出现无法同时满足的冲突，必须停止实现并提出冲突。

当前项目阶段、首批范围、各文件状态例外和待决决策不在本文件重复，统一读取 `REQUIREMENTS-STATUS.md`。

## 3. 模块读取顺序

### 3.1 完整客户端或跨模块任务

完整客户端或跨模块任务至少读取：

1. 根目录 `AGENTS.md`
2. 本文件
3. `REQUIREMENTS-STATUS.md`
4. `03-customer-miniapp.md`
5. `03a`～`03m`、`03o`～`03p`
6. `10a-customer-ui-design-system.md`
7. 任务涉及首页时读取 `10b-customer-homepage-ui-spec.md`
8. 任务涉及小程序启动 / 封面广告时读取 `10c-customer-launch-cover-ad-ui-spec.md`
9. 涉及字段命名、接口数据结构或跨模块数据映射时读取 `FIELD-REGISTRY.md`

### 3.2 单模块或单页面任务

只处理一个明确模块或页面时，至少读取：

1. 根目录 `AGENTS.md`
2. 本文件
3. `REQUIREMENTS-STATUS.md`
4. `03-customer-miniapp.md`
5. `03i-customer-screen-blueprint.md`
6. 与任务直接相关的详细子模块文档
7. 涉及 UI 时读取 `10a-customer-ui-design-system.md`
8. 涉及首页时读取 `10b-customer-homepage-ui-spec.md`
9. 涉及启动 / 封面广告时读取 `10c-customer-launch-cover-ad-ui-spec.md`
10. 涉及字段、接口或数据调取时读取 `FIELD-REGISTRY.md`

凡涉及店员端，另读04。涉及店员布局、菜单或操作动线时，同时读取10d及其引用的10a通用视觉章节。

若单页面行为跨越身份、消息、订单、钱包、广告或其他业务域，必须追加读取对应子模块；不得因采用单模块清单而忽略实际依赖。无法判断依赖范围时，使用完整客户端清单。

其中：

- `03i` 是当前统一页面地图和核心验收矩阵。
- `03o` 是首页底部 Banner 广告，不是顶部品牌 Banner，也不是激励广告。
- `03p` 是启动 / 符合频控的重新进入时、恢复本次业务目标前的封面广告层；不得在普通页面内部导航时反复弹出。
- `FIELD-REGISTRY.md` 只统一字段标识和含义，不可用字段表覆盖原模块的权限、状态迁移或待决规则。

具体业务结论只读取对应正式模块文档，不在本阅读指南复制。

### 3.3 API / 数据 / 数据库 / Codex 字段任务

凡任务涉及 API、DTO、数据库、事件消息、缓存、日志、数据导入导出、跨端字段映射或 Codex 生成数据结构，至少读取：

1. `FIELD-REGISTRY.md`
2. 字段所属的正式业务模块文档
3. `01-project-positioning.md` 与 `02-roles-and-accounts.md`（涉及身份、多租户、权限时）
4. `REQUIREMENTS-STATUS.md`（确认字段所属业务是否仍被 DEC 阻塞）
5. 首批双端接口查阅 [08 契约](08-api-and-authorization.md)及其 OpenAPI、授权矩阵和字段追踪。

若注册表已有同义字段，必须复用原永久注册号和统一逻辑字段名。需要新增字段时，应先更新注册表，再进入实现；禁止直接新增长期使用的 `xxx2`、`new_xxx`、`temp_xxx`、`extra_data` 等临时命名。

## 4. 文件命名约定

- 数字前缀表示阶段，例如 `03` 为客户端阶段。
- 字母子编号表示阶段子模块，例如 `03a`、`03b`。
- 文件名使用当前正式产品术语，不继续沿用已废弃旧称。
- 跨阶段公共注册表可使用大写语义名，例如 `FIELD-REGISTRY.md`，不占用阶段编号。

## 5. 暂不放入正式需求目录的内容

除非明确要作为正式资产，否则不放入需求目录：

- 临时 H5 / UI 演示文件
- 聊天导出
- 其他 AI 原始方案
- 未确认 brainstorm
- 无关仓库资料
- 生成过程临时文件

## 6. 需求变更

- 正式模块正文只保留当前规则。用 Git 提交或审查记录说明原规则、新规则和影响范围。
- 页面地图和验收同步 `03i`，业务细节同步对应模块，阶段和待决状态同步 `REQUIREMENTS-STATUS.md`。
- 字段变动同步 `FIELD-REGISTRY.md`，永久号不得复用。
- 提交前核对文档元数据、文件链接、验收 ID、字段规则及退役边界。
