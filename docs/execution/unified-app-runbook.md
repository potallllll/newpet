# NewPet 单 AppID｜从开发检出到受控部署

**本分支只是开发候选，不是上线批准。** 架构基线是 7cd5b5b（PR #75），该提交的双小程序配置 ZIP、两个占位构建和旧 SHA 只作历史追溯，不能作为本次发布凭证。已有云机／数据库本轮禁止连接；以下部署段为将来授权后使用。

**2026-12-29 R65 已确认变更：** 先微信登录；自报未占用手机号（无验证码）只建立本微信的独立顾客身份，不能按号码继承历史资料或进入经营身份。原生微信核验、受限无号码状态、离职撤权与真实用户归属门槛保持。此前笼统要求“个人业务必须手机号已验证”的表述，以 [03g §3.1.1](../03g-customer-identity-security.md) 与 [R65 迁移与验收](r65-customer-mobile.md) 为准。

## 1. 工程和角色

一个 workspace `apps/miniapp`、一个原生工程、一个 `project.config.json`。主包 `pages/index/index` 保留预约、服务、寄养、商品、钱包、订单、消息、相册与优惠券模块；`workbench/pages/index/index` 为有效门店身份入口，保留工作台、业务、快捷入口、客户、我的。老板菜单仍在“我的”，普通店员不能调用老板接口。`workbench/pages/entry/index` 为独立的受邀／开店页面，使用顾客凭证，不是工作台。平台 `apps/platform-web` 继续独立，基线仅有占位说明，不得称其为已建成的管理员前端。

普通冷启动和公开浏览留在顾客页。独立微信登录决策（2026-12-27）：已认证手机号的有效现 AppID 绑定保持原完整会话；未绑的新微信签独立可恢复受限会话，可浏览公开目录及本人未绑账号安全页；原生授权取消、主体无权限或核验失败保持该态，必须手机号认证的个人和经营业务仍不可访问。一个 AppID 的短码只向微信交换一次应用身份；登录接口从 customer 上下文开始。已认证人员在“我的”看到服务端返回的有效任职后才可进入工作台。切换 `POST /api/v1/auth/session/switch` 仅接受 `target_context=staff/customer`，不接受用户／店／角色覆盖；同事务锁定当前凭证、实时复核任职、角色、门店和代次、签发目标凭证并撤销原凭证，不延长原会话硬截止。X-Miniapp-Client 只是上下文一致性检查。即便姓名、手机号或跨 AppID OpenID 字符相同，也不能凭此归并旧账号。用户数据主键仍是 platform_user_id。

通知链接只接收登记字段：message_id、可选 store_id 以及操作上下文提示；先从服务端经授权的收件箱查到本条，再按原对象权限跳转，失败不标为已读。工作台链接不能更改当前任职门店。普通二维码只解析批准 API 同一 HTTPS 主机的 /newpet/open 数据字段，不打开外部地址。场景参数和历史卡片必须满足同一字段校验；未识别的值回到安全入口。

历史分享路径 `/pages/index/index?invite_token=<原token>` 在同应用内转入身份页；不登录不显示受保护资料，确认前不创建任职。已分享在另一个 AppID 内的历史微信卡片不能由新工程改写，运营应在合法统一 AppID 内重新生成有效邀请。无需修改 12 小时有效期、一人一次和主动确认规则。失效或冲突按现有服务端提示处理。退出／切换清理页栈和活动凭证；不丢弃原单幂等记录。离职、移除、停店或换绑后不可凭旧经营 token 访问；可以重新完成个人登录继续查看自己的订单。

### 旧账号重新核验：先保留历史，不合并余额

1. 已有选定 AppID 的绑定：按该 AppID 内的 OpenID 定位原 platform_user_id，工作台另验在职关系。历史订单、宠物、钱包和审计继续引用原主键。
2. 只有旧应用绑定：当前应用必须重新取得真实微信登录及手机号证明。只有服务端同一已核实开放平台命名空间内的可信 UnionID 分组同时匹配该原平台账号，才补建统一 AppID 的绑定。仅号码相同、OpenID 碰巧相同、昵称、截图或客户端声明均不足以通过。
3. 缺少可信分组或出现冲突：返回 ACCOUNT_BINDING_CONFLICT，保留两侧原绑定、原任职和余额；不做临时员工号、不移账、不删除旧数据。按原客服核验入口登记**脱敏工单号**，由账号负责人核查微信官方归属记录、原平台主键与既有换绑审计。能重新取得受支持的官方身份凭据后再走正常认证；若只有离线陈述，继续 HOLD。若需要新的人工归属／迁移规则，须单独由项目方确认依据、适用对象和审计责任，代码没有自创人工合并权限。
4. 统一 AppID 内既有明确确认的手机号换绑流程保留；用受限微信票独立核验原生手机证明，用户取消须服务端仅作废当前指定挑战并保持受限票及原绑定，重复／过期／错配统一 204，不能清除另一更新挑战。重新授权尝试废止旧挑战；成功提升账号授权版本，使旧会话失效。日常上下文切换只撤销这一次被替换的 token，不是全设备强制下线；撤职、门店停用等依实时任职及代次约束所有旧经营 token。

