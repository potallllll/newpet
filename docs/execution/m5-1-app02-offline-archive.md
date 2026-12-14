# M5.1 / APP-02：已有证据的离线脱敏归档

这个命令只整理手头已经脱敏的隔离环境日志、或人工写的小型合成记录。不启动应用／测试环境、不发业务请求、不读或变更数据库、不修改在线日志。它不修 503，不补跑 M5.1，也不改变 APP-02 未签收的状态。

## 两种输入，可单独或合用

- **`--events`** 接收本机 UTF-8 `.ndjson` 或 `.jsonl` 文件。每行一个经审查的最小对象。不要传 HTTP 原文、应用日志、预约内容、客户／门店标识、原幂等键。
  - 响应：`kind:"response"`、`request_id`、`http_status`，可选 `at_utc`、`operation_ref`。
  - 事务：`kind:"transaction"`、`request_id`、`outcome`，可选 `at_utc`。结局只认已归档的实际终态：`committed`、`rolled_back`、`unknown`。没有可归因的提交／回滚证据就留 `unknown`，不要从 2xx、5xx 或 SQLState 推断。
- **`--classifications`** 接收本机 UTF-8 `.txt` 或 `.log` 文件，其中每行都必须是已经脱敏、且人工确认属于同一归档范围的 `ProblemAdvice` 分类消息体（`Dependency unavailable: request_id=…, status=503, …`），不含日志前缀、堆栈、明文 SQL 或自由文本。只支持源码定义的形式；标识确实没有时可写 `request_id=none`。该消息提供的是错误分类，不是 HTTP 响应或事务终态。

响应和事务的 `request_id` 是同一请求线上使用的 UUIDv4，或在进入工具之前经一致映射的临时 UUIDv4。缺少时可置 `null`，不能根据相近时间猜一个。可选 `at_utc` 用形如 `2026-01-01T00:00:00Z` 的 UTC 时间，只能填原先确实留存的时间。可选 `operation_ref` 只接受已证实属于同一业务操作的临时 UUIDv4。它只把先后尝试归在一组，**不能**替代请求号连接响应、诊断或事务；不要填原幂等键或它的哈希。输入逐行白名单校验，单文件至多 2 MiB、10,000 条记录、单行 4,096 字符。来源声明是使用者确认，不是自动脱敏或授权。

在仓库根目录用 Python 3.11+：

```text
python -B scripts/archive_app02_attempts.py --source synthetic --events example.ndjson --classifications example.txt
```

合成样例可参考 `tests/test_app02_offline_archive.py` 中的纯文本记录。已有脱敏材料使用 `--source sanitized`。输出到标准输出；格式错误时返回 2，不把坏行原文或私密字段写回，也不导出任何部分结果。

## 怎么读结果

| 字段 | 含义 |
|---|---|
| `attempt` / `operation` | 每次生成报告的新别名；一次 HTTP 对应一个尝试。同一操作的多次尝试只共享操作别名，不共享请求状态或事务结果。 |
| `http_status` / `response_at_utc` | 仅按该请求的实际响应记录得出。缺失／冲突保留 `null`，不靠诊断行补成 503。 |
| `dependency` | 同请求的分类（白名单异常类、SQLState 与厂商码）；未留存、分类矛盾、未知类别，或分类和已知非 503 响应不一致时保留 `null`。 |
| `transaction_outcome` / `transaction_at_utc` | 来自归档明确的事务终态；缺失或冲突是 `unknown` / `null`。 |
| `notes` / `unlinked_records` | 说明不能安全关联的原因；没有请求号的记录只计数。多份互斥的响应时间、状态或业务操作归属会让该请求的全部跨来源归因失效。 |

不要跨环境拼接记录，不要把本工具用于原始生产日志。输出没有源请求号、原操作标识或原始日志，只保留归档需要的字段；审阅并去掉不适合交接的业务时间或明细后再共享。

[#49 的已有脱敏汇总](https://github.com/potallllll/newpet/blob/df485ab231b15aab383e8199870f4efe5cca5a01/tests/m5_1_v10/evidence.json#L226-L295) 缺少失败请求与锁分类／事务终态的一一对应。旧汇总并不是上述逐请求格式，不能拿它反推根因。这次自动化覆盖的是离线解析与安全降级，APP-02 的后端异常仍未定位。
