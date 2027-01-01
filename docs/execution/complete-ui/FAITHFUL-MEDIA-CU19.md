# CU19：原稿对比、受权媒体门禁及缩略图边界

**实际正常链路**：R8 的真实完成/未读/显式查看/CDN 无图状态已有微信开发者工具证据（native-R8/390/CU19.png），从未把测试图片作为顾客照片。**有图的上传→确认→挂接→顾客查看目前不能签真端到端。**

1. 合同保留上传意向、完成、受权读取三条路由；不等于可用的私有对象存储。仓库 `docs/execution/m4-1-service-photo-boundary.md`、`com/newpet/media/ServicePhotoCapability.java`、`ServicePhotoBindingFacts.java` 记载该能力未在普通/集成运行时注册；`MediaRoutes` 为抽象类，只有测试 fixture 提供实现。生产小程序亦未为 ServicePhotos 注入媒体读取器。
2. 在本次隔离的 Spring + MySQL + Redis 中，小程序本店有效店员先成功核实会话，再以合法 186 字节 PNG 几何图形申请 `service_photo` 上传意向：真实 HTTP 404 / NOT_FOUND、无媒体 ID，未 PUT、未完成或发布，不猜或枚举他人媒体，也不往 SQL 写假引用。证据 `photo-gate/receipt.json`，图片仅为原创测试色块。
3. 现行 CustomerService 的受权照片条目仅返回 comparison_group、media_stage 与 media_asset_ref，未提供每张照片的拍摄时间。不能借资产号、订单时间、测试常量或 EXIF 推造“护理前／后时间”。若真实媒体验收为上线条件，需要另外获准、实施并验证运行时授权、上传校验和私有网关，不能在 UI 返工中开闸。
4. **单组件证据，非上传或原生实传**：既有模组 fixture 挂载真实 ServicePhotos.vue，使用可撤销的合成 PNG 帧；320/375/430 × 100%/150%/200% 九组合、54 帧、零外网请求；校验左右像素、全前/全后、切组、拖动、键盘微调和记忆位置。18 个隔离 Vue 主页面组、19 帧恰释放一次、0 次意外/AI/授予调用；可用/缺侧、错组、晚到、换人/换宠、失败与重试分别验证。模板保留“只有护理前／只有护理后”原图，不配对不同组或不同宠物。另有 15 组签名读取器契约单测；fixture 从不注册回产品。见 `photo-gate/component-browser.log`、`component-state-rerun.log`、`reader-unit.log`、`standalone-component/`。
5. **头像/商品照片不是 service_photo 授权**。直接对已冻结基线 63e8002abcb342230c9115ec1d900822651df51b 运行 `git grep -n -E 'pet_avatar|product_image_refs|/download' 63e8002 -- apps`：仅顾客/经营寄养原流程有各自确认授权后的下载；stock-form 保留商品原媒体 ID。基线的顾客首页、CustomerProducts、products.ts 均无头像／商品缩略图下载。返工初版新增的两个“拿到数字 ID 即请求通用下载地址”的调用被剔除，未删除基线已有读取器或寄养操作。数据模型和商品/宠物原引用仍保留。渲染扩展只接受独立授权读取器交付的、目的／本人／门店／资源／资产均一致的临时本地帧，旧帧在换身份/门店/资源或错误后释放；没有注册读取器时不发媒体请求，显示正常头像首字或商品图标（不谎称数据库没有资产）。不把签名 URL 直塞 image，也不把服务私有读取器改成公共商品接口。验证：`node tests/verify_thumbnail_boundary.cjs`。
