# G12-11｜恢复点接回应用前，先核清谁仍有权读

**v10 第 2 项：保持隔离（HOLD）。** 这是一份恢复权限的复核清单，不是恢复操作手册。当前未签发受控读许可，没有接回应用。G12 正式验收仍是 **0/12**；本项仍有控制面开发和隔离联调，不是仅待实测。

## 当前证据的边界

| 来源 | 可以确认 | 不能据此确认 |
|---|---|---|
| [既有定点恢复记录](m5-1-local-recovery-and-boarding-evidence-v0-2.md)及[双实例纪元记录](m5-1-local-recovery-auth-epoch-evidence-v0-2.md) | 旧的合成样本区分了恢复点时的在职状态和其后的停用；两台本机 JVM 的实验入口核过新旧会话。 | 正式控制面已部署、目标恢复库已接回，或恢复后所有身份均已核清。 |
| v0.3 同机模型（项目参照 `1ee56b6`） | A1–A3、V1–V3、E1–E2、R1–R3 共 11/11 项符合模型预期；160 个断言（90 正向、70 拒绝／边界），312 条合成签名。留存待发 1 条、投递未知 1 条，分别挂起，未重发。 | 这不是 11 项 G12 正式通过，也不是跨主机实测。首个模拟资格判定不等于已经签发许可。 |
| v0.3 独立离线验签记录 | 78/78 个工具对照符合预期（3 个接受、75 个拒绝），核对了同一批 312 条签名。 | 不是新增 78 个业务用例。该批原始证据和签名本轮没有重跑，未在公共仓库公开。 |
| 本页配套脚本，源码基线 `25c6ba35e4e41ef6c26ec279ce7323c258f2bdce` | 离线核对契约、权限矩阵、限定源码及下方公开摘要；给出当前不能开读的具体理由。 | 不连接应用，不检查真实身份，不证明运行态无写入或目标设施状态。 |

## “只读原单”为什么也不能现在开放

OpenAPI 与权限矩阵在该基线各有 54 项 GET。仅有下列两项列为**后续设计候选**，当前许可均为零。不是把所有 GET 按只读放行，也不是为演练给普通账号增加权限。

| 设计候选 | 仅在未来另获批准后可采用的合成样本 | 主干当前路径 |
|---|---|---|
| `getStaffOrder` | 预先登记、当前仍在岗的本店老板，用店员端读同一本店指定原单；不枚举订单。产品契约本身允许本店老板／有效店员，本次样本不改变角色规则。 | 控制器从已鉴权任职取门店，原单查询以该店和原单约束。 |
| `getOwnOrder` | 预先登记的顾客，用顾客端只读本人在指定门店的同一原单；原单或顾客与门店的绑定无法核清时不读。 | 顾客端同时传入本人、门店和原单；查询还核对门店顾客绑定，关联服务记录另外核对宠物归属。 |

两条原单详情在 [K2Controller](../../backend/src/main/java/com/newpet/web/K2Controller.java) 都调用普通 `actor(...)`。它调用 [Sessions.require](../../backend/src/main/java/com/newpet/auth/Sessions.java) 的默认 `Lock.NONE`；处于续期窗口时可写会话。这不是 `NO_RENEWAL`。即便将来采用不续期方式，也要保留受众、纪元、撤销、有效期限、当前身份／门店任职代次和对象归属检查；不续期本身不证明整条调用链无业务写、缓存写或后台副作用。[原单归属查询](../../backend/src/main/java/com/newpet/order/OrderViews.java) · [关联服务查询](../../backend/src/main/java/com/newpet/service/ServiceRecords.java)

## 接回前的最少核对项（检查材料，不执行放行）

