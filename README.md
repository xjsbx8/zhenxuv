# zhenxuv 1.0.0 · Windows 用户版

官网：<https://www.zhenxuv.com>

支持豆包工作、Codex 等可连接本地 MCP（stdio）服务的 Agent。

## 开始使用

1. 完整解压到独立文件夹。准备 Python 3.11 或 3.12、FFmpeg 和 ffprobe。
2. 按使用的客户端连接。
   - **豆包工作**　运行 MCP-Config.cmd，在客户端的本地 MCP 配置中填入 zhenxuv.mcp.json 内的 command 和 args，传输方式选 stdio。
   - **Codex**　关闭客户端，运行 Connect-Codex.cmd 后重启。
   - **其他兼容 Agent**　运行 MCP-Config.cmd，按客户端格式使用生成的 JSON 或 TOML 示例。
3. 在对话里问「zhenxuv 怎么用」或「有哪些功能」。自主编导和自动混剪需要在当前会话上传并激活自己的编导 Skill。

## 常用入口

- Try-Live.cmd 可用内置素材体验工作台。
- Install-AI.cmd 安装可选语音识别环境。已有环境可设置 FRAME_AI_PYTHON 指向对应的 python.exe。
- Install-SDK.cmd 安装可选剪映草稿依赖。Rebuild-Draft.cmd 可根据已有工程计划生成新草稿。
- 将素材文件夹拖到 Batch-Scan.cmd 检测，或拖到 Batch-Repair.cmd 生成可修复音量问题的副本。
- Disconnect-Codex.cmd 可移除本工具管理的连接配置。

## 文件与升级

请保留 runtime 和 sample 两个目录。presets 存放可选品牌和调色预设。工作台界面文件为 monitor.html。
升级时先关闭宿主，保留原来的 Projects、MediaIndex 和 MediaIntelligence，按需复制到新版空目录。原视频需另行保留。

[批量复核](docs/批量复核.md) · [素材库与长期记忆](docs/素材库与长期记忆.md) · [商业批量混剪](docs/商业化批量混剪.md)

## 许可

源码采用 [PolyForm Noncommercial License 1.0.0](LICENSE)，**仅限非商业用途，严禁商用**。

个人学习、研究、试验、业余项目及非营利组织、教育机构、公共研究机构等非商业场景可使用；任何商业使用、商业分发或以此获利的行为均需另行获得作者书面授权。