## 2. 在全新目录复现开发构建

1. 检出评审分支，执行 `git rev-parse HEAD`，对照交接报告的完整提交；`git status --porcelain` 应为空。Node 要求 22.x，JDK 21，以及 Maven、Python 3.12；Python 验证依赖使用 `python -m pip install -r tests/requirements-contract.txt`。发布门禁另需 OpenSSL CLI 在 PATH。
2. 在仓库根执行 `npm ci`；不要沿用旧双工程的 dist 或 node_modules。运行 `npm run build:miniapp` 生成契约类型，使用 vue-tsc 对 TS 与 Vue 源文件严格类型检查，编译微信原生程序并检查入口／组件图。旧命令 `build:miniapps` 是兼容别名，只执行这一个工程。未注入身份时是占位构建。
3. 在 `backend` 下运行 `mvn -B --no-transfer-progress clean verify`。Maven 所用 JDK 须为 21；确认最终 BUILD SUCCESS 并核对测试计数。默认单元测试不代表真实微信或云机验收。
4. 合成复现包（在根目录、输出必须不存在且在仓库之外）：`python -B scripts/miniapp_test_pair.py build --synthetic --directory ../newpet-unified-test`。历史脚本名沿用，内容是单个 `miniapp/` 和 `unified.json`，不再配对两个 AppID。该工具只导出干净提交，使用已缓存的锁依赖和隔离环境构建，无缓存则失败而不静默替代。再执行 `python -B scripts/miniapp_test_pair.py verify --synthetic --directory ../newpet-unified-test --sha256 <上一步的manifest_sha256>`。合成包使用测试用 AppID 和保留域名，**不可用作真机联调或正式上传**。
5. 真实隔离构建需要测试方从官方控制台独立确认测试 AppID、合法 HTTPS 域名，环境提供同一 `NEWPET_TEST_APPID` 及 `VITE_NEWPET_API_BASE`。受控环境输入模板在 `infra/integration/`（API 和 Worker 分开，空值不会通过）。外部受保护 target.json 精确包含 `auth_environment: integration, mock_auth_enabled: false, appid, api_base`。上一步的 `--synthetic` 改为 `--target <外部文件>`。绝不把 AppSecret 注入 Vite、提交到 Git，或发送到聊天。

## 3. 微信开发者工具导入（单一入口）

解压外层交付，再解压原生构建 ZIP；只选择同时含 `app.json`、`project.config.json`、`app.js` 和 `workbench/` 的目录。不要选源码顶层、子包或外层 ZIP。打开开发者工具 → 小程序 → 导入，核对 AppID 与批准的**测试**身份完全一致；不要通过改假 ID、关闭合法域名校验或导入私有配置来通过。合成身份若被 IDE 拒绝，改用官方批准测试配置重新构建，保持原包不动。