| 顺序 | 复核应看到什么 | 缺失时怎么记 |
|---|---|---|
| 1. 恢复点至冻结点 | 精确恢复点、冻结截止和区间覆盖；从**恢复点以外**取得连续的权限变更及其来源。按稳定身份、角色、门店、换绑／停用／撤销和代次，与恢复后的目标状态逐项核对。权限变更不得带入截止点后的收款、退款或库存事实。 | 缺段、水位仅到恢复点、来源与快照共同回滚、映射有歧义均记未核清。恢复快照里“仍在职”不等于现在在职。 |
| 2. 新纪元和实例全员切换 | 恢复点外新分配并固化 128 位会话纪元；预期名册中所有签发／鉴权节点及相关执行者均有对应当前启动代的回执，旧会话、挑战、下载票据与旧缓存失效。身份变化或名册变更需重新核对。 | 不能用一台成功、少一个节点、多数票、配置项存在或健康检查代替全员证据。 |
| 3. 关口、排空与外发 | 入口、签发、迁移、调度、缓存写与外发的隔离边界有独立证据。区分已收齐、仍在途、待发和投递未知；未决保留原单证据，不自动重发。 | D1–D4（排空、退出核查、最终屏障、限定原单读）均未执行。未知不是零，不能靠改状态凑齐；本轮也不新增或签发权限。 |
| 4. 未来观察窗口 | **另获批准后**才谈受控原单读。前置条件齐全，才可在指定副本使用预先核实的当代身份、角色、门店、原单及不续期路径。限定到期前后的会话字段、原单及关联事实、写计数、后台与出口观察边界；计数须有完整窗口及正向观测能力。无对象归属时，跨人／跨店与对象不存在保持同形 404；这不同于已撤销会话的 401 或受众不符的 403。不经列表探测对象是否存在。 | 此处只列将来要收的材料，并未运行 D4。没有读路径的无续期、无越权、无业务副作用证据，不得宣布可读。 |
| 5. 正式准入 | 另取跨主机独立故障域、真实恢复点、权威撤权与排空回执、对象／密钥与账本对照，以及 MySQL 和对象存储分别测得的 RPO/RTO。资金、外发、写入、Worker 和发布各自另行审批。 | 均未被本次复核证明；真实 RPO/RTO 留空，不能填 0 或模型耗时。 |

[恢复流程与目标](../11-operations-and-recovery.md#L97-L102) · [G12-11 准入](../11-stage12-admission.md#L17) · [正式分母与待实测口径](../12-a1-core-monorepo-kickoff.md#L25-L37)

## 从仓库根目录离线复核

```text
python -I -B tests/verify_g12_11_post_restore_review.py
python -I -B tests/verify_g12_11_post_restore_review.py --self-test
```

只需标准库。第一条读取本页、OpenAPI、权限矩阵和五份已审 Java 源码；第二条另在内存中修改**文档或静态数据**做排错对照，不请求任何接口。成功只返回 `scope_record_consistent`，读许可仍为 false。失败、源码变更或能力缺失时重新审核受影响的材料，不得更新指纹后直接放行。指纹对 CRLF/LF 做了正常化，用于发现旧审读与新源码不一致；它们不是签名，也不覆盖传递依赖、网关、目标部署或所有路由。脚本不会重验历史签名，报告中的数量是既有记录，不是本次新测。

<details><summary>机器可读的范围记录（不是运行配置）</summary>

<!-- G12-11-SCOPE:BEGIN -->
```json
{
  "model_reference": "1ee56b6d5e3799e70ea52681f805a5bdda68ad02",
  "source_baseline": "25c6ba35e4e41ef6c26ec279ce7323c258f2bdce",
  "historical_model": {"cases":11,"assertions_positive":90,"assertions_reject_or_boundary":70,"synthetic_signatures":312,"verifier_accept_controls":3,"verifier_reject_controls":75,"pending":1,"unknown":1},
  "read_design_candidates": ["getOwnOrder","getStaffOrder"],
  "main_detail_auth": "ordinary_renewal_possible",
  "downstream": {"D1":"not_run","D2":"not_run","D3":"not_run","D4":"not_run"},
  "real_measurements_seconds": {"mysql_rpo":null,"mysql_rto":null,"objects_rpo":null,"objects_rto":null},
  "formal_g12": {"accepted":0,"total":12},
  "resolution": {"read_permit":false,"integration_authorized":false,"release":"HOLD"}
}
```
<!-- G12-11-SCOPE:END -->

</details>
