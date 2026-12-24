# K0～K1 单仓本地开发

> 历史基线记录：本文描述旧双应用时期的操作与证据，不作为当前单 AppID 构建、配置、验收或微信提审指令。当前以[统一小程序运行与发布手册](unified-app-runbook.md)为准；旧制品仅供追溯。

需求基线为 `86942bf8fb665475e279b50db7d7e8d17d5cfa3d`，开工分支为 `codex/a1-core-init`。本批授权覆盖本地骨架和合成数据。真实微信 AppID、联调环境、部署与交付负责人继续按 DEC-EXEC-01／02 登记。 [冻结记录](../13-v1-document-freeze.md) · [开工计划](../12-a1-core-monorepo-kickoff.md)

## 环境与启动

- JDK 21，Maven 由 Wrapper 锁定为 3.9.16，Spring Boot 3.5.16。前端使用 Node.js 22，两个工作区共用一份 npm 锁文件。
- 安装 Docker Engine 与 Compose v2，从 `infra/.env.dev.example` 复制出 `infra/.env.dev`。填入两个独立的本地数据库口令，该文件由 Git 忽略。应用用户和库名均为 `newpet_dev`。
- 从仓库根目录启动依赖。默认 MySQL 只绑定本机 13306，Redis 只绑定本机 16379。MySQL 使用 UTC 和 ROW binlog。端口有冲突时换本地端口；修改 MySQL 端口时同步应用的 `NEWPET_DB_URL` 并保留 UTC JDBC 参数。

```powershell
docker compose --env-file infra/.env.dev -f infra/docker-compose.dev.yml up -d --wait
```

在后端进程环境中设置 `NEWPET_DB_PASSWORD`，值与 Compose 一致。以下命令在前台保持后端运行。

```powershell
$env:SPRING_PROFILES_ACTIVE = 'local'
$env:NEWPET_AUTH_ENVIRONMENT = 'local'
$env:NEWPET_MOCK_AUTH_ENABLED = 'true'
Push-Location backend
.\mvnw.cmd -B verify
java -jar target/newpet-backend-0.1.0-SNAPSHOT.jar
Pop-Location
```

Flyway 在应用启动时按原顺序应用 V001、V002。可访问 `GET /actuator/health`、`GET /actuator/health/liveness` 和 `GET /actuator/health/readiness`；就绪检查包括 MySQL 和 Redis。RFC 9457 响应使用 `application/problem+json`，通过 `request_id` 与响应头 `X-Request-ID` 关联。合成认证默认关闭，同时满足独占 `local` profile 和本地环境才可启用。该实现只解析本地种子身份，供 K2 接续认证流程。

## 种子与小程序编译

在另一个终端从仓库根目录执行。先启动后端完成迁移，再跑种子脚本。脚本在一个事务中写固定本地数据，两次执行得到同一批记录。如已有数据与合成标识冲突，脚本回滚并退出。使用本机 MySQL 做独立回归时可传 `--mysql-client`；目标仍为 loopback 上的 `newpet_dev`，凭据从环境读取。

```powershell
$env:NEWPET_AUTH_ENVIRONMENT = 'local'
python -B scripts/seed_local.py
python -B scripts/seed_local.py
npm ci
npm run build:miniapps
```

编译先从已登记 OpenAPI 生成共享 TypeScript 类型并检查双端类型引用，再各自输出到 `apps/<端>/dist/build/mp-weixin/`。开发产物分别使用 `YOUR_CUSTOMER_APPID` 和 `YOUR_STAFF_APPID`。平台 Web 目录按 M7 预留。

## 验证命令

在仓库根目录安装 `tests/requirements-contract.txt` 的依赖后可复跑。

```powershell
python -B tests/verify_contract.py --standards --v001 backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql
python -B tests/verify_release_guard.py
```

## 本轮评审证据

| 项目 | 实测结果 |
|---|---|
| 后端打包 | JDK 21.0.13.1，`backend/mvnw.cmd -B -ntp clean verify` 成功，4 个测试通过。以生产 profile 启动并强制开启合成认证时，JAR 拒绝启动。 |
| 空库与就绪 | MySQL 8.0.46 以 UTC、ROW binlog 在空库运行，Flyway 历史为 `001=success`、`002=success`，JAR 中两个 SQL 文件与冻结版本字节一致。Redis 7.4.11 回应 PING，三个实际健康端点响应 200 / UP。 |
| 错误响应 | 未登记路由实际返回 404、`application/problem+json`、`Cache-Control: no-store`，响应体字段与契约一致，`request_id` 与响应头相同。 |
| 种子 | 使用 `scripts/seed_local.py --mysql-client <本机客户端>` 连续执行两次。双端 AppID、一家门店、一名有效老板、两个项目、一个顾客和一只宠物的计数及原创建时间保持一致。非本地模式在连接前拒绝。 |
| 小程序 | Node.js 22.23.5 下 `npm ci` 和 `npm run build:miniapps` 成功，检查两个原生微信产物的独立占位 AppID 及生成的 TypeScript 类型。 |
| 契约与 AppID 门禁 | `verify_contract.py` 校验 OpenAPI、固定 V001 和 308 个契约样例通过；`verify_release_guard.py` 的 19 项通过。 |
| Docker Compose | Docker Engine 29.10.1（Linux）／Compose 5.8.1 实测。`config --quiet` 通过，隔离项目的 MySQL 8.0.46 和 Redis 7.4.11 容器均为 `healthy`。宿主机运行 JAR，连接容器中的空库并成功应用 V001、V002。核对 MySQL 为 UTC、ROW binlog 已启用，Redis 返回 `PONG`，三个实际健康端点返回 `200 / UP`，不存在的路由返回 RFC 9457 `404`。通过默认 Compose 路径连续运行 `python scripts/seed_local.py` 两次，记录数和原创建时间均保持一致。 |
| 微信运行 | 双端已完成编译，微信开发者工具及真机运行待验证。 |
