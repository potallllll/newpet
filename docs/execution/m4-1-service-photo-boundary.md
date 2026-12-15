# M4.1｜A_MEDIA 服务照片接口边界（隔离候选）

**结论：可复核代码和隔离证据，不能启用正式私有媒体。** 本候选只实现三条已有契约的请求解析、授权判定和回包边界。没有 Spring 运行时控制器、真实媒体授权适配器、数据库读写、对象存储客户端或签名实现；普通运行与 integration 运行均不新增路由。不是把 3 个接口计为正式交付。依据 [OpenAPI](../../contracts/openapi.batch-a.json)、[授权矩阵](../../contracts/authorization-matrix.csv)、[HTTP 与鉴权规则](../08-api-and-authorization.md) 和[运行架构 §5](../11-technical-architecture-and-runtime.md)。

| 已冻结接口 | 本轮范围（仅隔离） |
|---|---|
| `POST /media/upload-intents` | 精确三个字段 `media_purpose`／`mime_type`／`size_bytes`；必填键，拒绝重复键、未知字段、显式 null、非整数和越界。其他用途先按冻结契约验证，再返回不可用。仅服务照片允许当前本店有效店员或老板申请；作用域从当前会话，不取客户端声称的 AppID、店或原单。可信适配器须保留十分钟原窗口、同键同一原意图；改变输入为幂等冲突，不把签名地址放进通用幂等记录或审计。声明合法只说明可进入本次隔离草稿，不表示已经或必然可确认。 |
| `POST /media/{media_id}/complete` | 无请求体（包含 `null`、`{}` 或只有空白也拒绝），必须有键。原发起人、任职、店、用途和真实 AppID 同时匹配；不存在、异人／店／端、撤销均同形 404。待验证意图恰到窗口截止不能首次确认；已成功的同键动作仍须重验当前资格，只返回原 `acknowledged`，不重验新对象或再写。已通过归属但不满足首发格式/大小的请求，返回 `422 BUSINESS_RULE_VIOLATION`，不调用完成端口。当前候选只检查可信核验回执形状，不处理真实图片。 |
| `GET /media/{media_id}/download` | 只返回 `download_url`、`expires_at`。需同时匹配首发兼容的已验证不可变版本、当前活动挂接、本店原服务和原槽位引用。店员只看当前任职同店。顾客还须是原单当前绑定的本人及该店宠物主人；处理中和完成可按原视图查看，重新处理中仅前照，中止、取消和未开始对顾客不发链接。与真实不存在同一 404 形状。有效期不超过 60 秒及当前会话窗口；只接受预先信任的 HTTPS 网关源，不接受其他主机、端口或对象地址。 |

## 首发候选与通用声明分开

- [OpenAPI 的 MediaIntentInput](../../contracts/openapi.batch-a.json) 允许 JPEG、PNG、WebP，大小 1..2147483647 字节（门头、证照有既定限制）；不改变这个协议或任何其他用途。格式或形状不合协议仍为 `400 INVALID_REQUEST`。
- [B09-12 隔离证据](m4-1-private-photo-stage-b-virtual-verification.md) 的 WebP 仅进入隔离草稿，不通过确认、挂接或读取。[当前顾客授权读取器](../../apps/customer-miniapp/src/pages/index/authorized-service-photo-reader.ts) 只接 JPEG（至少 3 字节）和 PNG（至少 8 字节），两者上限 10 MiB。当前 **service_photo** 隔离候选在调用确认端口前、核对确认回执时、读回授权前，应用同一兼容区间；这不是新增的全局图片规格，也未决定正式接入的更低上限。
- 当前没有挂接写入。即使测试来源声称存在已验证并挂接的 WebP 或越界尺寸，当前候选也返回与不存在相同的 `404 NOT_FOUND`，不进入链接签发。合法格式、尺寸仍不能代替真实解码、扫描、版本和原单归属。

## 代码与验收边界

- `MediaRoutes` 不是组件，测试用的薄控制器显式注册，甚至不由测试类路径组件扫描自动注册。所有入口沿用 `Sessions.require(..., NO_RENEWAL)`、`RequestIdFilter`、`ProblemAdvice`；成功和错误都带 `Cache-Control: no-store` 及相关请求编号。AppID 只能由真实会话/应用登记事实确定；只向端口传内部会话摘要，不传原凭证。
- `MediaIntentInput` 使用本入口独立且有界的 JSON 读取，保持真实数学整数含义（例如 `1e1` 与 `10` 一致）。Http 请求体上限 4 KiB 仅限这三项元数据，不是图片上限。严格保留门头 JPEG/PNG 3 MiB、证照 JPEG/PNG 10 MiB 的冻结输入约束，但它们未开放。媒体引用保持冻结的字符串形状；本次只查 V002 的规范十进制 ID，不把其他形式归一到现有资源。
- `ServicePhotoAccess` 只组织授权，`ServicePhotoCapability` 定义可信端口。真实实现必须按 [V002](../../backend/src/main/resources/db/migration/V002__newpet_batch_a_runtime_foundations.sql) 的归属及 [ServiceRecords](../../backend/src/main/java/com/newpet/service/ServiceRecords.java) 原服务视图重验，不可拿前端素材 ID、状态描述或缓存在本地的授权作为事实。对象许可必须重新检查当前会话和活动挂接；未来还要在**实际读取字节时**再次检查同一不可变版本。撤权不意味着已交付字节或截图可远程清除。
- 窄测试使用真正的 Spring MVC 主流程、既有 Sessions 判定和通用错误响应，数据库行和时钟用内存夹具。没有监听端口；夹具地址均为不可用的 `.invalid`，没有上传、签发、读图或网络出站。构建不打包测试控制器和夹具。可复跑（JDK 21、Maven 预热缓存）：

```sh
cd backend
./mvnw -o -B -ntp -Dtest=MediaBoundaryTest,ProblemAdviceTest,SyntheticAuthGuardTest clean verify
```

## 仍需补齐，不是只差真机

1. **权威端口及真实联调准入：** 真实会话 AppID/失效和同店归属查询、数据库事务与短锁顺序、有限额的对象接入、可信的扫描和解码、大小与版本绑定、并发和持久幂等重放、独立网关配置/授权策略及限频。它们必须独立复核，不能以测试事实或普通审计快照实现。真实恢复后和替图撤权还须满足 [G12-06](../11-stage12-admission.md)。
2. **受保护网关及客户端：** 地址只由实际授权创建，网关再验原会话、用途、当前活动挂接和精确版本。需要确立真实合法域名、临时文件与撤权处理、前后端使用方式。不得从冻结的下载回包反推出缓存权限、扩展相册或正式字节回执。
3. **其他用途和发布：** 寄养、宠物档案、商品、入库、门头、证照等均未启用；对应业务的不同资格、父对象、敏感材料控制不从服务照片推定。契约、迁移、会话代码、配置、双端、CI 保持不变。本候选没有正式注册或真实设备验证，不能替代系统验收或部署批准。
