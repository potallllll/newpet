# A2 基线业绩对账：独立 oracle（工程准备）

这个离线工具从一份同店合成账务快照，独立算出员工本人、老板全店和老板按员工三个范围的 1/7/31 日业绩。它不访问数据库、不启动应用、不创建付款/退款记录，不替换现有业绩 SQL，不做真实目标性能测量，不是 M4 适配器。现有两条报表契约不变。

## 执行

```sh
python3 -B scripts/a2_reconcile_postings.py fixture.json authority.json \
  --date-to 2026-01-11 --staff-self 11 --owner-staff 11 > oracle.csv
python3 -B tests/test_a2_reconcile_postings.py
```

Python 3.10+ 及系统 IANA 时区数据，无第三方包。退出 0 只交付 9 条参考值；出错返回 1，在标准错误给出不含 ID/金额/输入路径的 `HOLD`，不输出部分结果。CSV 列为 `role,days,consumption_paid,consumption_refunded,net_consumption,recharge_paid`，可作为同一隔离 fixture 下 A2 目标采样的事前 oracle；不要用被测应用响应或自证生成它。这里不计任何时长，不另设 2–6 天阈值。

## 输入（仅一次性合成账本，无真实客户或门店数据）

`fixture.json` 顶层固定键：`format`（`newpet.a2.baseline-postings.v1`）、`store_id`，以及下列数组。每条记录另带同一 `store_id`；只传列出的字段，所有 ID 是不超过 64 位无符号上限且无前导零的正十进制字符串、金额为两位分字符串、发生时间为 UTC `YYYY-MM-DDTHH:MM:SS.mmmZ`。同店员工别名可区分，保持一致即可，禁止附顾客、请求凭证、原始截图或手机号。应从同一静态账本时点获取必要全量输入；导出操作者必须独立确认店、读一致性和取数范围，脚本不能确认外部导出是否遗漏原本应看见的记录。

| 数组 | 其余严格字段 | 现有来源 |
|---|---|---|
| staff | staff_id | 同店员工名单（含仍被原单引用的历史员工） |
| orders | order_id, order_performance_staff_id（可空） | consumption_order |
| settlements | order_id, settlement_id | order_settlement |
| payments | payment_record_id, order_id, settlement_id, record_kind, total_payment_amount, payment_occurred_at | payment_record，仅已登的原收款头 |
| refunds | refund_record_id, order_id, settlement_id, refund_requested_amount, refunded_at | refund_record，仅已确认消费退款 |
| recharges | recharge_id, staff_id, recharge_paid_amount, occurred_at | wallet_recharge，充值实收本金 |

`authority.json` 顶层固定键：`format`（`newpet.a2.payment-authority.v1`）、`scope`（`synthetic_c1_c2_only`）、`snapshot_sha256`（绑定 fixture **原始字节**）、`payments`。后者由独立的合成支付写入登记生成，每条严格含 `store_id,order_id,settlement_id,payment_record_id,lane`。只有经该登记证明是 C1 原结算或 C2 普通补收才填 `C1` 或 `C2`；必须与导出的一头一条双向精确核对。不要用 `record_kind`、非空 `external_collection_id`、V003 应收或金额/时钟相等来反构登记。未知、M4、未覆盖或错归属都不接受。本输入形式是离线边界，不是新增正式业务字段、有效签章或真实凭证授权；获得 M4 权威链之前不支持其逐项归期。一个同时被两份输入省略的头无法靠本脚本发现，因此仍需独立验证账本及登记完整性。

各期间采用 `Asia/Shanghai` 自然日左闭右开；0.001 秒跨日不会被取整。消费流入/退款按同店原订单当前持久归属，空归属只进全店；充值按 recharge 记录 staff_id 限定，不混入净消费。退款不重写原头，负净额保留。按分整型求和；不存在的天可为零，与证据未闭合后拒绝输出有区别。现有 [report service](../../backend/src/main/java/com/newpet/order/Performance.java)、[HTTP entry](../../backend/src/main/java/com/newpet/web/PerformanceController.java) 与 [OpenAPI](../../contracts/openapi.batch-a.json) 均不变。本次不占迁移号、不改索引或契约，不宣称正式 A2 验收。
