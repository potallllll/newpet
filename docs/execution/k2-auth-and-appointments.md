# K2 身份、冷启动与预约

> 历史基线记录：本文描述旧双应用时期的操作与证据，不作为当前单 AppID 构建、配置、验收或微信提审指令。当前以[统一小程序运行与发布手册](unified-app-runbook.md)为准；旧制品仅供追溯。

本批接续 K1 提交 `7101f347e5f02f1a7f3936af2cf41d7cd5236455`。顾客端提交申请后，老板或当班店员在本店队列里一次确认。顾客再次进入小程序可读取原预约的确认结果。[开工计划](../12-a1-core-monorepo-kickoff.md) · [接口契约](../../contracts/openapi.batch-a.json)

| 链路 | 接口 | 可验收结果 |
|---|---|---|
| 登录与冷启动 | `exchangeWeChat`、`verifyWeChatPhone`、`getSessionContext` | 已有有效绑定直接登录。新微信先验证手机号，号码冲突时返回一次性换绑挑战。两端进入受保护页面前回查会话，按服务端当前身份进入。换绑提交由阶段 08 的独立接口承接。 |
| 公开目录 | `listPublicStores`、`getPublicStore`、`listPublicAppointmentServices` | 只返回已生效门店的公开资料和启用的洗护、美容项目，支持绑定查询范围的游标。 |
| 本人宠物 | `listOwnedPets`、`createOwnedPet` | 宠物归当前账号。头像引用须通过本人、用途和媒体状态校验。 |
| 顾客预约 | `createAppointment`、`getOwnAppointment` | 一个批次可带多只本人宠物，逐宠保存项目分类和价格快照。校验门店营业时段和临时关闭。顾客详情只读本人的原申请。 |
| 门店确认 | `listStaffAppointments`、`getStaffAppointment`、`confirmAppointment` | 按任职限定门店，查待处理、已确认、今日时段或历史记录。联系方式仅在授权详情返回。确认时重新校验营业设置、时间和版本。事实、审计、幂等回执与 Outbox 在同一事务提交。 |

### 本地复验

需要 JDK 21、Node.js 22、Python、Docker Engine 和 Compose。以下命令从仓库根目录运行。测试脚本使用独立的 Compose 项目、空数据卷、合成身份和随机端口，结束后清理本次创建的容器与数据卷。

```powershell
Push-Location backend
.\mvnw.cmd -B -ntp clean verify
Pop-Location
npm ci
npm run build:miniapps
python -m pip install -r tests/requirements-contract.txt
python -B tests/verify_contract.py --standards --v001 backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql
python -B tests/verify_release_guard.py
python -B tests/verify_k2.py
```

- HTTP 探针实际运行 JAR、MySQL 8.0 和 Redis 7，对 13 个操作的成功响应逐一执行 OpenAPI Schema 校验。另验异参同键、拒绝他人宠物、跨店详情及确认、关店时段、多宠批次回滚、双请求确认、原申请重放、到期落库、员工及门店恢复后的旧会话和顾客凭证过期。
- 页面探针执行两个 Vue 页面的真实提交、确认、刷新和冷启动逻辑。测试桥接层代替微信 SDK，HTTP 请求访问上述后端。已确认的预约在顾客端冷启动后读回，网络失败保留凭证并清除旧权限展示，确定失效后清除凭证。
- 后端单测包含微信官方交换、手机号接口的报文适配及 AppID 水印核验，使用模拟的上游响应。测试 AppID 和真实微信端到端验收分别登记。
- 本地合成认证只在独占 `local` profile、`NEWPET_AUTH_ENVIRONMENT=local` 和显式 `NEWPET_MOCK_AUTH_ENABLED=true` 时可用。种子登录使用 `local-customer` 和 `local-owner`。首次顾客关系缺少称呼时使用“顾客 + 认证号码后四位”；遇到本店已有线下同号资料候选，返回 `CUSTOMER_LINK_REQUIRED`。

### 后续性能事项

- 会话空闲续期节流与预约列表批量读取已在 K3 实现，复验命令见 [K3 到店履约](k3-service-lifecycle.md)。
- M5 上线前将微信 access token 缓存迁入 Redis，按 AppID 隔离，并验证多实例并发刷新。

### 微信联调配置

本轮在 Windows、JDK 21、Node.js 22 和 Linux Docker Engine 上实测。后端构建通过 5 个单元测试，13 个 K2 接口均通过 HTTP 响应校验，双端编译成功。冻结契约的 318 个样例和 20 个发布门禁用例均通过。另一次测试构建临时将已登记测试号注入顾客端，检查店员端仍输出自己的占位符。正式受众归属待配置时确定。

- 两个小程序分别通过 `NEWPET_TEST_CUSTOMER_APPID`、`NEWPET_TEST_STAFF_APPID` 注入测试构建，只配置一端时另一端继续使用独立占位符。已提供的测试号登记在开发配置的 `known_test_appids`。发布门禁同时校验该登记与受保护的生产策略。[开发 AppID 配置](../../infra/wechat/development-appids.json)
- 真实联调设置 `NEWPET_AUTH_ENVIRONMENT=integration`，关闭合成认证。后端使用对应的测试 AppID 和仅在服务端注入的 `NEWPET_CUSTOMER_APP_SECRET`、`NEWPET_STAFF_APP_SECRET`。按实际开放平台命名空间在 `auth_wechat_app` 登记启用的受众。生产配置单独使用 `NEWPET_CUSTOMER_APPID`、`NEWPET_STAFF_APPID`。
- 运行环境向后端注入 `NEWPET_AUTH_KEY`（32 字节随机密钥的 Base64）和 `NEWPET_SESSION_EPOCH`（16 字节部署纪元的 Base64）。同环境各实例须一致。仅本地合成模式支持进程级随机默认值。
- 构建时设置 `VITE_NEWPET_API_BASE` 为已登记的 HTTPS 测试域名加 `/api/v1`。开发者工具本地开发版可使用回环地址。真实微信登录、手机号授权及双 AppID 真机冷启动待在有效账号、服务端凭据及域名齐备后验收。
