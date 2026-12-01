# M2.1 身份任职、门店档案与预约评审

M1 由 PR #5 合入 `main`，基线为 `ffcf7fd`。M2.1 实现开工计划中认证与任职 11 项、门店与档案 14 项、预约 10 项。 [接口分批](../12-a1-core-monorepo-kickoff.md#7-接口分批附录)

| 工作组 | 已接入的端上操作与需要复核的行为 |
| --- | --- |
| 身份与任职 | 认证后自助建店，老板发 12 小时一次性入职邀请，员工核对目标门店及本人手机号后确认。成功加入、停用、恢复、移出会重验账号与当前门店，旧会话不会在恢复后复活。本人可以修改称呼。账号支持本端换绑和退出，原平台用户、档案及历史关联沿用。 |
| 门店与档案 | 老板维护营业时段和临时关闭日期，临休影响后续预约并把已确认的受影响预约列入门店待办。服务项目共用洗护、美容、其他三类。店员可搜索本店顾客及宠物、录入本地顾客／宠物。顾客可维护本人宠物。 |
| 预约 | 未确认申请可重提。已确认预约等对方同意后才切换时间和项目。六小时整拒绝改期，服务未开始时仍可取消。未到店须店员核实，待确认申请到时按确认超时处理。到店匹配按本店顾客、本次宠物组合和北京时间当日提示有效原预约。 |
| 转单后改期 | 已创建且尚未开始的洗美容单，合法接受改期时在同一事务内更新原单项目和待结算金额。保留原单及仍在批次中的服务 ID，移除的未开始项由变更前后审计保存。收款、挂单或已有调整的结算由现有状态守卫处理。 |
| 端上版本校验 | 店员会话返回本人称呼和行版本，老板名单提供行版本供成员动作使用。微信小程序对两项 PATCH 使用明确的 POST 转接头，复用同一控制器校验、权限、幂等键及审计。 |

### 复验

在仓库根目录使用 JDK 21、Node.js 22、Docker Compose 和 `tests/requirements-contract.txt`。

```powershell
Push-Location backend
.\mvnw.cmd -B -ntp clean verify
Pop-Location
npm ci
npm run build:miniapps
python -B tests/verify_contract.py --standards --v001 backend/src/main/resources/db/migration/V001__newpet_batch_a_core.sql
python -B tests/verify_release_guard.py
python -B tests/verify_k2.py
python -B tests/verify_k3.py
python -B tests/verify_k4.py
python -B tests/verify_m2_1.py
```

`verify_m2_1.py` 在独立 MySQL 8.0.46、Redis 7.4.11 和后端实例验证 35 项成功响应结构，记录请求 ID，检查归属、权限、时间、并发和业务状态。Vue 探针使用实际双端页面逻辑和本地微信桥接。V001/V002 沿用签收版本。

邀请签发的本地密封使用开发环境的独立密钥域和每次独立数据密钥。联调和生产发码等待部署 KMS 接入，真实微信跨 AppID 换绑须以两端可信应用归组与真机证据签收。私有媒体上传、消息实际送达和完整快捷开单仍依各自后续批次。 [运行约束](../11-v002-migration-runbook.md#3-密封及重放)
