# Kimi K3.2 Flash · 本地剪辑配置

这是帧序的 MCP 工具配置。模型由宿主选用，不会创建云端账户、修改模型档位或把素材额外发送给 Kimi API。

## 如何连接

使用豆包工作内的 Kimi 模型时，先按[豆包工作接入](../README.md#豆包工作接入)操作，无需重复添加服务。下面的独立配置适用于其他宿主。

1. 解压到独立目录，按主 README 配置依赖。Windows 运行 `MCP-Config.cmd`，macOS 运行 `zsh Run.sh config`。
2. 在兼容 stdio 和图像工具结果的宿主中，使用生成的 `zhenxuv.kimi-flash.mcp.json`。若已有帧序服务，更新其 command、args 和 env 即可，避免同名重复注册。更换目录后重新生成配置。
3. 在宿主选择 K3.2 Flash。重连后让 Agent 查看帧序工具模式，应为 `kimi-flash`，初始显示 5 个工具。配置本身不能证明当前使用的是哪款模型。

通用配置会识别宿主提供的 `kimi-k3.2-flash` 或 `k3.2-flash` 标识。未提供模型时，Kimi Work、Kimi Code、kimi-cli 等客户端名称也会启用此预设。其他宿主只传客户端名称时，请选择上面的独立配置。可设置环境变量 `FRAME_TOOL_PROFILE=kimi-flash` 强制启用，或用 `core`、`full` 退出。若宿主无法热刷新工具列表，用 `full` 重连。

## 怎么用

- 发来实拍并说「剪成美妆电商实测，展示上妆动作和最后的遮盖效果，保留真实结论。」宿主将本轮要求传为 `user_request`，无自定义附件时启用内置电商编导。其他自主编导仍需用户上传 Skill。
- 普通口播附上素材和自己的 Skill。录屏证据不足时保留真人。原始证据图、字幕、隐私检查、审片和导出规格沿用原流程。
- 需要快剪、参考片、多方案或剪映草稿时，按需展开 standard。商品批量计划展开 catalog，普通编导展开 direction。完整工具通过 all 展开。

## 宿主调用约定

`frame_flash` 先 scan，收到 running 时只 wait 同一 job。收到 indexed 后看图核对行号与段落，direct 可提交原生 `brief` 对象或原有 `brief_json` 字符串，不能同时提供。审批、引用、选段、画面事实仍由宿主填写。格式错误先修正再提交同一 job。通过后检查 review 中的纠错、审片图和原声。完整调度记录保留在任务目录。对话重连后可用原 job 续接，自定义附件需传原文件。

## 本地验证范围

Windows 上通过模拟 MCP 宿主请求验证初始化、工具展开与收起、无效编号拦截、重连、真实口播扫描和渲染。初始化说明和工具列表合计按紧凑 JSON 的 UTF-8 字节数对比，不是模型 token 计费或实际端到端提速。两次独立转写的第 2 句入点相差 0.02 秒。使用相同索引和选段对比普通 Flash 与 Kimi 配置，287 帧视频和音频解码校验一致。尚未用 Kimi 客户端或 macOS 实机验收。

[官方模型说明](https://platform.kimi.com/docs/guide/kimi-k3-2-flash-quickstart) · [Kimi Code 模型标识](https://www.kimi.com/code/docs/kimi-code/whats-new.html)
