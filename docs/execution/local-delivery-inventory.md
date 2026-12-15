# NewPet 75f051d｜本机交付原件核验

本工具只核对已批准的隔离测试交接材料，不产生新回执。仓库归档的是工具、自测和说明，不是交付 ZIP、回执、目标配置或正式发布材料。固定公共源码提交 `75f051d0fba8456160112dbb0cc626d79ea4f333`，Git 树 `df6745f85dd7b01394266098fd746902a8fb6a1c`。不能用本工具核验别的版本，也不能将核验通过视为已通过所有业务测试。

## 先取得独立批准的本机清单

由保管批准交付记录的人，**从已复核的独立记录**提供 UTF-8（无 BOM）JSON 和它的完整 SHA-256。通过可信渠道分别取得清单和批准摘要，在附件根目录及仓库以外保管。不得从待验文件、包内自带清单、当前工作区或命令输出推导“预期”后再拿来宣称校验通过。清单摘要匹配只证明给定清单未变，不认证批准人的身份；需先核对来源。不要把填过的清单、摘要、回执、真实配置或实际目录位置写入 Git。

顶层字段必须完整且无额外键：

| 字段 | 值 |
| --- | --- |
| `schema` | `newpet-local-delivery/1` |
| `revision` | 上述固定完整源码提交 |
| `snapshot_date` | 独立批准的证据日期，`YYYY-MM-DD` |
| `server_jar_sha256` | 独立批准的内嵌 JAR 全 SHA-256，小写十六进制 |
| `page_summary_marker` | 独立批准的单行文字回执片段，以 `118 ` 开头，16–512 个可打印字符；不在源码仓放其原文 |
| `files` | 下列 15 个固定逻辑键组成的对象，每个值只含 `path`、`bytes`、`sha256` |

`path` 是附件根下用 `/` 分隔的安全相对路径，`bytes` 是正整数原件字节数，`sha256` 是独立批准的完整小写摘要。不得复用路径或拼入 URL、设备名、盘符、上级跳转。工具拒绝 JSON 重复键、缺项、大小超限及位于附件根或工具所在检出目录内的清单。只有已批准的一套资料可以填表；缺少任一项目就停止。文件名标识有原件约束时保持不变，不重打包。

| 文件逻辑键 | 用途 |
| --- | --- |
| `source`、`server`、`mini` | 源码、服务器隔离测试、小程序双端合成测试的原始 ZIP |
| `source_index`、`server_index`、`mini_index` | 三份各自的外部清单 |
| `start`、`review`、`sums` | 启动说明、原件复核说明、SHA-256 清单 |
| `r32`、`index` | 独立批准的补充核对单与本机接手说明 |
| `local_backend`、`local_gates`、`local_mini` | 后端、附加门禁、双端入口的已有精简回执 |
| `local_page_note` | 单独的页面验证文字回执，由[本机证据核对](local-delivery-readiness.md)读取 |

`sums` 对应表中前两组 6 项和 `start`、`review` 共 8 项，按表格顺序逐行核对两空格分隔的精确 SHA-256 与原文件名。原件、三份外部清单和这份批准记录均不随仓库分发。

## 执行

Windows 本机干净检出，从仓库根运行。需要 Python 3.11 以上，仅标准库。以下变量由获准执行人从本机已批准材料设置，不是仓库默认值。

```powershell
python -I -B scripts/local_delivery_review/verify_newpet_inventory.py --root $handoff --manifest $approvedManifest --expect-manifest-sha256 $approvedManifestSha256
python -I -B tests/test_newpet_inventory.py
```

- 核验命令退出码 0 且 `ok=true` 时，仅 14 件固定输入通过；另 1 件页面说明只由证据核对工具读取。不扫描目录，不信任其他文件。退出码 1 为未通过；2 为调用参数错误。输出只含固定标签、状态、计数和公共源码引用，不含输入路径或私有摘要。
- 检查长度与批准摘要后才在内存核对 ZIP。按 408 个已跟踪文件重建固定 Git 树，只有 `backend/mvnw.cmd` 做 Git 归档换行复原；Git SHA-1 仅用于 Git 对象标识。核对内嵌 JAR 摘要、4 项源文件资源、双端清单和顾客 44 / 店员 78 个编译文件，不执行包内脚本或迁移。
- 两端 `common/vendor.js` 与店员端 `pages/index/local-supplement.js`、`pages/index/refund-work.js` 各有一处 `https://api.fixture.invalid/api/v1` 静态字面量；双端其余编译 JS 没有同格式 HTTPS 基址。仅检查固定原包的静态字面量，不识别动态地址、不证明实际联网；开发回退 `http://127.0.0.1:8080/api/v1` 不计入。
- Windows 拒绝 UNC、设备路径、非固定/可移动盘及检查路径各级的符号链接或重解析点；非 Windows 不判定文件系统挂载来源。只使用静止的本地副本，路径预检不适合对抗并发替换。
- `tests_rerun`、`release_ready`、`deployment_authorized` 固定为假。自测仅创建虚构资料。服务器运行、微信开发者工具原生渲染、真机和正式发布须另外验收。
