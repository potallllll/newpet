# R70 真实 iPhone 收款兼容性与照片下一步

2026-12-30 R69 真机线下实收登记出现 `Can't find variable: TextEncoder`。定位 shared/pending.ts：@noble/hashes utf8ToBytes 依赖宿主 TextEncoder，持久幂等 slot 在 uni.request 前计算。R70 使用局部纯 UTF-8 字节编码器，仍为相同 canonical JSON、SHA-256、v1 namespace；不改变任何结算金额、版本、请求、防重复、后端、迁移或契约。

实际验收：
- 818 组 UTF-8 与标准 TextEncoder 逐字节对照（含中文、非 BMP、孤立代理项、全 BMP混合）；移除 TextEncoder/TextDecoder，真实 shared/k2 调用路径保留原有 v1 key；模拟回执丢失后重放，错误存储阻断请求。合成传输，不宣称生产支付。
- 真实隔离 MySQL/Redis/Spring + 真实 cashier.record：操作首次成功响应被故意丢失、读回亦失败，重启后复用原 key；两次真实 HTTP 成功回执是同一 payment_record_id，数据库仅1条 payment_record、1条 payment_split、1条幂等记录，顾客和店员实收80.00一致，已付款状态不再提交。仅隔离 fixture。
- 用户授权照片页增加「保存并进入下一步」：底部安全区按钮，显示当前暂存数量/未上传状态；待开始→检查、服务中→复检、已完成→更正普通说明，选图仍为当前服务内存草稿，不自动提交、完成、结算或上传，不声称服务器保存。真实对象存储接口并未生产启用，独立上传链路尚未通过。
- 真实隔离 SQL + Chromium Vue 业务回归，包括 320/375/430 宽度三状态按钮、模拟原生选图回调后草稿跨页保持/移除、无照片上传和额外业务写入；原服务启动、添加护理、完成、普通说明修改、重新处理和顾客可读一致，其他宠物未开工、真实测试库支付0。41/41内存照片恢复用例（Node22）。
- Node22 TypeScript 和原生单 AppID 构建完成，官方配置 urlCheck=true、es6=false；仍需真实 iPhone 重扫新预览验证，正式 API/真实数据未变更。本修复不等于微信正式审核/发布。