- 普通启动应显示顾客首页，可免登录浏览公开门店。登录普通顾客后，“我的”无经营按钮。老板用有效任职进入工作台并查看老板管理，普通店员不能看到／使用该权限。返回顾客端后检查自己原订单，返回键不得恢复经营内容。
- 门店与主体：同一页面换人时，A 的内存门店不能当作 B 的最近门店；仅使用 B 自己仍有效的偏好，无偏好时取公开目录首店。有效的本次扫码/深链优先。游客主动选择的有效公开门店可延续到紧接的登录；查询失败时不显示旧门店，点“刷新”重试，只对该登录主体保留待恢复目标。单纯浏览、前台恢复和照片查看均不写最近门店；只有已登录用户实际选店才可写该用户的公开门店 ID。
- 邀请：从原路径带 43 位邀请 token 进入身份页，核对店名地址及本人认证号码，自行填写称呼、明确确认；退出／重扫、过期、重复、跨店、并发分别验证。
- 检查工具里的代码依赖分析／包体积、控制台、顾客首页、工作台页和入职页。保存测试工具版本、授权测试 AppID 后四位、构建摘要和截图。原始文件体积是保守指标，并非微信平台计算回执。[微信分包文档](https://developers.weixin.qq.com/miniprogram/dev/framework/subpackages.html)；本工程对主包及各分包使用 2 MiB 原始字节门槛。最终范围、官方压缩体积、Android/iOS 真机与正式账户资格须独立核实。

## 4. 可独立运行的回归（仅一次性本地资源）

- 先 `python -B tests/verify_contract.py --standards --v001 backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql`、`python -B tests/verify_release_guard.py`。后者的临时签名密钥／合成策略只存在于测试目录，正例不是正式批准。
- 使用默认的 Docker Compose 测试路径时：`python -B -u tests/verify_single_appid.py`。测试新建随机的本地 Compose 项目、MySQL/Redis/JVM，执行完仅清理本测试创建的资源。不传线上地址、不用现有账号。完整清单及顺序见 `.github/workflows/ci.yml`。原 K2/K3/K4、M2.1、M2.2-A/B、库存、商品、钱包、优惠券、结算、退款、业绩及寄养用例均保留。
- 若 Windows 上 Docker 不可用，先在隔离 Python 3.12 中执行 `python -m pip install -r tests/requirements-native.txt`（官方 MySQL Connector/Python，仅测试使用），再明确提供 **本机测试二进制路径**：`NEWPET_NATIVE_MYSQL_BIN`（8.0 mysqld 所在 bin）、`NEWPET_NATIVE_MYSQL_CLIENT`（mysql，旁边有 mysqldump）、`NEWPET_NATIVE_REDIS_SERVER`（Redis 7 可执行文件，旁边有 redis-cli）；JDK 21 放到 PATH。测试创建自己的临时 datadir、回环端口及随机测试密码，核对目录和认证，不接入运行中的服务。不要在云机上运行本节。
- `verify_m4_2_wechat_identity_entry.py --help` 是带本机独立 MySQL/Redis 的真实 Spring HTTP 身份核验，用内存假上游测试微信成功与拒绝，不调用真实微信。真实微信凭证确认／手机授权与第三方设备另测。个人主体若原生按钮返回 no permission，不作为手机号验证成功；保持微信已登录提示，缺官方手机号能力的目标环境不能签收完整手机号业务链路。
- 新旧数据核验：V003 双应用合成账号、任职、原订单、钱包本金／赠送／流水及审计快照 → 单独备份 → V004 → 逐项比对 → 在另一测试库恢复原快照。空库另行跑 V001 到 V005；既有 V004 备份在独立测试库迁移 V005，对比原用户／绑定／任职、业务及资产；V005 不创建业务账号。新增未绑微信态需测试冷启动、本地真实退出、过期、旧纪元、同身份多票、主体无权限、受限业务门槛、换号／换绑及并发。并发重复切换最多成功一次，替换前 token 不可重放。冷启动默认顾客；晚到的工作台响应被丢弃。原单已提交但响应丢失后切换身份，重试应使用原 key 并读取原记录。

## 5. 服务器部署、升级与回退（仅计划，不执行）

**不能直接覆盖现有隔离部署。** 先保留旧双端配置、旧 JAR、已签收工件、DB/Redis 配置和备份回执。记录迁移历史与 checksum；冻结写入，停止旧 API 和 Worker，再做加密备份并在异机实测恢复。开发仅修改代码，未替任何人授权这些操作。

1. 独立核实官方 AppID / 主体、备案、域名白名单。ff66 是候选，3809 等已登记测试号不得从拒绝表删除。生产 `infra/production/api.env.example` 只在受控配置注入 `NEWPET_APPID` 和 `NEWPET_APP_SECRET`。隔离 API 只收 `NEWPET_TEST_APPID` 和 `NEWPET_TEST_APP_SECRET`；Worker 不得接收任何微信 AppSecret 或 API 凭据。
2. 单独迁移账号在获授权的目标库执行 Flyway validate，已在 V004 的库只新增 V005；禁止改写 V001–V004、清库、使用 Flyway repair 掩盖漂移或让 API 自行迁移。V004 不猜测当前 AppID，不复制或合并 OpenID，不生成真实注册记录。它保留历史应用／绑定行，拆分会话上下文约束，撤销旧凭证／未完成挑战，新建受约束的单行 `auth_miniapp_issuer`。该表空时认证必须停止。V005 增独立受限会话表 `auth_wechat_session`，旧 V002 phone/rebind challenge 不再签发或接受升权。部署迁移账号和 API 运行账号分离；API 仅获新表必要 SELECT/INSERT/UPDATE/DELETE，Worker 不持微信密钥，不得读取身份摘要或密文；仅清理需新表 DELETE 与 SELECT(idle_expires_at)，不得 UPDATE 认证字段。按最终实际清理 SQL 复核列级权限，不给 Worker 签发、绑定或读取证明权限。V005 消费旧活跃挑战并擦除密封上下文。验证前向升级与隔离恢复，不直接覆盖现有数据库。
3. 由授权 DBA 在停写窗口核对 `auth_wechat_app` 内候选应用、enabled 和开放平台命名空间证据；应用 AppID（大小写完全相同）须与受保护配置和独立核验回执相符。正确的原行可复用，无证据不添加／不改 namespace。若全新应用确需登记，应先批准来源后按原约束登记一行（历史 app_audience 只说明建档来源，不能授权），再于同事务显式登记 `auth_miniapp_issuer(singleton_id=1, appid=<已核验应用>)`。已有不同选择或一行以上应停止调查，不作自动替换。用新 epoch 废止历史会话，历史服务不可并跑。
4. 先在隔离库建立测试老板／员工并按真实客户端入口核对两种上下文、立即撤权、私网 TLS 和角色最小权限。继承原 TLS、Worker 和备份门禁：不能用去掉 VERIFY_IDENTITY、改 URL、放开公网端口或注入被 unit 清除的 JAVA_TOOL_OPTIONS 来消除故障。新机上的公网 HTTPS、业务写权限、Worker、监控、离机备份／PITR 和真机必须有独立证据。
5. 回退以**隔离确认的备份恢复**为准，不对已含新业务的数据强行降级。若切换后还没有接受业务写入，停止新服务、把回退前备份恢复到另一个空库，核对旧 Flyway 历史、外键、余额和审计，再在独立授权下用旧代码及全新会话纪元切换；不能恢复旧凭证使用。若已有新写入，先停写、保全审计和 binlog，由业务／财务负责人对账并批准重放／前滚方案，不自动丢弃数据。

## 6. 独立策略、签收和 HOLD

外部策略模板：`infra/wechat/unified-release-policy.example.json`；独立后端输入：`infra/wechat/unified-effective.example.json`。两者**不可互相复制为“生效证据”**。策略登记批准源提交、正式 AppID、合法 API、全部测试身份及测试域名和独立签收公钥文件的 SHA-256。空模板不能通过。口令、私钥均不进入仓库。真实签收清单见 `docs/execution/templates/unified-release-signoff.csv`。

从审查提交构建一个未签名候选：`python -B scripts/build_unified_candidate.py --commit <完整40位SHA> --policy <外部policy.json> --out <不存在的外部目录>`。独立复核使用 `python -B scripts/check_miniapp_release.py --mode release --phase build --artifact <miniapp目录> --release-policy <policy> --backend-effective <effective>`，保存该步 JSON 原始字节。**这不是批准。** 独立受权签收方核对内容后用受控签名流程出具原文件的 detached SHA-256 签名。上传前离线重验才使用 `--phase upload --approved-receipt <原JSON> --receipt-signature <独立签名> --trusted-signoff-key <批准公钥PEM>`。该命令只验签和核包，不上传、不触发微信审核。无签名、密钥指纹不一致、冒用测试身份、虚假后端、域名不符、工件被改或缺失均应 HOLD。正式工程即使主请求入口正确，任一 JS 里夹带已知测试主机或第二个 API 地址也必须拒绝；已配置构建不保留本地回环回退地址。旧双产物／旧签收表是历史记录而非新版本授权。

**边界：** 仓库原有关停的充值／券／AI／照片等能力不靠此次改造打开。某项在隔离合成设置下能走通，不代表生产业务、真实微信账号／手机、域名、设备或平台后台已获签收。

## R66 定位、预约标题与同机反代

增量迁移 V007 仅登记明确核准的门店位置，不回填模拟坐标。详见[定位选店与回退手册](r66-nearby-store.md)，隐私授权、真实设备、精确回环代理和门店数据均需独立核验。
