# 帧序 1.3.11 双平台安装与验收

本包包含 Windows x64 和 macOS Apple Silicon 组件。1.3.11 从安装目录的 fonts/ 加载字体。新版仍需在 Apple Silicon Mac 上复测。Intel Mac 没有预编译件。

## macOS

1. 解压到可写目录，在终端进入包含 Run.sh 的目录。使用原生 Python 3.11 或 3.12，安装带 libx264、AAC、zscale、tonemap、avfoundation 的 FFmpeg 和 ffprobe。若缺少滤镜，可用 `brew install ffmpeg-full`。Run.sh 优先选择 Homebrew 的 ffmpeg-full。保留根目录 fonts/ 下的两款 Noto 字体和许可证，无需向系统安装字体。
2. 依次执行以下命令。SDK 和 AI 依赖分别安装到 .venv、.ai，安装需要网络。需要本地重建时，先安装 Xcode 命令行工具，再运行 zsh native/macos/build.sh。

```sh
zsh Run.sh sdk
zsh Run.sh ai
zsh Run.sh verify
zsh Run.sh config
```

3. 豆包工作请运行 `zsh Run.sh doubao`，按[豆包工作接入](../README.md#豆包工作接入)更新同名连接器并验证。Codex 可运行 `zsh Run.sh connect` 后重启宿主。移动目录后重新生成配置。
4. 语音转写还需本地模型。自主编导需上传 Skill。默认不启用网页预览、录屏或去重。

## 验收随包字体

在全新解压目录测试，不带入旧的 runtime/fonts 或项目缓存。更新已有副本后需重启帧序进程。预编译库由 Python 在第一次查找字体前向 CoreText 注册随包字体，注册仅限当前进程。重建的原生库也会从自身所在目录查找 ../fonts/。两条路径保留实际选中字形对应文件的 OFL 指纹和元数据检查。

```sh
zsh Run.sh verify
.ai/bin/python -B -m unittest discover -s tests -p test_mac_fonts.py -v
.venv/bin/python -B zhenxuv_cli.py check
.venv/bin/python -B runtime/demo_client.py --test
```

确认 `fonts.sans` 为 Noto Sans SC，`fonts.serif` 为 Noto Serif SC，`font_glyphs` 中两个摘要不同，演示输出 PASS。若仅 mono 回退到已校验的黑体，可继续使用。若提示冲突，请检查同名字体及根目录字体是否完整，勿停用校验。可选重建后再跑上述检查。

若 `hdr_filters_ready` 为 false，检查输出的 ffmpeg 路径和缺失滤镜。该项只检查滤镜可用性，无法代替真实 HDR 出片。Windows 专用入口 Install.cmd、Connect-Stable.cmd、setup_local.py 和 connect_stable.py 不用于 Mac 安装。

## 一致性与差异

- 编导、时间轴、字幕、隐私遮罩、画中画、审片、增量返修、MP4 交付与独立剪映草稿共用 Python 代码。声音处理共用 C++ 源码。跨设备请用原始素材重新建立工程，避免迁移旧绝对路径与设备缓存。
- Windows 使用 GDI、系统 OCR、D3D11VA。macOS 使用 CoreText、Vision、VideoToolbox。即使相同字体，换行、字宽、文字识别结果和硬解性能也可能不同。可设置 FRAME_HDR_DECODE=cpu 比对色彩。
- 录制需明确授权。Mac 需授予录屏权限，目前仅接受单屏。按窗口标题录制需 Quartz、精确前台标题和相对窗口的物理像素区域。无法确认范围时停止。Windows 捕风记录仪检索依赖其本地历史源。Mac 缺少该源时会明确报告并继续扫描，不搜索文件、不伪造补录。
- 两端可生成独立可编辑草稿。Mac 写入本地剪映副本必须明确指定已存在的草稿根目录，关闭剪映后运行 zsh Run.sh install-local "/完整路径/可编辑草稿" "/完整路径/草稿根目录"。只新建副本。须另行验证剪映客户端打开、修改、导出。

## 对照测试

Windows 在安装 AI 依赖后运行 .ai\Scripts\python.exe -B verify_platform.py。Mac 使用上述 verify 命令。测试只使用合成信号和临时文件。两端核对四个工具集数量及 schema 摘要、中文绘字、OCR 数字 106、48,000 个立体声采样帧、30 帧视频、音画时长、BT.709 标记与 PyAV 解码。测试不包含真实语音转写、屏幕权限、真实 HDR 输入或剪映客户端。

实片验收时先在两台机器使用同一组原片、字体、转写与镜头方案，逐镜检查字幕、操作落点、打码范围、转场和口型。另用相同文案改一处字幕并删一句，比较返修前后的时长和音画同步。单独记录宿主自行决策产生的差异。
