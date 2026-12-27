# 帧序 · zhenxuv

**让你的 AI Agent 成为视频剪辑师。**

从一堆原始素材，到一条完整的作品，只需要一次对话。

`v1.1.1` · `Windows` · `macOS Beta` · `MCP` · `Local-first` · `GPL-3.0`

[快速开始](#-快速开始) · [下载最新版本](https://github.com/xjsbx8/zhenxuv/releases/latest) · [功能介绍](功能介绍.md) · [使用示例](#-像跟剪辑师沟通一样) · [更新日志](https://github.com/xjsbx8/zhenxuv/releases)

官网：<https://www.zhenxuv.com>

帧序 zhenxuv 是一款基于 MCP 的开源本地智能视频剪辑引擎。
连接豆包工作、Codex 等支持 MCP 的 AI Agent，将拍摄的素材交给它，告诉它你想要什么样的视频。
AI Agent 负责理解你的创作意图，帧序负责执行剪辑。
无需额外配置大语言模型 API，即可利用宿主 Agent 已有的模型能力完成编导与剪辑。

> 以前，你需要学习如何使用剪辑软件。现在，你可以直接告诉 AI，你想拍一条什么样的视频。

---

## 💬 像跟剪辑师沟通一样

你可以直接这样说。

> 帮我把这个文件夹里的素材剪成一条抖音视频，重复和卡顿的地方删掉，讲到操作的时候展示对应的录屏，注意保护隐私。

或者：

> 参考我发你的这条优秀作品，学习它的剪辑节奏、构图和情绪表达，用我的素材重新创作一条。

学习一条教学参考片来剪自己的口播（1.1.1 默认新版排版）：

> 参考这条教学片的剪辑思路，先看完我拍的所有素材。讲到操作时用实拍示范，保留人物反应和现场原声，不加音效。先检查关键画面，最后只导出一版。

1.1.1 真人参考片标准流程（支持截图核对、对象登记与原话标题）：

> 用帧序的真人参考片流程，参考我给的教学片剪这组口播。先看人和动作，标题只从口播原话里选。讲到具体操作时核对我的截图，有足够证据再展示。对比时保留原图，反应镜头留给真人。先看关键帧，检查字幕、手指、隐私和结果顺序，通过后只出一版。

做电商带货也可以一句话开始（内置电商编导自动启用，无需另备 Skill）：

> 给上班族剪一条保温杯带货短片，开头先看有没有漏水。

甚至可以继续返修：

> 开头有点拖沓，前两秒先展示效果。第 15 秒的操作画面换一下，其他地方保持不变。

## 🎥 看看它能做什么

| 案例 | 看点 | 案例文档 |
| --- | --- | --- |
| 真人口播精剪 | 去除重复、卡词、停顿，智能运镜 | [真人口播精剪与人物抠像](docs/真人口播精剪与人物抠像.md) · [M15.4](docs/M15.4.md) · [M15.5](docs/M15.5.md) |
| 真人参考片 × 口播（1.1.1） | 原话标题、截图对象核对与原句绑定、多图对比、重复结论与未完句检查 | [1.1.1 版本说明](docs/1.1.1.md) · [1.1 标准流程](docs/1.1.md) · [M18.7](docs/M18.7.md) · [M18.8](docs/M18.8.md) |
| AI 工具教学 | 口播与录屏语义同步、成品前置 | [M11.9 操作教程与真人表演编导](docs/M11.9.md) · [M16.5](docs/M16.5.md) |
| 电商好物分享 | 内置电商编导、商品展示、情绪节奏、视觉包装 | [内置电商编导](docs/commerce.md) · [M12.8](docs/M12.8.md) · [创意编导](docs/创意编导.md) |
| 旅行与生活记录 | 音乐节拍、人物与景色、歌词联动 | [M13.1 旅行实拍](docs/M13.1.md) · [M13.4](docs/M13.4.md) · [M13.7](docs/M13.7.md) |

每个案例都可以查看对应的输入要求、用户指令与剪辑规则文档。真实成片与封面展示位约定见 [docs/showcase/README.md](docs/showcase/README.md)（在真实成片源文件上传前，不以合成或无关素材冒充实拍案例）。

<!-- SHOWCASE：待真实成片视频上传后，将上表补充为「封面图 + 点击播放」展示区，视频与封面放入 docs/showcase/ -->

## ✨ 核心能力

### 01 · 看懂你的素材

- 理解人物、动作、环境和画面变化
- 识别口播内容、操作过程和最终结果
- 跨素材语义匹配，按讲解内容找镜
- 识别重复口播、空白画面与加载等待，剔除无效片段
- 建立可跨项目复用的本地素材库

### 02 · 学习你喜欢的剪辑风格

上传一条你喜欢的参考视频，让 Agent 结合证据分析：

- 为什么在这里切镜？
- 为什么在这里放大人物？
- 为什么这句话需要留白？
- 为什么这个画面适合加入描边和文字？
- 怎样将这些创作手法迁移到新的素材？

支持通过自定义编导 Skill 沉淀个人风格和团队创作规范。1.0.8 起提供教学参考片「五态剥离」，区分讲师全屏、讲师画中画、后期标注覆盖与重播慢放，避免把教学辅助说明误学成成片风格；并可将拆解出的手法沉淀为可检索技法卡。`frame_variants` 支持 `reverse` 与 `migrate` 动作（另含修图对比 `probe_reveal` / `reveal`）。

参考片学习仍在持续优化；参考片中的产品、文案与观点不会自动变成当前素材的事实。参考素材仅用于观察学习，成片只使用本次工程素材。1.1.1 真人参考片流程在 Windows 本地已完成教学参考片回归与选镜修正局部测试（修正后尚未重剪整片），跨博主迁移、不同宿主整片效果和 macOS 实机表现仍需验证。

### 03 · 自主编导与智能剪辑

- 真人口播精剪与多次重拍择优
- 口播重说、卡词、断句与漏字检查
- 口播和录屏自动匹配与候选选镜（先检查字幕与画面冲突再渲染）
- 多方案创作与择优
- 情绪曲线与全片节奏规划
- 多图层合成与画中画
- 人物抠像、描边与空间运镜
- 字幕排版与视觉包装（常规基础口播字幕保持静态白字，避免花哨逐字动画）
- **1.1.1 真人口播参考片标准流程（默认启用新版排版）**：
  - 通过 `frame_flash` 的 `m18_observe` → `m18_preview` → `m18_perform` 三步完成；自动编排默认不加音效，默认不自动弹出浏览器。
  - **按原话选标题**：开场标题优先取口播原话短句，仅在有稳定单人脸、合适锚词且无冲突图层时出现；首句完整覆盖标题时不重复显示。
  - **截图核对与对象绑定**：在 `m18_observe` 的 `screens` 中按顺序传入最多 24 张 JPG/PNG（编号 `P01`–`P24`）；核对实图与摘要（`digests20`）后，在 `m18_preview` 顶层 `objects20` 中登记对象来源、身份、共同维度与前后状态（`before`/`step`/`after`），或用唯一口播原句 `quote` / `brief.evidence` 绑定截图，降低改稿错位。支持单图 `rect` 裁切与 `highlight` 高亮、双图同屏对比、三图「原图 / 过程 / 成品」展示（至少 1.2 秒）及可靠对齐时的滑动揭示；对比标签取自 `label` 或 `heading19`。
  - **保留证据与原声**：有合适演示素材时保留口播原声并自动寻找示范入点；缺少可靠动作时保留原镜头、不凭空补图；支持 RVM 人物与原景分层、10 层 Z 轴分层与可组合语义动作。
  - **版式切换**：`brief.presentation` 默认 `"auto"`（1.1 标准流程），传 `"classic"` 可沿用 M19 旧版式；普通 `scan/direct`、剪映草稿与既有导出保持原流程。
  - **1.1.1 选镜与空间修正**：自动选镜检查分句置信度、未完句、重复结论与收尾依据；参考片按原声逐词对齐，解码预取与源素材分析并行；图片对比纳入对象来源、身份与前后状态核对，支持跨镜头跟踪、多图空间组织、摄影机运动、材质与阅读时间控制。没有可靠语音时不补写对白，依据不足时保留实拍或提示复核（详见 [docs/1.1.1.md](docs/1.1.1.md)）。
- **M18.8 连续表演编排增强**：支持六维素材潜力分析与同句重拍聚类（`retake_clusters`）、九类手势「起势→峰值→收势」三阶段识别、人-手-商品跟踪（含 4.5s 遮挡重识别）、2–6 步连续动作链编排与空间互动文字；相关增强需在有效手势/情绪证据下触发，详见 [M18.8](docs/M18.8.md)。另有 M18.9/M18.10 实验版对话组合与自动候选逻辑，其边界与未验证项见 [M18.10](docs/M18.10.md)。

### 04 · 声音与音乐

- 人声处理：降噪、齿音、气息、低频与响度，可先试听后应用
- 配音和字幕驱动分镜
- 宿主语音生成能力协作：配音可由宿主 Agent 生成后交给帧序（引擎本身不自带声音克隆）
- 音乐节拍分析与画面联动
- 配乐在人声下自动闪避（ducking）
- 1.1.1 参考片自动编排默认不添加合成音效，保留纯净现场原声

### 05 · 自动审片与返修

- 检查口播与画面是否匹配
- 检查操作过程是否完整，缺镜先给出缺失位置
- 检查敏感信息和隐私区域
- 根据画面语义定位修改位置
- 局部增量渲染（`patch`）与断点恢复
- 先预审关键帧、遮挡提示与原声，确认后传 `approved=true` 正式导出；部分视觉效果已预合成进主轨，专业编辑器再次导出的字形与阴影可能与直出有差异

### 06 · 自由交付

- MP4 成片
- SRT 字幕
- 剪映可编辑草稿（独立草稿文件；向本地剪映目录写入需单独授权与验证）
- 决策记录与分层视觉工程（输出到专业剪辑编辑器，含独立图层与分轨音轨）
- 多比例输出：9:16 / 16:9 / 1:1 / 3:4
- 批量混剪与多版本生产（每批 1–30 版）

### 07 · 可视化精剪与多轨工作台

- **专业剪辑编辑器**：Windows 双击 `Open-Editor.cmd`，macOS 运行 `Open-Editor.command`。新建横竖屏工程，或在 Flash 口播配录屏完成后说「打开这条任务的专业剪辑」，在可视化界面里调整画面、录屏、字幕和混音，支持特效、转场、图层锁定、静音/隐藏、撤销/重做与本地逐帧导出 MP4（输出到 `Projects/Visual/工程号/outputs`）。也可由 Agent 调用 `frame_flash` 的 `editor`（默认只返回地址，明确要打开传 `show=true`）与 `editor_diff`（查看相对初始工程的修改）。
- **多轨精剪工作台**：在普通工程说「打开工作台」进入多轨精剪（默认不自动弹出）；双击字幕就地改字、按 `M` 打点、时间码定位、`Ctrl`/`⌘`+滚轮缩放、拖动吸附与 `Alt` 微调；口播配录屏支持候选 `picks` 选镜。
- 专业剪辑需 Node.js 22+、FFmpeg 与 Chrome 或 Edge，无需安装 npm 依赖；浏览器路径不标准时可设置 `ZHENXUV_BROWSER` 环境变量。注意：视频图层默认按静音画面处理，需要原声请另加音轨；编辑器单独导出不会反向覆盖 Flash 时间轴。详见 [M17.5](docs/M17.5.md) 与 [M17.6](docs/M17.6.md)。

## 🧠 它是如何工作的？

```mermaid
flowchart TD
    A["用户自然语言需求"] --> B["豆包工作 / Codex / AI Agent"]
    C["参考视频与编导 Skill"] --> B
    B --> D["帧序 zhenxuv MCP"]
    D --> E["本地素材理解"]
    E --> F["智能编导与分镜决策"]
    F --> G["画面合成与声音处理"]
    G --> H["成片审查"]
    H -->|需要修改| I["局部增量返修 patch"]
    I --> H
    H -->|审核通过| J["MP4 / SRT / 剪映草稿 / 分层工程"]
```

### 为什么选择帧序？

| 特性 | 帧序 zhenxuv |
| --- | --- |
| 自然语言控制 | 支持 |
| 使用已有 Agent 的模型能力 | 支持（豆包工作 / Codex / Kimi 等） |
| 额外配置大模型 API | 无需 |
| 本地视频处理与渲染 | 支持 |
| 自定义编导 Skill | 支持（非电商自主编导必需） |
| 参考视频风格学习 | 支持，持续优化 |
| 剪映工程交付 | 支持 |
| 局部增量返修 | 支持（`patch` 局部重绘） |
| 可视化多轨精剪 / 专业编辑器 | 支持（基于 Kanvis Studio 改造） |
| MCP 工具 | 70 个（1.1.1 实测 `tools/list`：core 27 / flash 11 / kimi-flash 5 / full 70；豆包、Kimi 客户端名命中紧凑适配时首屏为 5 个） |
| 平台 | Windows x64（已本机验证）/ macOS Apple Silicon（Beta） |
| 使用许可 | GPL-3.0（开源，允许商业使用；分发软件需按 GPL-3.0 提供源码） |

## 🚀 快速开始

<details>
<summary><b>Windows 安装</b></summary>

1. 从 [Releases](https://github.com/xjsbx8/zhenxuv/releases/latest) 下载发行包 ZIP 并完整解压到有写入权限、空间充足的新目录（当前解压目录名为 `zhenxuv-1.1.1`）。保留 `runtime`、`models`、`art`、`sample`、`presets` 和 `fonts`。建议使用 64 位 Windows 与 Python 3.11 或 3.12。
2. 安装 FFmpeg 和 ffprobe，加入 PATH，或将两个 EXE 放进程序根目录下的 `bin`。在终端运行 `ffmpeg -version`、`ffprobe -version` 可检查 PATH。
3. 按需安装依赖（命令脚本可能联网安装 Python 包，建议先装依赖再配置客户端）：
   - `Install-AI.cmd`：本地转写、教程混剪、跟踪与抠像（创建 `.ai`）；已有环境可设置 `FRAME_AI_PYTHON` 为对应 `python.exe` 绝对路径。中文口播默认读取本机 Faster-Whisper `small`，需先准备权重（离线识别读取当前用户的 Hugging Face 缓存）。
   - `Install-SDK.cmd`：剪映草稿支持（安装到 `.venv`），安装后重新生成 MCP 配置并重启宿主；实机打开、编辑与导出另需兼容的剪映客户端。
   - `Open-Editor.cmd`：打开专业剪辑编辑器（需 Node.js 22+、FFmpeg、Chrome 或 Edge）。
   - 录屏文字与隐私预检：启用 Windows OCR 对应语言包，允许程序访问本地临时图；OCR 被拒绝时先排查系统权限与语言包。
   - 中文字体：`fonts/` 已内置 Noto Sans SC、Noto Serif SC（SIL OFL-1.1），无需另装即可用于 1.1.1 排版流程。
4. 进入对话后只连接一个服务实例。问「帧序怎么用，列出我能做的剪辑类型」，收到文字帮助即可确认连接。

</details>

<details>
<summary><b>macOS 安装（Beta）</b></summary>

> 本版包含 Apple Silicon 原生组件，已在 Windows 上核对 Mach-O 架构、动态库导出及模拟 Darwin 分支的 MCP 参数，尚未在 Mac 上实机执行验收；Intel Mac 没有预编译件。详见 [docs/macOS.md](docs/macOS.md)。

1. 解压到可写目录，在终端进入包含 `Run.sh` 的目录（使用 `zsh` 调用脚本，不依赖解压工具保留执行位）。使用原生 Python 3.11 或 3.12，安装带 `libx264`、AAC、`zscale`、`tonemap`、`avfoundation` 的 FFmpeg 和 ffprobe；包内已内置 Noto Sans SC / Noto Serif SC，也可按需安装 JetBrains Mono。
2. 依次执行（SDK 与 AI 依赖分别安装到 `.venv`、`.ai`，需要网络）：

   ```sh
   zsh Run.sh sdk
   zsh Run.sh ai
   zsh Run.sh verify
   zsh Run.sh config
   ```

   需要本地重建原生组件时，先安装 Xcode 命令行工具，再运行 `zsh native/macos/build.sh`。
3. 在豆包工作导入生成的 `zhenxuv.flash.mcp.json` 或 `zhenxuv.mcp.json`（二选一）。Codex 运行 `zsh Run.sh connect` 后重启宿主。移动目录后重新生成配置，不要复用从其他电脑拷贝来的绝对路径。
4. 平台差异与本地草稿写入：macOS 使用 CoreText、Vision、VideoToolbox（Windows 为 GDI、系统 OCR、D3D11VA），换行、字宽、OCR 结果与硬解性能可能不同，可设 `FRAME_HDR_DECODE=cpu` 比对色彩；Mac 录屏需授予录屏权限，目前仅支持单屏。Mac 向本地剪映副本写入草稿需先关闭剪映，并明确指定已存在的草稿根目录：`zsh Run.sh install-local "/完整路径/可编辑草稿" "/完整路径/草稿根目录"`（只新建副本；客户端打开、修改、导出需另行验证）。

</details>

<details>
<summary><b>接入豆包工作</b></summary>

1. 双击 `MCP-Config.cmd`（macOS 为 `zsh Run.sh config`）。
2. 使用生成的 `zhenxuv.flash.mcp.json` 中的 `command`、`args` 和 `env` 新建本地 stdio 服务，或按客户端支持的方式直接导入该 JSON 配置。
3. 豆包工作连接时（`zhenxuv.flash.mcp.json` 或默认配置）命中紧凑适配预设，1.1.1 实测首屏 5 个工具（其余通过 `frame_tools` 按需展开）；非豆包/Kimi 命名的客户端使用 `flash` 预设首屏 11 个工具；`core` 标准预设首屏 27 个工具。可显式设置 `FRAME_TOOL_PROFILE=core`、`flash`、`kimi-flash` 或 `full`。
4. 配置包含本机绝对路径；移动目录后重新生成。不要同时注册两个同名服务。

</details>

<details>
<summary><b>接入 Codex</b></summary>

1. 退出 Codex。
2. 运行 `Connect-Codex.cmd`（macOS 为 `zsh Run.sh connect`），然后重启 Codex。
3. 脚本在 Codex 的 `config.toml` 中管理 `[mcp_servers.zhenxuv]` 配置区块（含 `tool_timeout_sec = 1800`）；需要移除时运行 `Disconnect-Codex.cmd`（或 `zsh Run.sh` 对应断开逻辑），不要手工改动无关区块。

</details>

<details>
<summary><b>接入 Kimi Code</b></summary>

1. 运行 `MCP-Config.cmd`（macOS 为 `zsh Run.sh config`）生成 `zhenxuv.kimi-flash.mcp.json`。
2. 在 Kimi Code 的 MCP 配置中使用该文件（要求兼容 stdio 和图像工具结果；不要与已有帧序服务同名重复注册。`kimi-flash` 预设同样兼容 Kimi Work、kimi-cli 等客户端名称）。
3. 在 Kimi Code 中选择 K3.2 Flash 模型并重启；连接后工具模式应为 `kimi-flash`（初始 5 个工具，其余功能按需展开）。也可设置 `FRAME_TOOL_PROFILE=kimi-flash` 强制启用。
4. 模型由宿主选用（`K3.2 Flash` 是模型，`Kimi Code` 是客户端），帧序不会创建云端账户、修改模型档位或把素材额外发送给 Kimi API；Kimi Code 与 macOS 实机尚未完成验收。详见 [Kimi-Flash 配置说明](docs/Kimi-Flash.md)。

</details>

<details>
<summary><b>接入其他 MCP 客户端</b></summary>

1. 运行 `MCP-Config.cmd`（macOS 为 `zsh Run.sh config`）。
2. 按宿主要求使用 `zhenxuv.mcp.json` 或 `zhenxuv.toml.example`；不支持整份导入时按 `command`、`args`、`env` 字段填写。
3. 配置包含本机绝对路径；移动目录后重新生成。若客户端不支持工具列表热刷新，重连后请核对首屏工具数量。

</details>

<details>
<summary><b>上传编导 Skill</b></summary>

**除电商创作外，启动自主编导必须在当前对话提供你自己的编导 Skill**，程序不会替你生成、搜索或默认套用。支持三种形式：

- 含唯一 `SKILL.md` 的 ZIP
- 独立 Markdown 文件
- 带 `name` 与 `instructions` 字段的帧序 JSON

在对话中上传并说明用它来剪这条视频，Agent 会引用文件中的编导要求并通过 `frame_skill` 为当前工程激活。**电商带货除外**：内置电商编导会在明确电商意图下自动启用（你上传的编导 Skill 始终优先，说「不要使用电商模式」可关闭）。素材查看、指定位置剪切、手动编辑和导出可以独立使用，不需要 Skill。详见下方 [Skill 开发指南](#skill-开发指南)。

</details>

<details>
<summary><b>完成第一次剪辑</b></summary>

1. 运行 `Try-Live.cmd`（macOS 为 `zsh Run.sh demo`）调用 `sample/` 内置示例素材体验自检，确认环境与连接；或运行 `Open-Editor.cmd`（macOS 为 `Open-Editor.command`）打开专业剪辑编辑器。
2. 把素材（口播、录屏、图片或文件夹路径）和你的编导 Skill 发给 Agent（非电商自主编导需带 Skill）。
3. 直接说出你想要的视频：比例、时长、用途、禁止项。
4. Agent 先给出计划或审片版；查看审片拼图或预览，检查语句、动作、结果、隐私和片尾，确认后再渲染母版或导出剪映草稿。

可以直接复制的提示词：

```text
这是我的口播和录屏素材，以及我的编导 Skill。请剪一条 9:16 竖屏教程：开头 2 秒先展示成品效果，删掉口误和加载空白，操作画面与口播对齐，注意保护画面里的隐私信息。先给我审片版。
```

</details>

<details>
<summary><b>准备事项与依赖对照表（补充）</b></summary>

| 需求 | 准备工作 |
| --- | --- |
| 本地转写、教程混剪、跟踪与抠像 | 运行 `Install-AI.cmd` 创建 `.ai`。已有环境可将 `FRAME_AI_PYTHON` 设为对应 `python.exe` 绝对路径。依赖清单见 `runtime/requirements-ai.txt` |
| 中文口播自动分句 | 教程默认读取本机 Faster-Whisper `small`。安装 Python 包后还需预先准备权重。离线识别读取当前用户的 Hugging Face 模型缓存；请用同一系统用户安装依赖与启动宿主 |
| 录屏文字与隐私预检 | 启用 Windows OCR 对应语言，允许程序访问本地临时图。OCR 被拒绝时先排查系统权限与语言包（macOS 使用 Vision） |
| 剪映草稿 | 运行 `Install-SDK.cmd`，安装后重新生成 MCP 配置并重启宿主。实机打开、编辑和导出另需兼容的剪映客户端并单独验证 |
| 中文视觉包装 | 包内 `fonts/` 已附 Noto Sans SC 与 Noto Serif SC（[黑体 OFL](fonts/OFL.txt) / [宋体 OFL](fonts/OFL-Serif.txt)）。1.1.1 流程会校验字体、授权与字符清单：标题缺宋体字形时使用已核验黑体或放弃强调，正文缺字提示修改。使用其他字体时请确认已获授权，避免方框或截断 |
| 内置本地自检 | 在 Windows 安装 AI 依赖后可运行 `.ai\Scripts\python.exe -B verify_platform.py`；macOS 运行 `zsh Run.sh verify`（核对工具集数量/schema 摘要、中文绘字、OCR、音画帧数与色彩标记等，使用合成信号，不含真实转写或剪映客户端） |

</details>

## 使用案例

| 场景 | 内容 | 文档 |
| --- | --- | --- |
| 1.1.1 真人参考片标准流程 | 新版排版默认开启、`objects20` 对象核对与原句 `quote` 绑定截图、多图对比、重复结论与未完句检查 | [1.1.1 版本说明](docs/1.1.1.md) · [1.1 标准流程](docs/1.1.md) · [M18.7](docs/M18.7.md) |
| 真人口播精剪 | 删口误、口播重说检查、抠像与人物背后排版、时间轴返修 | [M15.4](docs/M15.4.md) · [M15.5](docs/M15.5.md) · [M15.6](docs/M15.6.md) · [真人口播精剪与人物抠像](docs/真人口播精剪与人物抠像.md) |
| 口播 + 录屏教学 | 操作步骤对齐、成品前置、缺失提示、同稿纠错 | [M11.9](docs/M11.9.md) · [M16.1](docs/M16.1.md) · [M16.5](docs/M16.5.md) |
| 电商好物与试用 | 内置电商编导、达人电商短片、情绪节奏、视觉包装 | [内置电商编导](docs/commerce.md) · [M12.8](docs/M12.8.md) · [M14.3](docs/M14.3.md) · [创意编导](docs/创意编导.md) |
| 旅行与生活记录 | 实拍、多图层、创意文字、音乐卡点 | [M13.1](docs/M13.1.md) · [M13.2](docs/M13.2.md) · [M13.4](docs/M13.4.md) · [M13.7](docs/M13.7.md) |
| 参考片学习 | 逐段分析参考片、风格与手法迁移 | [M12.1](docs/M12.1.md) · [M12.2](docs/M12.2.md) · [M14.1](docs/M14.1.md) |
| 商业批量混剪 | 同款多开头 1–30 版、批量体检与统一音量 | [商业化批量混剪](docs/商业化批量混剪.md) · [批量复核](docs/批量复核.md) |
| 修图对比演示 | 教学示范显影、画布往返与成片核验 | [M12.5](docs/M12.5.md) · [M12.6](docs/M12.6.md) |
| 原创 IP 角色 | 小熊情景表演、口型与动作衔接 | [M11.3-IP](docs/M11.3-IP.md) · [M11.4](docs/M11.4.md) |
| 手动精剪与二次创作 | 多轨精剪工作台、专业剪辑编辑器分层调整与 MP4 导出 | [M17.5](docs/M17.5.md) · [M17.6](docs/M17.6.md) |
| 操作取证与录屏补录 | 按授权补录、仅索引新增录屏、捕风历史 OCR 检索 | [M16.6](docs/M16.6.md) · [M16.7](docs/M16.7.md) · [M16.8](docs/M16.8.md) |

### 更多可复制提示词（按场景）

**配音或真人口播加录屏：**
> 按这份 Skill 做一条竖屏教程。自己判断前两秒应该展示什么，操作与口播同步。先出预览，告诉我还有哪些步骤缺画面。

（有真人素材时保留自然讲述；独立配音可直接作为 `speakers` 输入；如需严格按既有字幕与停顿剪，另附同版 SRT 并指定配音分镜。无需手动标记录屏入点、坐标或切点。）

**真人电商或娱乐：**
> 这条是本人实拍，另一条是讲解型参考片。看看她怎么做动作提示、哪里留白，按我的素材重新决定。看不到商品的地方别放大，先给我看审片版。

**商业素材与配音：**
> 按同版配音和字幕挑选产品演示镜头，核实每一步动作与结果。缺镜就列出来。通过审片后导出剪映分轨草稿。

**三方案择优与返修：**
> 用同一套素材给出三个剪法，比较开头、叙事和证据，选出最清楚的一版。只给入选版出母版。

> 继续刚才的工程，保留真人开场，关闭 IP。本条修改不用记住。返回实际复用镜头和耗时。

## Skill 开发指南

编导 Skill 是你自己的创作方法论，决定「怎么剪、为什么这样剪」。除电商带货可自动启用内置电商编导外，自主编导只执行你提供的 Skill，不会替用户生成或默认套用；你上传的编导附件始终优先于内置电商编导。

- **写什么**：用途与比例、镜头职责、节奏与留白原则、字幕与包装边界、禁用元素、审片标准与验收方法。
- **怎么写**：可参考 [M11.9 编导规则与验收方法](docs/M11.9.md)、[M14.2 剪辑技法库](docs/M14.2.md)、[M11.8 反馈记忆](docs/M11.8.md) 与 [M14.1 参考片反推](docs/M14.1.md)。
- **怎么用**：在对话中上传 Skill，由 `frame_skill` 为当前工程激活与审计；每次授权只对当前任务生效。
- **个人偏好**：可在审片和返修中明确确认后写入本机偏好，可查看、撤销或忘记；单条任务的特殊修改明确说「本条」则不会写入长期偏好。

## MCP 开发文档

- **传输与入口**：本地 stdio MCP 服务，入口 `agent.py`（以 `python -B -u agent.py` 启动），由宿主客户端启动；`serverInfo` 为 `name: zhenxuv`、`version: 1.1.1`。
- **工具数量（1.1.1 实测 `tools/list`）**：共 70 个 MCP 工具（含 `frame_flow` 多步调度与 `frame_dedup` 按需去重）。首屏工具数：`core`（标准）27 个、`flash` 11 个（当客户端名匹配豆包/Kimi 或提供对应 Flash 模型标识时自动启用紧凑适配，首屏切换为 5 个）、`kimi-flash` 5 个、`full` 全量 70 个。`功能介绍.md` 的工具索引表列出 68 个条目，未单列 `frame_dedup`、`frame_flow`，以运行时实测 70 个为准。
- **按需展开**：通过 `frame_tools` 的 `help`、`list`、`expand`、`collapse` 获取文字说明或展开分组（如 `group="audio"`、`group="all"`）。
- **工作流调度**：普通与 Flash 模式均可通过 `frame_flow` 查询工具、预检和执行多步任务。
- **1.1.1 真人参考片创作流（不增加工具总数）**：通过 `frame_flash` 的 `m18_observe`（传 `speakers`、`reference`、`skill_path` 与可选 `screens`，运行中用 `wait` 查询）→ `m18_preview`（传观察任务 `job` 与原 Skill；省略 `shots` 自动编排，并在顶层 `objects20` 登记已核对的图片对象，或用 `brief.evidence` 按原句绑定截图）→ `m18_perform`（确认预审后传 `job`、同一 Skill 与 `approved=true`；手动模式传回相同 `shots`）执行。素材、字体或分镜变化需重新核对。以下为 `m18_preview` 部分字段示意（另需传 `action`、`job`、`skill_path`，摘要值取自观察结果 `digests20`，编号与原话须换成本次工程真实内容）：

  ```json
  {
    "brief": {"presentation": "auto", "seconds": 30},
    "objects20": [
      {
        "id": "original", "source": "P01", "digest": "<P01摘要>",
        "subject": "同一张街景照片", "aspect": "暗部亮度", "role": "before",
        "seen": "店铺橱窗下方偏暗", "label": "原图",
        "quote": "看一下前后变化", "visible": true, "privacy": "clear"
      },
      {
        "id": "edited", "source": "P02", "digest": "<P02摘要>",
        "subject": "同一张街景照片", "aspect": "暗部亮度", "role": "after",
        "seen": "同一橱窗下方的砖纹清晰可见", "label": "调整后",
        "quote": "看一下前后变化", "visible": true, "privacy": "clear"
      }
    ]
  }
  ```

  两张图应有足够共同结构供系统核对，同一张图裁两次不能证明发生了变化。`quote` 在校字后入选的字幕中须唯一（忽略标点与分页），定位整镜而非镜内某一帧；用对象原话 `quote` 绑定时不再重复放入 `brief.evidence`。只有看过实图、确认主体可见并已处理隐私后才能使用示例中的可见性与隐私设置。自动模式（省略 `shots`）与手动分镜（显式传 `shots`）二选一；手动引用须在 `proof19` 中给出匹配的 `source` 和 `object_id`，并登记对应 `objects20`。完整参数与边界见 [docs/1.1.md](docs/1.1.md)。
- **其他关键工具/动作**：`frame_variants`（含 `reverse`、`migrate`、`probe_reveal`、`reveal`）、`frame_flash`（`scan`/`direct`/`patch`/`editor`/`editor_diff`）。
- **参考文档**：[功能介绍 · MCP 工具索引](功能介绍.md#mcp-工具索引) · [1.1 标准流程](docs/1.1.md) · [M11.7 Flash 接入](docs/M11.7.md) · [M15.4 真人口播与录屏](docs/M15.4.md) · [M16.1 统一任务调度](docs/M16.1.md) · [M17.5 多轨精剪与选镜](docs/M17.5.md) · [M17.6 专业剪辑](docs/M17.6.md) · [M18 场景合成](docs/M18.md) · [M18.7 口播创作](docs/M18.7.md) · [1.1.1 版本说明](docs/1.1.1.md) · [M18.8 连续视觉编导](docs/M18.8.md) · [M18.10 实验版](docs/M18.10.md) · [M19 历史排版说明](docs/M19.md) · [双平台安装与自检](docs/macOS.md)

## 性能测试

> 以下为既有验收时的实测记录（引自 M16.2），并非统一硬件跑分，不能代表所有素材和设备的耗时；1.0.7 至 1.1.1 未附新增同口径端到端整片计时。当前版本也尚未完成豆包工作 DeepSeek V4.1 Flash 实机整片计时。

测试输入：9 条手机原片、3 条原始录屏与 1 条重新布局片段；本地 Python + stdio MCP Flash 工具集；未启动豆包模型与剪映客户端，也没有同机串行对照，因此不提供「加速倍数」。

| 阶段 | 耗时 |
| --- | ---: |
| 启动、鼠标片段准备、导入、冷索引与转写 | 80.02 秒 |
| 比对新旧转写、核对分镜与修正重叠提交 | 65.98 秒 |
| 正式提交到初版审片返回 | 84.08 秒 |
| 调音、删句和定格合并返修 | 5.37 秒 |
| 抽帧检查、定位旧编号错套和准备换画（期间另测恢复） | 111.60 秒 |
| 换画至最终文件生成 | 31.55 秒 |
| 复核换画与音视频时长 | 10.56 秒 |

- 首个审片版 235.45 秒，最终文件 378.60 秒，含最后核对约 389.16 秒（额外恢复测试与审片时间有重叠，勿重复相加）。
- 中断恢复：首个分片封存后中断，0.42 秒后重启并复用 281 帧，含中断总计 99.67 秒；恢复后音视频压缩流哈希与正常结果一致。
- 完整记录见 [M16.2 并行执行与故障恢复](docs/M16.2.md)；报告字段与真实端到端计时方法见 [M11.7](docs/M11.7.md)、[M16.9](docs/M16.9.md) 与 [M16.10](docs/M16.10.md)。
- 查看单次本地阶段耗时：运行 `Flash-Report.cmd`（macOS `zsh Run.sh flash-report`）。请区分模型等待、转写、渲染与人工复核时间，不要把编码耗时当成全流程时间。

## 隐私与数据安全

- **本地处理**：转写、OCR、缓存、合成与渲染均在本机完成，原始素材不会被修改，批量修复与打码输出独立副本。
- **宿主边界**：宿主 Agent 会接收完成任务所必需的字幕、证据图和工具结果；其后续存储与处理取决于你使用的客户端与模型，处理敏感资料前请核实宿主设置，额外敏感区域请明确要求遮挡（`quote`/独立证据图不能覆盖隐私图层或文档保护）。
- **按需授权**：视频去重默认关闭，仅在本次明确指令下执行并另存副本；录屏与历史检索需要明确授权；默认不弹出网页预览、不自动录屏。
- **工程文件**：工程目录可能包含原始路径、截图、音轨与转写，不宜直接公开或提交到 Git（工程目录保留在本地，请勿提交到 Git 仓库）。
- **联网行为**：安装脚本（`Install-AI.cmd`、`Install-SDK.cmd`、`Run.sh sdk/ai`）与模型缺失时会联网下载 Python 包或模型权重；MCP 配置脚本只在本机写入隔离的宿主服务配置块，不会把配置发送到外部服务器；剪辑过程本身无云端转码或素材上传。

## 平台兼容性

1.1.1 在 Windows 本地已对母婴教学参考片做回归，复现完整分析的 181 段讲解和 24 组候选示范；此前 17 条美妆实拍首跑出现的重复表达和结尾误识别问题，后续修正已通过局部测试，但尚未重新剪辑整片。未完成全部 126 项跨场景验收、整片盲评、macOS 实机及豆包工作各模型的全流程复测；跨博主迁移与不同宿主（含豆包工作内 DeepSeek、Kimi 不同模型）的整片效果仍需验证。详见 [docs/1.1.1.md](docs/1.1.1.md)。

| 平台 | 状态 | 说明 |
| --- | --- | --- |
| Windows x64 | ✅ 已本机验证 | 使用 `.cmd` 脚本；GUI 合成依赖 GDI、系统 OCR、D3D11VA；Python 3.11 / 3.12 |
| macOS Apple Silicon | 🧪 Beta（待实机验收） | 包内提供 arm64 原生组件，已核对 Mach-O 架构、动态库导出与模拟 Darwin 参数，尚未在 Mac 实机执行；使用 `zsh Run.sh` 安装与自检 |
| macOS Intel | ❌ 暂不支持 | 无预编译件；源码编译 `native/macos/build.sh` 路径未经实机验证 |
| Linux | — | 当前发行包未包含 Linux 原生组件（Python 服务入口可在 Linux 启动查看工具列表，但不属于受支持交付平台） |

跨设备使用请用原始素材重新建立工程，避免迁移旧绝对路径与设备缓存。即使字体相同，macOS 与 Windows 的换行、字宽、文字识别结果和硬解性能也可能不同。

## 输出位置、任务状态与升级说明

**在哪里找结果**

工程默认保存在程序目录的 `Projects` 下，以工具返回的 `project`、`revision`、`file` 和草稿路径为准；Flash 任务另有 `job` 字段。预览一般为 540p，竖屏母版通常为 1080×1920（具体取决于所用入口）。要让 Agent 给你看画面，可要求返回审片拼图；只想打开可视化工作台时，主动说「打开工作台」或「打开这条任务的专业剪辑」。

**任务返回状态含义**

| 状态 | 含义与处理方式 |
| --- | --- |
| `running` | 任务仍在执行，使用原 `job` 继续调用 `wait` 或查询状态 |
| `prepared` | 需要 Agent 查看取证画面并回传事实后才能继续 |
| `blocked` | 存在缺镜、色彩、权限或冲突提示，先按提示处理，**不要反复新建相同工程** |
| `review_required` | 已生成审片版本，仍需人工核对后才能正式导出 |
| `proof_only` | 仅限审片，不作为最终交付母版；审片拼图不能替代连续播放与听辨 |

**安全升级与迁移流程**

1. 先关闭宿主客户端，保留旧版本目录与原始素材，不要直接覆盖旧目录。
2. 将新版 ZIP 解压到一个全新的文件夹。
3. 按需备份并迁移旧目录中的 `Projects`、`MediaIndex`、`MediaIntelligence`、`ReferenceLibrary`（旧工程和用户配置保留在原目录）。
4. 在新目录重新生成 MCP 配置（`MCP-Config.cmd` 或 `zsh Run.sh config`）并重启宿主，在新工程中试剪验证。
5. 若打开旧任务时提示引擎版本或素材签名变化，请按提示重新准备工程，避免覆盖历史工程。

## 默认编导行为规则（1.0.3 起沿用）

以下默认行为规则自 1.0.3 确立并在当前版本继续生效：

- 教程区分预告、上传、切换、操作、结果与一般讲述。开头优先给出相关实操，避免挪用结尾的完整成品。重复成品按同一主体合并，保留原声。
- 找到持续变化后再看切换前后的页面。若只有目标页、前后状态相同，或画面被隐私预检拦截，会要求 Agent 重新选镜。能定位短控件文字时轻推近，上传照片时保留界面。
- 独立配音走覆盖式画面。缺镜先报告，不让空白主轨进入渲染。已有定时字幕可走单独的 `frame_narrative` 路径。
- 真人表演根据语速、相邻动作和语气减少重复反应、突然推近与情绪堆叠。参考片中没有证据支持的手法可以不用；参考片中的暂停讲解与重放段落不参与自动示范选择。
- 具体图片、色彩授权、叠图比例、抽帧频率、产品词和时间码只对当次任务生效。个人长期偏好继续由用户明确确认。画面文字、字幕、抠像与动效最终仍需结合原片证据人工核对。

## Roadmap

- [ ] macOS 实机验收与 Intel Mac 构建验证
- [ ] Kimi Code 客户端实机与端到端验收
- [ ] 豆包工作 DeepSeek V4.1 Flash 实机整片计时
- [ ] 参考片学习与风格迁移持续优化（含跨博主迁移、不同宿主模型整片验证）
- [ ] 继续完善人声与配乐处理（声音生成与克隆由宿主能力提供）
- [ ] 更多 MCP 客户端接入体验与英文版深度文档
- [ ] 上传真实案例成片与封面到 `docs/showcase/` 并补充上手视频教程

## FAQ

<details>
<summary><b>需要自己配置大模型 API 吗？</b></summary>

不需要。帧序复用豆包工作、Codex 等宿主 Agent 已有的模型与看图能力，不额外调用云端大模型。

</details>

<details>
<summary><b>支持哪些平台？</b></summary>

Windows x64 已本机验证；macOS Apple Silicon 为 Beta，尚未实机验收；Intel Mac 暂未提供预编译件。详见上方 [平台兼容性](#平台兼容性)。

</details>

<details>
<summary><b>看不到某个工具怎么办？</b></summary>

对 Agent 说「展开音频工具」或「查看全部功能」，也可以通过 `frame_tools` 的 `help` / `list` / `expand` / `collapse` 获取说明或分组工具。若客户端不支持工具热刷新，请重连后再核对。

</details>

<details>
<summary><b>为什么需要上传编导 Skill？</b></summary>

除电商创作外，自主编导严格按你提供的 Skill 执行，避免千篇一律的模板；内置电商编导可在电商意图下自动启用，你的 Skill 优先。素材查看、指定位置剪切、手动编辑与导出不依赖 Skill；详见 [Skill 开发指南](#skill-开发指南)。

</details>

<details>
<summary><b>连接中断或任务中断了怎么办？</b></summary>

Flash 模式用原 `job` 查询或继续等待；教程流程用原 `project` 查 `status`，需要时带原 Skill 恢复。授权与任务进度分别管理，不要反复新建相同工程。

</details>

<details>
<summary><b>剪映草稿可以直接打开吗？无法打开怎么办？</b></summary>

需要先运行 `Install-SDK.cmd`（macOS 为 `zsh Run.sh sdk`）并安装兼容的剪映客户端。渲染成功、Agent 审片、人工确认与剪映客户端导出是四个独立状态。若无法打开，请保留原目录和素材，检查 SDK、草稿路径及客户端版本；可用 `Rebuild-Draft.cmd` 按已有工程计划重建草稿（Mac 写入本地剪映目录见快速开始 macOS 说明）。

</details>

<details>
<summary><b>缺少转写模型或提示找不到 small 权重？</b></summary>

安装 `Install-AI.cmd` 只会安装 Python 包，不会替你下载模型权重。请核对宿主实际使用的 Python 环境、运行用户和 `small` 权重缓存位置（当前用户的 Hugging Face 模型缓存），确保安装依赖与启动宿主使用同一系统用户。

</details>

<details>
<summary><b>口播步骤对不上录屏画面怎么办？</b></summary>

让 Agent 查看三帧截图及实际成片。若缺少点击前画面或上下文不连续，补录一段同时包含入口和完成状态的连续录屏，而不是只靠零散截图。

</details>

<details>
<summary><b>为什么只生成了预览，没有出正式母版？</b></summary>

查看任务返回的质量和色彩报告。源素材缺少必要色彩信息时，仅对明确授权的素材进行确认，不能沿用上个项目的决定；处于 `review_required` 或 `proof_only` 状态时，需完成审片确认。

</details>

<details>
<summary><b>想撤销已记住的个人偏好怎么办？</b></summary>

让 Agent 查看已保存的偏好，撤销最近一次保存或忘记指定字段。若只想让修改对当前这一条任务生效、不写入偏好，请明确说「本条」。

</details>

<details>
<summary><b>发行包里包含和未包含哪些素材与组件？</b></summary>

**包含**：`runtime` 运行时与双平台原生组件、`models` 下 5 个内置模型权重（RVM 人物抠像 `rvm_mobilenetv3_fp32.onnx`、`hand_landmarker.task`、`face_landmarker.task`、`efficientdet_lite0.tflite`、`interactive_segmentation.task`）、`fonts` 下开源字体 Noto Sans SC 与 Noto Serif SC、`editor` 专业编辑器、`skills` 内置电商编导 Skill，以及 `sample/`、`art/`、`presets` 演示与预设资源。

**不包含**：你的私人素材、私人编导 Skill、个人偏好库、FFmpeg / ffprobe、Faster-Whisper 语音识别权重（`small`）以及剪映客户端。安装和使用时请分别核实模型、依赖、参考片与音乐的授权范围（特别见下方许可中的 [RVM 说明](docs/真人口播精剪与人物抠像.md)）。

</details>

<details>
<summary><b>怎么用教学参考片剪我的真人口播？</b></summary>

在对话里提供你的口播素材、教学参考片和你的编导 Skill（电商场景可用内置电商编导），以及允许展示的截图（可选），说「参考这条教学片的剪辑思路剪我的素材」。Agent 会通过 `frame_flash` 依次执行 `m18_observe`、`m18_preview`、`m18_perform`：先核对预审画面与原声，确认后再出 MP4、决策记录和可视化分层工程。1.1.1 默认使用新版排版，自动编排不加音效。详见 [1.1 标准流程](docs/1.1.md)、[1.1.1 版本说明](docs/1.1.1.md) 与 [M18.7](docs/M18.7.md)。

</details>

<details>
<summary><b>电商带货也要准备编导 Skill 吗？</b></summary>

不需要。明确说出商品推广、好物分享、电商实测等意图时会自动使用内置电商编导；你上传的 Skill 优先，说「不要使用电商模式」即可关闭。详见 [电商带货编导](docs/commerce.md)。

</details>

<details>
<summary><b>专业剪辑打不开或无法导出？</b></summary>

确认已安装 Node.js 22+、FFmpeg，以及 Chrome 或 Edge。浏览器路径不标准时，把环境变量 `ZHENXUV_BROWSER` 设为浏览器可执行文件绝对路径。避免多个编辑器同时写同一工程；视频图层默认静音，原声需另加音轨。详见 [M17.6 专业剪辑](docs/M17.6.md)。

</details>

<details>
<summary><b>可以商用吗？</b></summary>

可以。项目自研代码与整体发行采用 GPL-3.0，允许商业使用、修改与再分发，**仅交付剪辑成片（如 MP4）或提供云端服务、不分发软件副本时，不触发开源义务**。但如果你把帧序软件本身（源码、安装包或编译后的程序）分发给别人，接收方有权按 GPL-3.0 继续使用、修改和再分发，你需向其提供对应的完整源码并保留许可证与第三方版权声明。详见下方「许可」。

</details>

## 贡献指南

- 欢迎通过 [GitHub Issues](https://github.com/xjsbx8/zhenxuv/issues) 反馈问题、提交使用场景与改进建议。
- 提交 Issue 或日志前，请移除原始素材、截图、转写、私人编导 Skill 与本机绝对路径。
- 仓库目前由个人维护，Pull Request 请先通过 Issue 沟通；合并的贡献默认随项目以 **GPL-3.0** 许可发布（第三方原有组件保持其各自许可；若后续推出闭源商业双许可版本，外部贡献的再许可安排需在合并前单独确认）。
- 开发与调试可参考 [功能介绍](功能介绍.md)、[MCP 工具索引](功能介绍.md#mcp-工具索引) 与 [平台自检](docs/macOS.md)。

## 许可

本项目自研代码及整体发行许可统一采用 [GNU General Public License v3.0（GPL-3.0）](LICENSE)（OSI 批准的开源许可证），**允许商业使用**。

主要条款：

- **允许商用，分发软件需开源**：你可以自由使用、修改、集成和销售软件。若向他人分发帧序的软件副本（源码、安装包或编译后的可执行程序），须按 GPL-3.0 授权整体，向接收方提供对应的完整源码、附许可证副本并保留版权声明，接收方同样有权修改和再分发。
- **成片与网络服务不受源码约束**：用帧序剪辑输出的 MP4 等作品归素材与创作者所有，不适用 GPL-3.0；仅通过云端服务提供剪辑能力、不对外分发软件副本时，不触发源码提供义务。
- **修改与再分发**：修改过的文件需注明修改，不得向接收方强加与 GPL-3.0 冲突的限制条款；软件按「现状」提供，不附带担保。

**第三方组件、模型与字体**

仓库内原有的第三方许可证文本与版权声明均完整保留（位于 `docs/`、`skills/`、`editor/`、`fonts/` 对应文件），分发时请一并保留。以下组件与模型均能与 GPL-3.0 兼容共存或作为独立数据/外部程序使用；MIT、BSD、ISC、OFL 等宽松或专用组件保持其原许可声明：

| 组件 | 说明与许可 |
| --- | --- |
| RVM MobileNetV3 ONNX | 内置人物抠像模型（`models/rvm_mobilenetv3_fp32.onnx`），来自 [RobustVideoMatting](https://github.com/PeterL1n/RobustVideoMatting)，上游代码与预训练权重为 **GPL-3.0**，与本项目许可一致。另见 [RVM 使用说明](docs/真人口播精剪与人物抠像.md) |
| MediaPipe 模型（`hand_landmarker.task`、`face_landmarker.task`、`interactive_segmentation.task`） | 内置手部、面部/视线与交互式分割模型，据 [docs/M18.md](docs/M18.md) 许可清单为 Apache-2.0（与 GPL-3.0 兼容）；商用前建议核对上游模型卡片 |
| `efficientdet_lite0.tflite` / RapidOCR / UForm3 | 通用实物检测与文字核验组件，上游为 Apache-2.0 |
| 随包字体（`fonts/`） | Noto Sans SC、Noto Serif SC 采用 **SIL Open Font License 1.1**（专用开源字体许可，允许免费商用与嵌入文档/作品，但字体文件本身不得单独售卖，修改字体需改名），全文见 [fonts/OFL.txt](fonts/OFL.txt) 与 [fonts/OFL-Serif.txt](fonts/OFL-Serif.txt) |
| 随包演示与预设素材（`sample/`、`art/`、`presets/`） | 供内置演示（`Try-Live.cmd`）与功能自检使用，不代表客户案例；若用于对外商业成片，请自行核实其中素材授权范围 |
| pypinyin | 中文拼音处理，MIT 许可，见 [docs/pypinyin-LICENSE.txt](docs/pypinyin-LICENSE.txt) |
| Kanvis Studio、OpenCut Classic、adu-motion-video | 多轨时间轴部分函数与专业剪辑编辑器改造自 [Kanvis Studio](https://github.com/Kanvis-chen/kanvis-studio-3.0)，上游代码及外部动效包为 MIT，保留 [MIT 许可](docs/Kanvis-LICENSE.txt) 与 [第三方声明](docs/Kanvis-THIRD-PARTY.md) |
| 前端打包依赖（`editor/`） | 见 [editor/NOTICE.txt](editor/NOTICE.txt)：含 MIT、Apache-2.0、ISC（如 `lucide-react`）、BSD-2-Clause、BSD-3-Clause 等宽松许可组件；MCP 包处于 MIT 向 Apache-2.0 过渡混合期，其文档贡献声明为 CC-BY-4.0（保留署名与原声明文本） |
| 内置电商编导 | `skills/douyin-ai-commerce-skill.zip` 采用 [MIT 许可](skills/douyin-ai-commerce-skill-LICENSE.txt) |
| Python 运行依赖（pip 安装） | `faster-whisper`、CTranslate2、ONNXRuntime 为 MIT；`pyJianYingDraft`、RapidOCR、MediaPipe 与 OpenCV 代码为 Apache-2.0；PyAV、NumPy 为 BSD-3-Clause；Pillow 为 MIT-CMU；matplotlib 为 PSF 类许可，均与 GPL-3.0 兼容并遵循各自上游条款 |
| 未随包分发的外部软件与资源 | FFmpeg / ffprobe（LGPL-2.1+，开启 `--enable-gpl` 的构建则含 GPL，请用户自行安装且勿分发 `--enable-nonfree` 构建）、Faster-Whisper `small` 语音识别权重（MIT，需本机准备）、剪映客户端（专有商业软件，仅生成互操作草稿）、用户自备素材与音乐（权利归原作者），使用前请核实各自授权 |

---

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [功能介绍](功能介绍.md) | 按任务选择入口、从素材到交付与 70 个 MCP 工具索引 |
| [案例成片展示](docs/showcase/README.md) | 真实成片与封面的展示位、文件约定 |
| [macOS](docs/macOS.md) | 帧序 1.1.1 双平台安装与验收（Windows / macOS） |
| [M18](docs/M18.md) | M18.1–M18.2　场景化多图层合成与参考片逆向创作 |
| [M18.7](docs/M18.7.md) | M18.4–M18.7　真人口播创作流程与字段 |
| [1.1.1](docs/1.1.1.md) | 1.1.1　版本说明、选镜修正与验证范围 |
| [1.1](docs/1.1.md) | 1.1.1　真人口播参考片标准流程与参数示例（新版排版） |
| [M19](docs/M19.md) | M19.1–M19.2　历史排版说明（旧版参考，当前以 1.1 标准流程为准） |
| [M18.10](docs/M18.10.md) | M18.9 + M18.10　对话组合与自动候选实验版（含验证边界） |
| [M18.8](docs/M18.8.md) | M18.8　表演理解与连续视觉编导引擎增强说明 |
| [M17.5](docs/M17.5.md) | M17.5　多轨精剪和口播选镜 |
| [M17.6](docs/M17.6.md) | 1.0.7　专业剪辑（可视化编辑器） |
| [commerce](docs/commerce.md) | 电商带货编导（内置） |
| [Kimi-Flash](docs/Kimi-Flash.md) | Kimi Code 客户端本地剪辑配置（kimi-flash 预设，配合 K3.2 Flash 模型） |
| [Kanvis-THIRD-PARTY](docs/Kanvis-THIRD-PARTY.md) | 第三方声明（Kanvis Studio 及上游组件） |
| [风格迁移](docs/风格迁移.md) | M03　用一条成片指导新素材 |
| [叙事剪辑](docs/叙事剪辑.md) | M04　叙事剪辑 |
| [证据复核](docs/证据复核.md) | M05　叙事剪辑的画面复核 |
| [画面变化语义](docs/画面变化语义.md) | M06　画面变化语义 |
| [自动指标识别](docs/自动指标识别.md) | M07　自动找出计数区域 |
| [跨界面指标识别](docs/跨界面指标识别.md) | M08　跨界面指标识别 |
| [配音融合剪辑](docs/配音融合剪辑.md) | M09　配音、参考片和画面叙事 |
| [真人口播精剪与人物抠像](docs/真人口播精剪与人物抠像.md) | M10.3　真人口播精剪与人物抠像 |
| [人物背后排版](docs/人物背后排版.md) | M10.3　人物背后排版 |
| [自主视觉编导](docs/自主视觉编导.md) | M10.4　自主视觉编导 |
| [动作编导](docs/动作编导.md) | M10.5　表演与动作编导 |
| [空间跟踪](docs/空间跟踪.md) | M10.6　手势与空间编排 |
| [创意编导](docs/创意编导.md) | M11.1 多图层合成与 M11.2 叙事决策 |
| [M11.3-IP](docs/M11.3-IP.md) | M11.3-IP　小熊情景表演 |
| [M11.3-验收](docs/M11.3-验收.md) | M11.3　豆包工作验收 |
| [M11.4](docs/M11.4.md) | M11.4　小熊说话和动作衔接 |
| [M11.4.1](docs/M11.4.1.md) | M11.4.1　参考片理解与真人优先 |
| [M11.5](docs/M11.5.md) | M11.5　多方案创作、自动择优与视觉复审 |
| [M11.6](docs/M11.6.md) | M11.6　本地工程增量渲染 |
| [M11.7](docs/M11.7.md) | M11.7　豆包工作与 DeepSeek V4.1 Flash 试剪 |
| [M11.8](docs/M11.8.md) | M11.8　反馈记忆和讲解式参考片 |
| [M11.9](docs/M11.9.md) | M11.9　操作教程与真人表演编导 |
| [M12.1](docs/M12.1.md) | M12.1　逐段学习参考片 |
| [M12.2](docs/M12.2.md) | M12.2　参考片风格与真人回切 |
| [M12.5](docs/M12.5.md) | M12.3–M12.5　操作取证、复审和复用 |
| [M12.6](docs/M12.6.md) | M12.6　从教学示范到人像显影 |
| [M12.7](docs/M12.7.md) | M12.7　教学参考片自主迁移 |
| [M12.8](docs/M12.8.md) | M12.8　真人电商试用短片 |
| [M13.1](docs/M13.1.md) | M13.1　旅行实拍 |
| [M13.2](docs/M13.2.md) | M13.2　多图层旅行合成 |
| [M13.3](docs/M13.3.md) | M13.3　旅行短片创意文字 |
| [M13.4](docs/M13.4.md) | M13.4　实唱旅行剪辑 |
| [M13.5](docs/M13.5.md) | M13.5　实唱听校及音乐配镜 |
| [M13.6](docs/M13.6.md) | M13.6　中文歌曲与实拍旅行自动剪辑 |
| [M13.7](docs/M13.7.md) | M13.7　长镜头快速索引 |
| [M14.1](docs/M14.1.md) | M14.1　从剪辑示范到新口播 |
| [M14.2](docs/M14.2.md) | M14.2　剪辑技法库 |
| [M14.3](docs/M14.3.md) | M14.3　全片节奏与情绪设计 |
| [M15.4](docs/M15.4.md) | M15.1–M15.4　真人口播与录屏 |
| [M15.5](docs/M15.5.md) | M15.5　原素材局部重绘 |
| [M15.6](docs/M15.6.md) | M15.6　时间轴返修 |
| [M16.1](docs/M16.1.md) | M16.1　统一任务调度与按需去重 |
| [M16.2](docs/M16.2.md) | M16.2　并行执行与故障恢复 |
| [M16.3](docs/M16.3.md) | M16.3　画中画换画迁移与成片核验 |
| [M16.4](docs/M16.4.md) | M16.4　跨录屏检索与主动审片 |
| [M16.5](docs/M16.5.md) | M16.5　口播重说检查 |
| [M16.6](docs/M16.6.md) | M16.6　Filee 拖动转换 |
| [M16.7](docs/M16.7.md) | M16.7　操作候选与实机补录 |
| [M16.8](docs/M16.8.md) | M16.8　捕风记录仪 OCR 历史检索 |
| [M16.9](docs/M16.9.md) | M16.9　Flash 性能与一致性 |
| [M16.10](docs/M16.10.md) | M16.10　Flash 编导与 HDR 合成 |
| [配音分镜](docs/配音分镜.md) | 配音和字幕驱动分镜 |
| [快剪与参考片](docs/快剪与参考片.md) | 短片快剪与参考片学习 |
| [批量复核](docs/批量复核.md) | 商业素材批量技术复核 |
| [素材库与长期记忆](docs/素材库与长期记忆.md) | 智能素材库与跨项目长期记忆 |
| [商业化批量混剪](docs/商业化批量混剪.md) | 商业化批量混剪 |

官网：<https://www.zhenxuv.com>
