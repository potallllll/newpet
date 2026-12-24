# M5.3 双端测试工程打包与交接

> 历史基线记录：本文描述旧双应用时期的操作与证据，不作为当前单 AppID 构建、配置、验收或微信提审指令。当前以[统一小程序运行与发布手册](unified-app-runbook.md)为准；旧制品仅供追溯。

**交付的是两个可单独导入的微信原生工程和一份配对清单，不是上传凭证。** 工具只在本地打包、校验；不启动微信、不发请求、不验真机、不碰生产。沿用[双端发布准备清单](m5-3-offline-release-preparation.md)与 G12；现有正式发布门禁不变。

## 1. 先验证构建流程（不需真实配置）

在仓库根目录使用 Git、Python 3.11+、Node 22 与对应 npm；本机须已有锁文件所需依赖的离线缓存。Windows 若有多个 Node，先在当前终端临时选择 22，核对 `node -v`、`npm -v`。使用可信、干净的 Git 提交，**不从未提交的源码或历史 dist 交付**。下例用 PowerShell；父目录须存在、位于仓库外，输出目录必须尚不存在。

```powershell
$dir = Join-Path $env:TEMP ('newpet-pair-' + [guid]::NewGuid())
$record = python -B scripts/miniapp_test_pair.py build --synthetic --directory $dir
if ($LASTEXITCODE -ne 0) { throw '双端构建失败，不交付' }
$record
$digest = ($record | ConvertFrom-Json).pair_sha256
python -B scripts/miniapp_test_pair.py verify --synthetic --directory $dir --sha256 $digest
if ($LASTEXITCODE -ne 0) { throw '双端核验失败，不交付' }
```

- `--synthetic` 只用仓库现有合成 AppID 和不可用的 `.invalid` 地址，用于离线复现，**不能用于真机登录或真实联调**。
- 构建按固定 HEAD 导出输入，在临时目录执行 `npm ci --offline --ignore-scripts --no-audit --no-fund` 和 `npm run build:miniapps`。不沿用本地 `.env`、UNI 输出覆盖或本地业务开关；收款登记、补收登记、退款读写四个本地实验标志均设为 `false`。工具只在配对构建时将无作用域组件的原生绑定 ID 改为按源文件相对路径生成，避免随机目录名改变 JS 与 WXML；普通开发构建不变。若离线缓存缺包，先按项目依赖流程备齐，不会自动联网安装。
- 两端均通过 AppID、项目配置、API 基址字面值、首页及组件依赖、文件类型和摘要检查后，才一并生成 `customer/`、`staff/` 和 `pair.json`。清单只记录模式、提交、两棵文件树的 SHA-256、文件数和入口统计，`release_ready` 始终为 `false`。不直接记录域名或 AppID；**工程本身含这两者**，仅向获准的测试人员私下交付。
- 交接时，构建方通过独立可信渠道保留输出的 `source_commit` 和 `pair_sha256`。接收方检出相同提交，按相同模式用原始摘要执行 `verify`，不能从收到的清单就地重算期望摘要。换一端、改文件、混用提交或改清单必须重新打包、复核。摘要能检查交接完整性，不证明来源真实性，也不能代替签名或正式构建回执。

## 2. 获准连接测试环境后

两条命令都将 `--synthetic` 换成 `--target $target`。`$target` 是仓库外由测试负责人核实的私有 UTF-8 JSON 文件，**只允许**以下字段；禁止加入密钥、会话或真实账号。分别从核准的构建配置注入右列环境变量，不要从包中或该文件反推期望值。

| 私有配置字段 | 要求与独立构建输入 |
|---|---|
| `auth_environment` | 字符串 `integration` |
| `mock_auth_enabled` | 布尔值 `false` |
| `appids.customer`、`appids.staff` | 微信管理方确认的两个不同测试 AppID；对应 `NEWPET_TEST_CUSTOMER_APPID`、`NEWPET_TEST_STAFF_APPID` |
| `api_base` | `VITE_NEWPET_API_BASE`。格式为 HTTPS、小写域名、固定路径 `/api/v1`；不带端口、查询串或末尾斜线 |

交接校验在原始工程上执行。经单独授权后，再复制 `customer/` 和 `staff/` 分别导入微信开发者工具，保留域名校验；不要将 IDE 生成的私有配置反向写进原包。仍需独立核实后台环境与端别映射、微信合法域名及媒体用途、测试账号、登录/权限和双端设备回执。本工具不会联系测试目标或核实其归属、证书、可用性和运行配置，也不会开放业务权限。

## 3. 离线回归

```sh
python -B tests/test_miniapp_test_pair.py
python -B tests/test_m53_offline_entries.py
python -B tests/verify_release_guard.py
node tests/verify_m53_pair_build.cjs
```

最后一项要求 `python` 在 PATH 上可用。它从当前可信提交在两个不同父目录重新构建，检查全部字节摘要一致，并用合成的两只宠物驱动编译后的店员端寄养渲染函数，核对循环组件动态绑定；不代表微信运行时验收。
