# NewPet 统一小程序 · UI 开发交接

这不是另一个静态原型。顾客 **预约 / 首页 / 我的**、店员和老板 **工作台 / 业务 / 快捷入口 / 客户 / 我的** 及加入/开店入口仍使用原 Vue 组件、原单页状态机和真实 API。此目录说明如何从源码复核样式接入；不代表小程序已经发布。

详见 [全量旧稿差量核对与新增身份状态](HANDOFF-DELTA.md)。

后续预约空态修复与两个新增操作见 [预约宠物引导补充](BOOKING-PET-FOLLOWUP.md)。

## 依据、范围与差异

- 业务基线：PR #77 压缩合并的 `1cad5a4631c63a876a7d50f3c71df3ef851c03c8`。设计来源：原《NewPet-双端UI设计交付.zip》，SHA256 `c21025aa5e1733861354ab53a6f54bdd13f89fb2bf73072846baefb3b5aae8db`。不复制原型 JS、演示照片、样片、内存数据或模拟审批器。
- 正式视觉规范始终是 [10a](../../10a-customer-ui-design-system.md)、[10b](../../10b-customer-homepage-ui-spec.md)、[10d](../../10d-staff-layout-and-owner-menu-checklist.md)；[03i](../../03i-customer-screen-blueprint.md)、各正式业务模块和后端契约决定功能与权限。本次不另立一份与 10a 冲突的根 DESIGN.md。
- [185 个样本对应表](design-sample-map.csv)：71 顾客、102 门店、12 平台。它们是设计样本，不是 185 个上线页面。表中区分原稿的联动、示例、对照、门禁、提案，未获批准的模块不新增按钮。原型含有 46 个提案，不能按图示把未开放业务打开。
- [原组件至当前源文件](component-map.csv)：旧双小程序的 28 个源文件重新指向统一主包、共享登录和门店分包；额外记录统一入职入口。当前实现 26 个 Vue 文件；另有登录和消息两个外置 Vue 模板。
- [原/新控件总台账](controls.csv)：583 个可操作控件或事件挂载位置。按标签、原生行为、事件、模型、禁用条件与完整祖先条件链匹配，包括无后端写操作的组件事件。这个静态计数不是逐个真机点验总数，也不同于旧报告按页面出现位置/导航展开计算的 588。
- [现行 API 与设计编号](operation-map.csv)：149 个现行 operationId；原稿记录为 147。仅建立关联，不修改任何业务接口。平台后台保留独立定位，未在小程序内新增伪后台。
- 用户要求的苹果式视觉以原稿为准：奶油白画布、白卡、杏色主操作、深棕灰正文、实际门店名称作页首，圆角线性自有图标。拒绝首页促销横幅、演示宠物/商品假照片。空店铺不填虚构商品；正式功能若无业务数据，按真实状态显示。

## 实现位置

| 文件 | 实际作用 |
|---|---|
| `apps/shared/design/newpet.tokens.json`、`_newpet.scss`、`contrast.json`、`icon-index.json`、`icons/` | 原设计交接中的 75 个变量、57 个 SVG 和对比度依据。设计输入不进入 static；不把全原型塞入小程序。 |
| `scripts/generate_miniapp_theme.py` → `apps/shared/newpet-theme.css` | 确定性生成 WXSS 可用的 CSS 变量、纯本地 Base64 图标，拒绝主动 SVG 内容/外链。包内仍只允许 JS/JSON/WXSS/WXML。 |
| `apps/shared/newpet-ui.css` | 统一主/次操作、整行导航、字段、触控、错误/等待/空态、余额、库存商品行、门店栏、工作台任务摘要、安全区辅助样式。 |
| `apps/shared/k2.css`、`apps/miniapp/src/App.vue`、`pages.json` | 复用原有 native 页面基础规则；原生导航栏与画布同色。WXSS 编译位置和旧原生检查仍保留。 |
| `apps/shared/login.html`、`message-center.html` | 登录/受限身份、显式原生手机号、换绑、退出、消息/已读与错误状态。保留原生 `open-type` 与事件。 |
| `apps/miniapp/src/pages/index` | 顾客角色：门店栏、消息、预约/服务、宠物、商品/购物车、寄养/加餐、钱包、券、历史、相册、受控操作与原单。实际服务优先于推荐；我的身份切换前置。 |
| `apps/miniapp/src/workbench` | 门店分包、入职、工作台、快捷开单、客户/宠物、服务/寄养、收银/退款、业绩、库存和老板管理。摘要只计本次服务端返回的列表；不生成经营指标。 |
| `tests/verify_miniapp_design.cjs`、`fixtures/design/role-control-digest.json` | 核对原始控件及守卫不丢失、编译产物确实带主题/原生控件/本地图标；`--audit-original` 只用于人工审查基线，不能为掩盖不兼容自动重签。 |
| `tests/verify_miniapp_design_ui.py`、`.cjs` | 隔离 Spring、MySQL、Redis 与 Chromium 真实 Vue 点击/状态/样式。微信身份桥只在测试程序，测试不会连接云机。 |

