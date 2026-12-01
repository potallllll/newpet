# K4 原单记账与 K5 首链复验

本批以 K3 合并提交 `a7e976d` 为基线。门店登记已经在线下收取的款项。双端从原预约、服务与订单查看同一次消费。平台 Web 可以关闭。

| 入口 | 操作与可见范围 |
| --- | --- |
| 店员 · 已完成服务 → 查看原单与收款 | `getStaffOrder` 与 `getStaffSettlement` 按当前有效任职、门店、原单和结算 ID 取数。整单所有服务完成后，显示只读应收、实际登记金额、实际渠道与收款时间。 |
| 店员 · 登记已收款 | `recordInitialPayment` 从锁定的原单取顾客，校验订单金额版本、当前应收和实收合计。线下渠道须填实际发生时间，服务端另记确认时间。实际经办人和原业绩归属人分别保留。 |
| 顾客 · 我的订单／服务原单 | `listOwnOrders`、`getOwnOrder` 与 `getOwnService` 读取本人在当前店的绑定关系。列表按单据生成时间与 ID 倒序，游标绑定本人、门店和业务筛选。查看服务时可以直接打开对应原单。顾客响应按契约投影金额和项目。 |

记账在同一事务内更新原结算、原单金额版本，写入初始付款、渠道拆分、审计、幂等回执和 Outbox 业务事件。V001 的 `uq_initial_per_settlement` 保护每个结算范围，付款与各拆分使用原单的同一 `customer_scope_id`。相同请求重试返回原回执。端上遇到收款响应丢失会重查原结算。

### 本批范围

M1 页面登记一笔实际线下渠道，支持现金、微信线下收款、支付宝线下收款和其他线下渠道。接口也可登记同笔记账中的两种不同线下渠道。寄养分批、商品出库、钱包扣款、券核销和实际凭证分摊按 M2～M4 的顺序接入，相关操作在依赖就绪前返回错误。首结成功前后应收金额一致。 [首批路线图](../12-a1-core-monorepo-kickoff.md)

### K5 本地验收用例

| 编号 | 核对内容 |
| --- | --- |
| A1-E2E-01 | 合成微信身份及手机号验证后，顾客为本人宠物提交预约。同键重试只建一笔，店员从本店预约列表找到它。 |
| A1-E2E-02 | 门店确认后从原预约转单。K3 并发转单探针校验唯一订单，K4 从店员订单接口读回同一张单。 |
| A1-E2E-03 | 洗美检查缺项返回 422。完整检查后开工，顾客订单显示进行中。K3 还复验异常和主人决定。 |
| A1-E2E-04 | 无图完成，顾客可读原服务结果。此时原单应收 80.00 元、实收 0.00 元。 |
| A1-E2E-05 | 用 70.00 元断言 80.00 元返回 409。实收拆分不符返回 422。员工停用或 Outbox 写入失败，核对库内资金、版本、审计及回执。两次并发首结仅一笔成功，重放回原付款。另测多宠单全部完成后按两种实际线下渠道登记。 |
| A1-E2E-06 | 顾客冷启动从订单列表和服务打开同一原单，店员重查一致。他人或其他门店访问原单、错配的结算父对象均受限。顾客详情按 OpenAPI 封闭字段表验证。 |

### 复验命令

在仓库根目录运行，使用 JDK 21、Node.js 22、Docker Compose、Python 和 `tests/requirements-contract.txt` 的依赖。

```powershell
Push-Location backend
.\mvnw.cmd -B -ntp clean verify
Pop-Location
npm ci
npm run build:miniapps
python -B tests/verify_contract.py --standards --v001 backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql
python -B tests/verify_k2.py
python -B tests/verify_k3.py
python -B tests/verify_k4.py
python -B tests/verify_release_guard.py
```

三个集成探针分别启动独立的 MySQL 8.0.46、Redis 7.4.11、Flyway 和后端 JAR。K4 日志列出服务端请求 ID、原单关联、实际收款时间、登记时间、原业绩归属及经办身份。页面探针运行双端 Vue 页面逻辑，由本地桥接调用真实 API，并在付款提交成功后丢弃响应，验证重新进入原单的结果。真实微信双端授权、合法域名下的真机联调及门店试点对账须在相应环境签收。
