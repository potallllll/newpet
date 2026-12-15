# 服务端联调候选包：离线构建与复核

**产物是单次测试候选，不是发布许可。** 脚本只从当前已核准的提交取 `backend/`，在临时目录运行 Maven 离线单元测试，输出可执行格式的 Spring Boot JAR 和一份未执行的 API 联调计划。它不启动应用、探测主机、连接业务库、执行迁移、启用 Worker 或上传产物。不要把压缩包当成启动脚本；直接运行裸 JAR 不会自动套用计划，甚至可能进入旧的单进程迁移和调度路径。获准联调后只用第 4 节的专用入口。

## 1. 从已核准提交构建

在隔离的受信构建机和干净 Git 仓库执行。需要 Python 3.11+（仅标准库）、Git、`JAVA_HOME` 指向 JDK 21、PATH 中有与 [Wrapper](../../backend/.mvn/wrapper/maven-wrapper.properties) 对齐的 Maven 3.9.16。提前准备干净且已核实的默认本地 Maven 依赖缓存。使用无生产凭据的专用账号、隔离工作盘和受限网络；Maven 离线参数不是网络沙箱。仅对已审查的项目和构建插件运行。

以 PowerShell 为例，先对照审核记录确认完整提交，一旦合并产生新 SHA，按新提交重新构建、重新登记。目标文件必须在仓库外、尚不存在，父目录可写且支持硬链接（如本地 NTFS）。不要复用旧文件名。

```powershell
$rev = (git rev-parse HEAD).Trim()
$out = Join-Path (Split-Path (Get-Location).Path -Parent) "newpet-server-$rev.zip"
python -B tests/test_server_test_bundle.py -v
if ($LASTEXITCODE -ne 0) { throw '候选工具自检未通过' }
python -B scripts/package_server_test.py --revision $rev pack --output $out
if ($LASTEXITCODE -ne 0) { throw '没有可交接的候选' }
```

- `pack` 校验本地脚本及 HEAD、以 Git 归档取源码；不会复制本机 `target/`、未提交的工作区文件或本机配置。构建时使用空白离线 Maven 配置及受限子进程环境，按提交时间固定构建时间戳，执行 `-o clean verify`；依赖缺失、无认证防护测试报告、测试失败或跳过均应停止。工具不下载运行时，也不自动切回联网构建。
- 成功输出的 JSON 中，单独留存 `source_revision`、`unit_tests`、`server_jar_sha256` 与 `bundle_sha256` 至受控记录。**对同一提交、同一工具链和缓存复打时应比对两次摘要。** 摘要不同先排查，不要拿后一个覆盖前一个。
- ZIP 只含 `server.jar` 和 `server-test-plan.json`。后者列明候选版本、配置和迁移资源的摘要、必要环境变量名、固定的安全选项及未完成的核验；不收集目标值、密钥或测试身份。不要将构建产物、日志、环境导出纳入 Git 变更。

## 2. 接收方核对

在可信脚本对应的同一 Git 提交上执行。`$out` 指向收到的外部 ZIP；`$rev` 必须与独立审核记录相符。**预期摘要应来自可信的独立记录**，不能由待验文件自行提供，也不能先读取待验文件摘要再把它当预期。复核不需要 Maven 或 Java。

```powershell
$expected = Read-Host '输入独立留存的 bundle_sha256（小写十六进制）'
python -B scripts/package_server_test.py --revision $rev verify --bundle $out --sha256 $expected
if ($LASTEXITCODE -ne 0) { throw '拒绝该候选，保留原交付记录' }
```

复核比对外部摘要，复算包内计划、JAR 摘要及 Git 中 `application.yml`、V001–V003 的逐字节一致性，检查启动类、Java 21 关键类、Spring Boot 3.5.16、核心运行依赖、重复条目及额外配置。完整性检查不等于签名、源码与字节码的一一证明、依赖安全扫描或服务存活；需要时在独立机器按同一提交复打。

## 3. 只检查 API 联调输入，不接入真实服务

默认 `verify` 不检查主机配置。仅在获准的隔离环境中，可在同一 `verify` 命令末尾加 `--check-env`，由外部安全渠道注入变量，不把值放进命令、仓库或交接文档。离线回归只使用合成数据和进程替身。检查失败返回非零码；通过只表示 `environment_shape=matched`，不验证有效身份、目标归属、证书、实际启动参数或生效配置。

