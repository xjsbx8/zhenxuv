# 帧序 · zhenxuv

把原片交给 AI，说说你想剪什么。帧序在本机整理素材、选择镜头、对齐口播和画面。看过预审图后，你可以继续改细节，满意了再导出。

[下载最新版](https://github.com/xjsbx8/zhenxuv/releases/latest)　·　[豆包工作接入](#豆包工作接入)　·　[Codex 接入](#codex-接入)　·　[使用手册](MANUAL.md)　·　[更新记录](https://github.com/xjsbx8/zhenxuv/releases)

## 第一次剪辑

附上视频，像平时跟剪辑师沟通一样说出你的想法。

> 帮我把这段口播和录屏剪成一条竖屏教程。开头先看效果，讲到哪一步就放哪一步的操作。只用我发的素材，先给我看预审图。

看过第一版，可以接着说「这里停久一点，让人看清按钮。后面那句重复了，删掉，其他地方别动。」

| 你手上的素材 | 帧序能帮你做什么 |
| --- | --- |
| 录了好几遍的口播 | 对照原话，找出重说、卡词和长停顿，保留自然的语气 |
| 几句口播、一组录屏和样片 | 在讲述之间穿插操作、案例和结果，提示还有哪些画面需要核对 |
| 一段旅行随拍 | 从画面里找选题，结合人物动作和情绪安排换景与留白 |
| 一条喜欢的参考片 | 分析镜头节奏和表现手法，再根据自己的素材选择能用的部分 |

帧序适合先把粗剪做出来。人物抠像、字幕断句、镜头衔接和隐私信息，发布前建议再看一遍。需要手动微调时，可以打开多轨工作台。

## 豆包工作接入

Windows 电脑版支持本地命令行调用。允许豆包工作执行本机命令和读写项目文件后，直接发送这句话。

> 豆包你好，帮我把 GitHub 上的 https://github.com/xjsbx8/zhenxuv 安装到 D 盘，装好后直接用。

本地自检通过后即可附上素材，无需导入 JSON。若新对话找不到帧序，告诉它安装目录即可。

豆包工作优先适配 **MiniMax M4**，也支持 DeepSeek V4.1 Flash 和 Kimi K3.2 Flash。模型在豆包工作里选择。

[本地安装与调用](docs/豆包工作本地安装.md) · [常见接入问题](docs/Doubao.md)

<details>
<summary>给 AI 助手的本地调用说明</summary>

用安装目录下的 `zhenxuv.cmd help` 核对参数。把用户原话和本次提供的素材交给 `frame_flow auto`，将请求写成 UTF-8 JSON 文件，再运行 `.\zhenxuv.cmd 任务.json`。沿用原 `job` 续接，查看 `review_files` 里的预审图，取得用户同意后再导出。寻找额外素材前先征得用户同意。

</details>

## Codex 接入

帧序通过本地 MCP 服务接入 Codex。首次使用请先按[快速开始](#-快速开始)安装帧序和依赖。已经装好帧序的用户可以直接连接。

1. 退出 Codex，打开帧序安装目录，按下表运行连接命令。
2. 重新打开 Codex，新建一个对话，发送下面的验证指令。

| 系统 | 连接 | 断开 |
| --- | --- | --- |
| Windows | 双击 `Connect-Codex.cmd` | 双击 `Disconnect-Codex.cmd` |
| Apple Silicon Mac | 在终端运行 `zsh Run.sh connect` | 在终端运行 `zsh Run.sh disconnect` |

> 请调用帧序的 frame_tools，执行 list，告诉我当前可用的工具有哪些。只验证连接，不读取素材。

看到 Codex 调用 `zhenxuv` 并返回工具列表后，就可以附上素材，试试[第一次剪辑](#第一次剪辑)。

连接脚本会在 Codex 的 `config.toml` 中写入帧序的服务路径。换了安装目录，请在新目录重新连接。断开后也需要重启 Codex。

## 🚀 快速开始

### Windows

准备 64 位 Python 3.11 或 3.12、FFmpeg 和 ffprobe。将[发行包](https://github.com/xjsbx8/zhenxuv/releases/latest)完整解压到可写的新目录，在该目录打开 PowerShell。

```powershell
.\Run.cmd local-install
.\zhenxuv.cmd check
```

首次安装需要联网。检查结果中的 `mode=local_cli` 和 `software_version`，确认版本与下载的一致。使用本地命令行时，`connector_verified=false` 属于正常情况。

### Apple Silicon Mac · Beta

准备原生 Python 3.11 或 3.12、FFmpeg 和 ffprobe。保留解压目录中的 `fonts/`，在含有 `Run.sh` 的目录运行以下命令。

```sh
zsh Run.sh sdk
zsh Run.sh ai
zsh Run.sh verify
```

Mac 字体注册和导出仍需更多实机验证。HDR 素材需要支持 zscale 和 tonemap 的 FFmpeg。详见[双平台安装与自检](docs/macOS.md)。

### 可选 MCP 连接器

需要在豆包工作中注册工具时，Windows 运行 `Connect-Doubao.cmd`，Mac 运行 `zsh Run.sh doubao`。按生成的说明配置 STDIO，在新对话中验证连接。

[豆包工作连接步骤](MANUAL.md#可选-mcp-连接器) · [其他客户端](MANUAL.md#-快速开始) · [开发文档](MANUAL.md#mcp-开发文档)

## 使用前了解

- 本地转写需准备 Faster-Whisper 模型。使用多轨工作台需安装 Node.js 22 或更高版本、FFmpeg 和 Chrome 或 Edge。
- 视频分析和渲染在本机完成。交给 AI 客户端的文字、图片和附件会按该客户端的数据规则处理。详见[隐私与数据安全](MANUAL.md#隐私与数据安全)。
- 升级时请保留旧安装目录和工程，先在新目录完成自检。

[常见问题](MANUAL.md#faq) · [功能介绍](功能介绍.md) · [贡献指南](MANUAL.md#贡献指南) · [GPL-3.0](LICENSE) · [第三方许可](MANUAL.md#许可)
