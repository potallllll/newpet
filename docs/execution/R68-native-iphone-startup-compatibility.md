# R68 微信真机启动兼容性专项复验

- 父提交：`417d46e81475433e8ca48e9bea17d983ee1552c3`（R67）。
- 症状：同一候选在 Windows 微信开发者工具模拟器正常，而真实 iOS 微信小程序启动出现 `RangeError: Maximum call stack size exceeded`；随后出现 `undefined is not an object (evaluating 'getApp().$vm')`，首页未挂载。
- 对照一：仅在独立测试包关闭开发者工具二次 ES6 转译，模拟器启动正常，但微信官方预览上传因 `Unexpected token ?` 失败。不可只关闭开关。
- 对照二：从 R67 源码将 Vite 输出目标锁为 ES2015，保留 Terser 不混淆模块绑定的保护；正式 project 配置明确关闭 IDE 二次 ES6 转译，同时保持域名校验。全部 60 个 JS 文件按 ES2015 解析通过，128 个原生文件构建及官方预览上传通过。实际 iOS 用户于 2026-12-30 确认首页不白屏，并确认「我的」「预约」可正常打开。此为用户对真机预览的确认，非全平台全量回归，也不代表微信官方发布或手机号 native-getPhoneNumber 授权。
- 防回归：`check-wechat-startup.cjs` 在每次编译后使用锁定的 Acorn ES2015 解析，并要求 `setting.es6 === false`，保留既有反向依赖、导入遮蔽、页面级渲染和域名规则；新增拒绝现代语法及二次转译恢复的负例。禁止把真机实际验证替换成仅模拟器或静态分析。
- 范围：只修改编译、构建门禁与相关测试；不改业务权限、身份、后端、数据库或正式 Redis。未提交体验版或审核、正式发布。