| 项目 | 输入要求 |
|---|---|
| 启动角色 | `SPRING_PROFILES_ACTIVE` 与 `NEWPET_AUTH_ENVIRONMENT` 均为 `integration`；`NEWPET_TEST_ROLE=integration-api`、`NEWPET_TEST_WORKER_ENABLED=false`、`NEWPET_MOCK_AUTH_ENABLED=false`。不接收 Worker 配置、额外应用开关或 JVM 注入选项。 |
| 监听与数据库 | `NEWPET_BIND_ADDRESS=127.0.0.1`，显式 `NEWPET_BACKEND_PORT`，由同机授权网关终止 TLS。`SPRING_FLYWAY_ENABLED=false`、`SPRING_SQL_INIT_MODE=never`。`NEWPET_DB_URL` 格式固定为 `jdbc:mysql://<多段域名>:<端口>/<库名>?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&sslMode=VERIFY_IDENTITY`；`NEWPET_DB_USER` 和 `NEWPET_DB_PASSWORD` 必填。拒绝 root、默认开发用户和开发库。 |
| Redis | `NEWPET_REDIS_HOST` 使用多段域名，`NEWPET_REDIS_PORT` 显式设置，各端口范围 1–65535。`SPRING_DATA_REDIS_SSL_ENABLED=true`，`SPRING_DATA_REDIS_USERNAME`、`SPRING_DATA_REDIS_PASSWORD` 独立注入。 |
| 认证 | 按 [Secrets](../../backend/src/main/java/com/newpet/auth/Secrets.java) 的 `NEWPET_AUTH_KEY` / `NEWPET_SESSION_EPOCH`，使用标准 Base64 对应的 32 / 16 字节；运行时使用经批准的随机值，不用测试样例。 |
| 微信 | 按 [WeChat](../../backend/src/main/java/com/newpet/auth/WeChat.java) 分别传 `NEWPET_TEST_CUSTOMER_APPID`、`NEWPET_TEST_STAFF_APPID`；对应密钥变量是 `NEWPET_CUSTOMER_APP_SECRET`、`NEWPET_STAFF_APP_SECRET`，没有 `TEST_` 前缀。与双端构建一致，要求两个不同的 `wx` + 16 位小写十六进制，拒绝仓库已登记的合成号。分别核验，不能用格式合法取代受众映射回执。 |

## 4. 受控测试启动入口（默认只核对）

在批准的测试主机，用匹配审查记录的干净 Git 提交和受信的 Python 3.11+、Java 21。以受限测试账号运行；`JAVA_HOME` 指向已核实的本地 JDK 21 安装目录（不使用链接）。仅通过受控渠道给进程注入第 3 节的环境变量，不把配置写在命令行或仓库。UTF-8 的命令输出仅包括版本、摘要和状态。

```powershell
# $rev、$out、$bundleSha、$jarSha 来自彼此匹配的独立审核与打包记录
python -I -B scripts/launch_server_test.py --role integration-api --revision $rev --bundle $out --sha256 $bundleSha --jar-sha256 $jarSha
```

- 默认不执行 Java。将进程角色与单一 `integration` profile、禁用 mock / 内嵌 Flyway / SQL 初始化、固定安全选项、独立 ZIP 和 JAR 摘要、同提交源码及资源比对。缺配置、缺角色代码、额外 Spring/JVM/启动参数、指定输出路径、ZIP 链接或在仓库内读取包，均拒绝。不能用 ZIP 或 CLI 补全缺失的角色环境。
- 只有已独立核准目标白名单、隔离网络、独立迁移回执、回退和允许的写入范围，才由测试负责人显式加 `--launch`。入口使用该账号的系统临时目录（Windows 本地配置目录下的 `Temp`；Linux `/tmp`），只写入刚验证过的临时 JAR，运行结束清理。禁止将临时目录用于长期部署。入口只透传本角色的白名单变量，固定从 JAR 内读取 `application.yml`；不回显 Java 原始输出或异常，以免泄露敏感配置。需保留运行证据时走批准的受控采集。
- Worker 另设同一 JAR 的独立进程，传 `--role integration-worker`，环境设置 `NEWPET_TEST_ROLE=integration-worker` 与 `NEWPET_TEST_WORKER_ENABLED=true`。不传 API 专用的两端 AppID／Secret 或 `NEWPET_BACKEND_PORT`；API 进程仍为 `integration-api` / `false`。其余环境沿用第 3 节。本入口不能执行迁移、也不是生产入口。见[角色核对说明](integration-runtime-roles.md)。
- 不允许把 `checked_only` 或 `process_exited` 当成就绪或部署许可。真实目标、证书、微信映射、先迁移后启动和实际联调仍须另核。如需部署到同机网关，保留 API 的仅本地监听；Worker 无 Web。进程监督器须管理入口与子进程。没有核准即保持停止。

## 5. 仍需独立的目标环境证据

1. [运行架构](../11-technical-architecture-and-runtime.md) 和 [运维恢复](../11-operations-and-recovery.md) 要求独立迁移身份、API / Worker 隔离。仍需验证独立迁移作业回执、同一套测试目标及进程实际配置，不能靠声明变量认定已关闭。未核准目标、独立身份、网络隔离、回退和受控写入范围前，保持停止。
2. 未来批准启动后，私网独立检查 `/actuator/health/liveness`、`/actuator/health/readiness`。后者仅覆盖 `readinessState,db,redis`，不证明密钥、会话纪元、微信配置或业务权限有效。应另留脱敏业务核验回执并与[双端准备清单](m5-3-offline-release-preparation.md)核对。
3. 本工具不开放充值入账、退款、补收、优惠券入账、邀请、私有媒体、AI 或外部消息通道；不以开发开关替代正式准入。包内仍固定 `deployment_authorized=false`，不改变 API、DDL 或发布门禁。
4. `python -B tests/test_launch_server_test.py` 与 `python -B tests/test_server_test_bundle.py` 只用合成 JAR 和进程替身，不执行 Java、不连接服务。
