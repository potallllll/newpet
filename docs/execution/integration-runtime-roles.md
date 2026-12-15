# 同一 JAR 的联调 API / Worker 角色

范围：[架构 §2](../11-technical-architecture-and-runtime.md) 与[运行恢复手册](../11-operations-and-recovery.md)规定的进程边界。本文是隔离候选的配置与复测说明，不是部署许可。**未核准目标、独立迁移、可写范围和回退条件时，两个进程都保持停止。**

## 角色选择

只使用复核过的同一提交、同一 JAR 摘要。入口 `com.newpet.NewPetApplication` 在选择 Spring 上下文前读取以下两个进程环境变量。它们不能用命令行代替。

| NEWPET_TEST_ROLE | NEWPET_TEST_WORKER_ENABLED | 入口行为 |
|---|---|---|
| `integration-api` | `false` | Servlet API，仅绑定 127.0.0.1。保留业务 Bean、原调用及事务，包括预约按页关闭；不启用定时任务。 |
| `integration-worker` | `true` | 必须单独批准后才可配置。非 Web 上下文，不扫描 API 入口或 `com.newpet.web`；启用现有后台调度，任务可写库。 |
| 两项均未提供 | 两项均未提供 | 保留原有非联调单进程路径，可能包含本地迁移和调度；**不能用于联调部署**。保留 C2 既有 `local` 关闭态用例。 |

不完整组合、未知角色、联调 profile 缺角色、启动参数覆盖角色或 Web 模式，均拒绝启动。没有内置迁移角色。不要直接运行没有受控环境变量的裸 JAR。

## 联调前置条件

1. 由部署侧独立核对测试目标白名单、环境隔离、私网与出站限制、证书、运行身份、回退点及当前提交。禁用未经复核的启动参数和附加配置。目标核验不能由 DNS 命名、凭据非空或健康检查替代。
2. 使用独立、唯一、具备必要 DDL 权限的外部 Flyway 作业；API 和 Worker 账号不授 DDL。对同一提交的 `backend/src/main/resources/db/migration/` 核对 V001、V002、V003 的文件和顺序，先核备份/回退条件，再依批准执行，复验历史、校验和、结构及约束。部署侧必须持有匹配目标与版本的验证回执后才放行。校验失败、缺回执或版本变化即停，不用应用启动来补迁移。见[迁移手册](../11-v002-migration-runbook.md)。本次未提供或运行迁移作业。
3. 两个角色共同要求 `SPRING_PROFILES_ACTIVE=integration`（仅此一个）、`NEWPET_AUTH_ENVIRONMENT=integration`、`NEWPET_MOCK_AUTH_ENABLED=false`、`SPRING_FLYWAY_ENABLED=false`、`SPRING_SQL_INIT_MODE=never`。前置校验在上下文刷新前执行，原合成认证防护继续有效。
4. 审核并注入 `NEWPET_DB_URL`、`NEWPET_DB_USER`、`NEWPET_DB_PASSWORD`。URL 形如 `jdbc:mysql://<测试域名>:<端口>/<库>?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&sslMode=VERIFY_IDENTITY`。禁用开发库名、开发账号和 root。Redis 使用 `NEWPET_REDIS_HOST`、`NEWPET_REDIS_PORT`、`SPRING_DATA_REDIS_USERNAME`、`SPRING_DATA_REDIS_PASSWORD` 和 `SPRING_DATA_REDIS_SSL_ENABLED=true`。所有端口及有效目标由部署侧核实。不能回退到本机开发资源。
5. 分环境注入 `NEWPET_AUTH_KEY` 和 `NEWPET_SESSION_EPOCH`（标准 Base64，分别 32 / 16 字节）；同一联调环境对齐会话纪元。API 使用 `NEWPET_BIND_ADDRESS=127.0.0.1` 及核准的 `NEWPET_BACKEND_PORT`，测试微信受众与密钥另行按授权映射验证。不要向 Worker 分发无关的外部服务密钥。不要在 Git、日志或审核包内保存任何真实值。

默认 Worker 注册 6 个方法：预约过期、登录挑战清理、员工重放秘密清理、站内消息投影、过期租约回收、商品预占过期。保持现有业务条件，不启用本机专属券扫描；投影不等于向微信发消息。API 不调度不代表 API 只读。恢复时若 G12 仍未通过，不能将此处的角色或普通 GET 当成恢复读取许可。

## 离线复测

在仓库根目录、Java 21 与已准备的本地依赖缓存下：

```text
mvn -o -B -ntp -f backend/pom.xml "-Dtest=IntegrationRoleTest,SyntheticAuthGuardTest" test
python -B tests/verify_g12_11_post_restore_review.py --self-test
```

测试走实际启动配置、组件扫描和 Bean 注册；仅用模拟 Servlet 上下文、调度器、数据库和 Redis 工厂。断言 API 没有调度注册器，Worker 没有 Web 组件且只登记预期方法，两个角色均无 Flyway 或 SQL 脚本初始化器。没有执行任务、监听端口、连接真实库或调用外部服务；不替代迁移回执、实际网络隔离、真机业务、备份恢复或上线验收。
