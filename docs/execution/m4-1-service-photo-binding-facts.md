# A_MEDIA｜原服务照片活动挂接事实（隔离候选）

**仅核对本店原业务和已存版本的关系，不生成下载许可。** 基线 `12396b829b3c540adc94425a48937acac11c0829`（#65 审核版本）。不改前一轮接口、DTO、Sessions、授权矩阵、数据库迁移、CI 或小程序。新类不扫描、不注册、不接入任何 `ServicePhotoCapability` 或 HTTP 路由。

## 读事实的范围

| 权威关系 | 仅本候选核对的内容 |
|---|---|
| [V002 会话、私有媒体及活动挂接](../../backend/src/main/resources/db/migration/V002__newpet_batch_a_runtime_foundations.sql)；[现行 Sessions](../../backend/src/main/java/com/newpet/auth/Sessions.java) | 已验真的同一 `Actor`、`Subject`、内部会话摘要和来自同一受托权限上下文的**当前纪元**是前提。以实际会话、启用的 AppID/受众、有效账号、鉴权版本、未撤销及双截止再次匹配；店员额外匹配当前在职、有效角色与两层代次。没有可信纪元/主体或没有相符记录时闭合，不从行内读一个纪元代替当前纪元，不接受原 bearer 或小程序自称的身份。 |
| [V001 原业务](../../backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql)；[原服务视图与挂接](../../backend/src/main/java/com/newpet/service/ServiceRecords.java)（photos / own / attach） | 必须有服务端原视图给出的同一店、服务、订单、店内宠物、媒体和前/后槽位。沿主服务行、原单顾客和宠物关联取事实，不按同单其他宠物、其他槽位或最近版本找替代。活动店、当前挂接、精准的 `service_media.media_ref`、原发起人/员工/AppID 及 DB 记载版本一同确认。顾客端只用当前原单已绑定本人和本宠主人，处理中首次/重新处理、完成与隐藏状态复用现行照片视图；同店有效员工不要求本人上传。 |
| [首发媒体边界](m4-1-service-photo-boundary.md) | 一条参数化只读 SELECT；无行、重复、不一致或失效返回空，不产生新权限。二次比对精确活动挂接、账号/资源关系及服务版本，不跟随替换；脱离、状态/版本改动后不能复用旧事实。声明的 JPEG/PNG 和大小仅用于排除当前候选不支持的格式。旧的已验证状态、已存版本标识及摘要都**不是**实际解码、扫描、尺寸、同意或读取许可。上传窗口已结束不等于已在原窗口内验证的合法挂接自动失效。 |

返回值只是内部绑定元数据和**已存版本标识的 SHA-256 指纹**，不是图片 digest、原对象键、字节、实际版本证明或网关签名。无真实对象路径、密钥、媒体数据或业务 ID 写入日志。数据库异常保持通用依赖不可用，不回显驱动细节。

会话截止和输入时钟都在读取前校核为可精确表示的 UTC 毫秒（采用 [MySQL 8.0 文档](https://dev.mysql.com/doc/refman/8.0/en/date-and-time-type-syntax.html)支持区间内的毫秒值，`1000-01-01T00:00:00Z` 至 `9999-12-31T23:59:59.499Z`）。超界、亚毫秒、无法取得时钟或已到截止均返回空，不执行 SELECT；不四舍五入、截断或吞掉 JDBC 错误。今后调用侧仍需提供可信的 UTC 毫秒时钟。

## 验证范围与后续门槛

- 已读项目入口、阶段状态、角色、适用字段、阶段 08 §8、11 §4–5、#65 的隔离说明与 V001/V002 相关表；只做后端元数据。无双端 UI、完整工作台、外部供应商、真实部署控制面或全量验收读取/结论，未重新决定任何业务规则。
- Java 21.0.13.1、Maven 3.9.16（离线），从仓库根目录运行：

```sh
mvn -o -B -ntp -f backend/pom.xml "-Dtest=ServicePhotoBindingFactsTest,MediaBoundaryTest,ProblemAdviceTest,SyntheticAuthGuardTest" test
python -B tests/verify_contract.py --standards --v001 backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql
python -B tests/verify_g12_11_post_restore_review.py --self-test
python -B tests/verify_release_guard.py
```

  新绑定事实 49/49（含日期边界及源时钟检查），现有媒体边界 57/57，通用错误 6/6，合成认证 2/2，合计 114/114。OpenAPI 示例 338、发布门禁 20，G12 七项源指纹与 22 项拒绝对照通过并维持 HOLD。测试只检查参数、SQL 形状和模拟行映射；相邻测试是内存 MockMVC。**未在 MySQL 执行 SELECT、未开启网络监听、无真实写入/照片/网关/签发。**
- 正式接入仍缺真实且经批准的会话/纪元与服务端原视图来源，需独立核对数据库实际方言、计划、并发、数据库快照新鲜度及恢复闭锁。另需可验证的对象版本、真实解码、扫描、实际大小、可撤回授权和首字节重验等条件。在此之前保持无路由、不可作为 G12 恢复读取或发链依据，不能以模拟行或本文件替代权限来源。
