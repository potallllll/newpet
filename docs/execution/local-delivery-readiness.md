# NewPet 75f051d｜本机验收回执核对

只读核对既有的本机隔离测试回执。它不启动服务、不发请求、不执行回归，也不申请发布。使用与[原件核验](local-delivery-inventory.md)相同、独立批准并以全 SHA-256 固定的私有清单；本仓库不提供原件、真实摘要、回执或已经填过的清单。不要把本工具输出、故障日志或原始证据补进公开 PR。

在仓库根运行：

```powershell
python -I -B scripts/local_delivery_review/local_readiness.py --root $handoff --manifest $approvedManifest --expect-manifest-sha256 $approvedManifestSha256 --json
python -I -B tests/test_local_readiness.py
```

去掉 `--json` 可在本机阅读 Markdown。可选 `--expect-revision` 必须是精确的公共固定提交。读取前要求独立批准的清单及摘要，不推断根目录。清单、四份回执任一缺失、不匹配或不符合固定语义断言，退出 2、`local_core=UNVERIFIED`，不生成部分通过结果。退出 0 只表示这些批准回执的本机摘要可以核实；输出不包含路径、回执正文或私有摘要。

- 后端场景按尝试、通过、原用例及本机追加分别核对，不把失败后重跑或已含的 Vue 入口叠加。涉及边界和值均从已批准的回执校验，不改业务数据。
- 附加门禁核对本机已记录的 C1/C2 前提、拒绝不写入、补记一次及清理；正常关闭不是历史 APP-02 首次 503 故障已解决的证据。
- 双端编译后入口与页面逻辑的文字回执分别列示，不相加。文字回执要求同一源码、配对清单摘要和独立批准的摘要片段；不从编译事件模拟推断真实微信登录或原生渲染。
- Docker 原入口、目标 TLS、真实微信、目标恢复回退、完整本地验收和发布保持未签收。所有外部授权标志保持假。自测只使用填造的隔离夹具，不读历史回执，不复现外部或业务故障。