## 交互与权限

- 微信登录与手机号独立。未绑只见可公开的门店/商品和受限账号信息；不新建身份，不把个人手机号权限不足表现成绑定成功。
- 工作台入口仍取自已核实的 `staff_context`；实际切换由后端旋转会话。失去任职、令牌撤销、跨店、缓存清理、离线恢复与原幂等操作均不改变。老板专属按钮仍在原本店老板条件内。新增样式不授予权限。
- 身份核对时不展示旧数据。非零余额、商品库存、退款或待办数来自实际接口，不在 UI 内重算。只显示已有的失败恢复、待核对、挂起、取消、返回原单等状态。确认成功只能来自原有服务端结果。
- 320px 下控件最小 44 个逻辑像素；顾客三栏、门店五栏是业务一级导航。缩减图标不能减少原热区。危险操作除颜色外保留原动作名。原生 date/time picker、checkbox、授权和分享由微信承载，不用嵌入页面接管。
- 保持原 `urlCheck=true` 和原发布校验。真实试用、上传审核、生产切换和公网域名不在此交付范围。

## 构建、原生导入与验证

Node 22（本次独立构建使用 22.x）、JDK 21、仓库锁文件；使用仓库已有 [统一工程操作手册](../unified-app-runbook.md)。工作树完整安装依赖，生成 adapter 后构建：

```sh
npm ci
python -B scripts/generate_miniapp_theme.py --check
npm run build:miniapp
node tests/verify_customer_native_styles.cjs
node tests/verify_narrow_touch_targets.cjs
node tests/verify_miniapp_design.cjs
```

**导入文件夹：** 选择直接包含 `app.json` 和 `project.config.json` 的 `apps/miniapp/dist/build/mp-weixin`（或独立构建的 `miniapp/`）。不要导入根目录、Git ZIP、Vue 源目录、旧双端或诊断工程。构建不会自动得到有效的正式上传凭据。可通过已有脚本构建合成隔离包：
```sh
python -B scripts/miniapp_test_pair.py build --synthetic --directory ../newpet-ui-synthetic
python -B scripts/miniapp_test_pair.py verify --synthetic --directory ../newpet-ui-synthetic --sha256 <manifest_sha256>
```
合成 AppID 可能被官方 IDE 拒绝，不要编辑签过的包来伪装真实产品包。仅本机开发体验应单独从源码构建：由已授权操作者给开发工程设置项目实际核验的 `NEWPET_TEST_APPID`、受限本地测试 API 和独立 `UNI_OUTPUT_DIR`，不包含任何 AppSecret、真实令牌；不覆盖当前打开的工程。真实隔离联调/发布仍必须使用正式 runbook 和所需 HTTPS 门禁。

运行视觉回归：在具备已批准的隔离本地 MySQL/Redis/Java 和 Chrome 环境后，按仓库原 native-fixture 配置运行 `python -B -u tests/verify_miniapp_design_ui.py --java <JDK21/java>`；Windows 可选 `UI_CHROME_BIN`、`UI_SCREENSHOT_DIR`。工具只记录合成数据截图和方法/路径/状态码，不记录 token、手机号、AppSecret。脚本故障与产品故障必须分开，不得把 Chromium 结果表述为原生真机通过。
