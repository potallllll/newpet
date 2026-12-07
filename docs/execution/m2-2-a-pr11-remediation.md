# M2.2-A PR #11 整改与复验

## 变更范围

评审起点为 `codex/m2-2-a@96fd4fa`，对照 `main@1bfc331`。本轮纳入 Gemini 执行稿、Claude 复核及店员端实际页面复现。

| 项目 | 实现与复验要求 |
| --- | --- |
| 全宠取消 | 按预约、订单、整单结算、服务顺序加锁。最后一只未开工宠物取消后，同事务关闭原预约及原单，递增预约版本，撤回待回应改期并保留审计。部分取消保留原预约。 |
| 已读重试 | 先检查当前归属，再读取幂等回执。首次执行检查服务状态和结果版本。旧请求重试不影响新一轮已读。 |
| 护理草稿与金额 | 切宠或清空详情时清除原草稿与操作原因，慢响应核对服务 ID。改应收后以同单当前结算版本追加护理。原价 50 元、应收改为 45 元、追加 15 元后应分别为 65 元及 60 元。 |
| 挂单与券锁 | 挂单先解除再重开，原挂单及解除历史保留。取消、中止和重开均检查券锁。券业务由 M3 接续。 |
| 无变更回执 | 首次完整回执随幂等记录同事务保存。内部 `idempotency.noop_receipt` 随幂等回执保留，门店经营日志查询仅展示业务审计，排除该内部动作及 `appointment.pet_snapshot`。无变更不推进版本或发送通知。 |
| 门店宠物缺品种 | 开单页直接补原宠物的缺失品种，沿用原宠物 ID。同值重试可读原结果，已有不同值返回冲突。补档、开单和审计同事务。 |
| 多宠结算 | 已完成或中止的宠物按服务记录进入待结算。整单收款仍按整单完工、费用已经明确的规则。 |
| 中止收费 | 中止说明和独立收费原因均选填。中止可暂不填费用，收费须显式确认实际应收。同步 `03d` 和 `04` 的旧措辞。 |

## 契约授权记录

- M2.2-A 开工指令批准 `editServiceResult`、`adjustSettlementReceivable` 两处 `x-miniapp-transport`。
- 随后的两次产品确认分别保留 0 元快捷开单和顾客原单授权 `Link` 响应头。顾客订单 JSON 沿用现行结构。0 元单在 M3 免单确认前显示真实待结算状态。
- PR #11 联合复审后，产品要求按复审结果启动整改并合并，本次据此在 `FastOrderPet` 登记可选 `pet_breed`，沿用 `F-PET-005`。字段不可传显式 `null`、空白或超长文本。
- V001/V002 保持冻结。本轮相对原 PR 除 `FastOrderPet.pet_breed` 外不扩展 OpenAPI。

## 验证入口

通过 `tests/verify_m2_2_a.py` 和 `tests/verify_m2_2_a_clients.cjs` 验证真实 HTTP 与小程序 Vue 页面逻辑。套件使用隔离 MySQL、Redis 和合成微信账号。需另行执行 Maven、双端编译、契约、发布门禁及 K2/K3/K4/M2.1 回归。真实微信登录和媒体上传沿原真机联调计划。

### 本轮实测

| 命令 | 结果 |
| --- | --- |
| 在 backend 执行 `.\mvnw.cmd -B -ntp clean verify` | Java 21 构建及 6 个 Maven 测试通过。 |
| `npm.cmd run build:miniapps` | Node.js 22，OpenAPI 类型生成和双端微信小程序编译通过。 |
| `python -B tests/verify_contract.py --standards --v001 backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql` | 144 个操作、324 个请求与响应样例通过。 |
| `python -B tests/verify_release_guard.py` | 20 项发布门禁通过。 |
| `python -B tests/verify_k2.py`、`verify_k3.py`、`verify_k4.py`、`verify_m2_1.py` | HTTP、数据库及双端页面回归通过。运行时显式选择 Java 21。 |
| `python -B tests/verify_m2_2_a.py` | 14/14 项及新增后端、真实 Vue 页面逻辑回归通过。运行时显式选择 Java 21。 |

店员端同页改价加项回读原价 65.00 元、最终应收 60.00 元、差额 -5.00 元。多宠部分完成时，已完成的宠物进入待结算，另一只仍在服务，提前整单收款返回 409。验证使用本机隔离容器。
