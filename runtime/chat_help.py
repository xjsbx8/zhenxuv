"""Read-only Chinese answers for the host chat. No project, paths or uploads needed."""
import re
import unicodedata


# Title, search phrases, how it works, copyable request, associated tools.
TOPICS = (
    ('开始和找回工程', '入门 第一次 导入 打开工程 找回 恢复工程 工作台 播放 进度 工程编号 项目编号 素材文件',
     '把视频或文件夹发给 Agent，说明哪些是口播、录屏和补充画面。可以先看素材清单。继续旧项目时，按名称或工程编号查找，打开后核对版本。',
     '先列出这个文件夹里的视频，告诉我哪些适合做口播和演示，先别剪。',
     'open import projects status inspect monitor playback'),
    ('自动剪辑和编导 Skill', '怎么剪 剪一条 自动剪辑 自动剪 自主剪辑 自主编导 编导 skill 技能 口播 初剪 一键剪辑 分镜 智能剪辑 m09',
     '把素材和自己的编导 Skill 文件发到当前对话，说明受众、时长、比例和要保留的内容。Agent 会先为当前工程激活附件，再选镜、出分镜和审片稿。切换工程或重连后需要重新激活。没有 Skill 也能查看素材、按指定时间剪切和导出。',
     '按我上传的 Skill，把口播和录屏剪成 30 秒竖屏教程。前两秒展示结果，保留人物小窗，先给我预览。',
     'skill autocut direct evidence apply decide'),
    ('口播与录屏对齐', '对齐 同步 录屏怎么剪 口播和录屏 口播录屏 录屏 演示 步骤 空白 加载 视频理解 操作过程 搜索结果 画面匹配 讲到哪 ocr',
     '提供口播和录屏，说明重点操作及最终结果。可以先核对屏幕文字、操作前后画面和时间点。自动编排需上传编导 Skill。证据不足的步骤可保留讲解者并标出疑点。',
     '核对讲解和录屏，找出点击、输入和出结果的时间点，标出空白和加载区间。',
     'understand steps match ocr scenes'),
    ('隐私打码', '打码 隐私 模糊联系人 马赛克 遮挡 遮住 微信 手机号 账号 脱敏 联系人 聊天记录',
     '指出哪条录屏、什么内容需要遮挡，以及生效时段。先扫描并预览，再确认应用。页面会滚动时可要求动态跟随。自动检测可能漏掉短暂出现的信息，分享前要复核。',
     '只柔化微信左侧联系人列表，跟着窗口移动。右侧聊天内容保持清晰，先给我看预览。',
     'redact'),
    ('字幕和文字剪辑', '字幕 转写 转录 错别字 错字 文本剪辑 文字剪辑 逐字 停顿 口误 气口 重说 重复句 srt asr',
     '可用已有字幕，或在本地语音识别环境就绪后转写。只改字幕时明确保留原声。要删掉整句话时，先核对带时间的原话和前后句，查看剪切范围后再提交。误删可恢复。',
     '删掉第二次重复的那句话，别截断前后词。字幕保持单行静态，位置放在画面高度约 74%。',
     'transcribe transcript text_edit text_restore'),
    ('按时间剪辑和返修', '时间轴 手动剪 指定时间 裁剪 剪掉 切掉 截取 剪切 删除 撤销 重做 修剪 返修 多轨 历史版本 复原',
     '说明用原片时间还是成片时间，给出起止点和要保留的音轨。可以先看改动范围、确认后再改，也可以撤销或重做一次编辑。按明确指令剪切无需编导 Skill。',
     '只保留原片第 4 秒到第 18 秒，保留原声。先列出剪点，等我确认。',
     'timeline cut edit history'),
    ('构图、运镜和包装', '构图 运镜 画中画 小窗 人脸 模糊背景 背景 放大 缩小 标注 箭头 聚光灯 视觉 包装 字体 品牌 鼠标 关键帧 跟踪 比例 横屏 竖屏',
     '说明画面比例、人物和录屏的位置，以及需要强调的按钮或区域。可看构图样例、跟踪鼠标、按时间设置运镜，或检查字幕和小窗是否遮挡操作。',
     '做成 9:16，横屏录屏铺在原片模糊背景上，右上角保留人脸。点击时只放大一次。',
     'layouts motion track style attention aesthetics'),
    ('人声和音乐', '人声 声音 音频 音量 降噪 响度 配乐 音乐 静音 音效 踩点 节拍 bgm',
     '先选一小段试听处理前后的差别，再决定是否应用到整条。可调整人声、分析音乐节拍或指定静音。默认不额外添加配乐和点击音效。',
     '试听前 10 秒的人声轻度降噪，保留环境声，不加音乐和音效。',
     'voice sound'),
    ('素材库和长期记忆', '素材库 检索 找素材 搜素材 收藏 记忆 用过 复用 排除 偏好 历史记录 跨项目 素材管理 去重',
     '给素材库取名并指定要索引的目录。可按标签、已有转写和使用记录找片段。绑定工程后保存时间轴会更新使用记录。收藏、排除和偏好需明确指定。使用历史仅涵盖该库记录的工程。',
     '在商业素材库找还没用过的产品特写，给我看缩略图和原片时间，先别混剪。',
     'index find memory'),
    ('商业批量混剪', '批量 批量混剪 批量剪辑 批量出片 混剪 商业化 多版本 开头 重复率 同款 试吃 批量生成 投放 多达人 ab测试 a/b campaign',
     '上传编导 Skill，指定素材库、产品、款式、镜头顺序和版本数。先核对标签与区间，再生成计划。每批最多 30 版，可限定共用原片时长比例，或固定中段和结尾只换开头。缺料时先看缺口。中断后可凭父工程和批次号继续。',
     '同款键盘做 3 版，只换开头，固定轴体特写和整机结尾，允许共用后半段。先给我选镜表。',
     'campaign mix'),
    ('批量检查素材', '批量检查 批量体检 批量复核 批量检测 批量纠错 批量修复 批量扫描 黑帧 黑屏 静帧',
     '指定一个本机目录，先扫描该目录直接包含的视频，查看黑帧、静帧和音量等技术提示。需要时再生成可修复音量问题的副本。遇到疑点要看对应时间段。',
     '检查这个目录下的视频，按文件列出异常时间和原因，只扫描，不做修复。',
     'batch'),
    ('审片和画面纠错', '审片 质检 检查成片 复核成片 检查视频 口播截断 截断 断句 连贯 连续性 穿帮 错位 画面不对 质量检查',
     '指出需要检查的时间段或问题。可抽看渲染后的画面，对照原话、删减记录、音画时间和操作结果，先列问题再决定如何返修。自主重编需要已激活的编导 Skill。',
     '检查成片第 13 秒附近有没有截断说话，核对开头有没有误放后面的句子，先给我证据。',
     'review quality continuity autopilot'),
    ('色彩和调色', '色彩 颜色 调色 偏色 发灰 色差 hdr sdr bt709 色域 曝光',
     '先检查原片色彩标记并比较画面。标记缺失或冲突时先预览，由你确认具体素材的色彩解释后再生成母版。调色可以先看前后对照。',
     '检查哪些素材缺少色彩标记，告诉我分别影响哪些导出，先不要改。',
     'color grade'),
    ('预览、导出和剪映', '导出 剪映 草稿 分轨 交付 母版 渲染 成片 mp4 1080 预览 导入剪映 保存视频',
     '先看预览并核对字幕、打码和音画。确认后可生成 MP4、有字幕时的 SRT，或独立剪映草稿。需要继续编辑时说明要分轨。复杂效果可能预合成，实际可编辑性需在目标客户端核对。',
     '先出竖屏预览。等我确认后，再导出 1080p MP4、字幕和独立可编辑剪映草稿，不安装到客户端。',
     'render finish draft'),
    ('体验示例', '样例 示例 体验 演示项目 演示工程 demo 试用',
     '没有素材时，可单独新建演示工程，体验构图、运镜、文字剪辑或视觉包装。切换前先记下当前工程编号。',
     '新建一个示例工程，给我看看不同构图如何展示人物和录屏。',
     'demo showcase motion_demo text_demo style_demo'),
    ('工具和连接', '连接 连接不上 工具找不到 工具不见了 看不到工具 工具列表 工具组 调用工具',
     '支持豆包工作、Codex 等可连接本地 MCP（stdio）服务的 Agent。豆包工作可运行 MCP-Config.cmd，按 zhenxuv.mcp.json 中的 command 和 args 配置本地 stdio 服务。Codex 请先关闭客户端，运行 Connect-Codex.cmd 再重启。服务启动时先提供常用工具，专业工具可由 Agent 按需展开。重新连接后编导授权需重新激活。',
     '列出 zhenxuv 当前可用的工具组，说明哪些功能需要先上传编导 Skill。',
     'tools'),
)


def norm(value):
    return re.sub(r'[\s，。！？?!：:·\-]+','',unicodedata.normalize('NFKC',value).casefold())


def guide(topic):
    title,_,steps,example,_=topic
    return f'**{title}**\n\n{steps}\n\n可以这样说\n\n> {example}'


def start():
    return """**zhenxuv 快速上手**

支持豆包工作、Codex 等可连接本地 MCP（stdio）服务的 Agent。直接发素材，说清想要的结果。你可以先选一句试试。

- **看素材**　「帮我找出录屏里操作成功的画面，先别剪。」
- **剪一条**　「按我上传的编导 Skill 剪成 30 秒竖屏，讲到哪一步就展示哪一步。」
- **做多版**　「同款产品做 3 个不同开头，后半段保持一致，先给选镜计划。」
- **改成片**　「只检查第 13 秒有没有截断口播，其他地方先不动。」

自主编导和自动混剪需要你上传编导 Skill。查素材、按指定时间剪切和导出已有工程可以直接问。

想看完整菜单就问「有哪些功能」，也可以问「怎么打码」「怎么导出剪映」。"""


def answer(query,tools):
    """Only return curated text and public schema fields. Do not echo the user's input."""
    q=norm(query[:600])
    if (re.search(r'官网|官方网站|官方网址|网址|officialwebsite',q)
            and not re.search(r'不要|不用|不需要|别|不想|不问|无需|禁止|隐藏|不说|不提|不显示|不提供|不发|不要说',q)
            and (re.fullmatch(r'(?:(?:/help|帮助|请问|查看|访问|打开|请|给我|发我|提供|发一下|zhenxuv|的))*(?:官网|官方网站|官方网址|网址|officialwebsite)',q)
                 or re.search(r'(?:官网|官方网站|网址).*(?:在哪|哪里|多少|是啥|怎么打开|是什么|怎么进|怎么访问|地址|链接|发我|给我)|(?:请给|请发|发我|给我|提供|告诉我).*(?:官网|网址|官方网站)',q))):
        return 'zhenxuv 官网 https://zhenxuv.com'
    if re.search(r'支持哪些(?:平台|客户端|agent|宿主|模型|软件)|支持什么平台|适配哪些|哪些客户端|哪些agent|怎么接入|怎么连接|如何连接|怎么配置|支持豆包|支持codex|豆包工作.*(?:支持|接入|连接|配置)|codex.*(?:支持|接入|连接|配置)|豆包工作能用|codex能用',q) or q in ('豆包工作','豆包','codex'):
        return guide(TOPICS[-1])
    if q in ('','help','/help','帮助','/帮助','怎么用','使用帮助','新手','新手入门','入门','使用说明','快速上手','使用教程','新手教程','教程'):
        return start()
    # A tool name is optional. Most people ask about a task in their own words.
    for name in sorted(tools,key=len,reverse=True):
        if name in q:
            topic=next((row for row in TOPICS if name[6:] in row[4].split()),None)
            spec=tools[name]['inputSchema']
            fields=', '.join(spec.get('required',[])) or '无固定必填项'
            actions='、'.join(spec['properties'].get('action',{}).get('enum',[]))
            return ((guide(topic)+'\n\n' if topic else '')+
                    f'工具 {name} 的必填参数为 {fields}。'+
                    (f'可选操作有 {actions}。各操作另有输入要求。' if actions else ''))
    if any(term in q for term in ('全部工具','所有工具','工具清单','工具大全')):
        return '\n'.join(f'- **{row[0]}**　'+ '、'.join('frame_'+k for k in row[4].split()) for row in TOPICS)
    if any(term in q for term in ('全功能','所有功能','完整功能','全部功能','完整菜单','功能大全','功能列表','功能清单','功能一览')) or q in ('菜单','目录','/helpall','all','功能'):
        return '**zhenxuv 功能菜单**\n\n'+'\n'.join(f'- **{r[0]}**　{r[3]}' for r in TOPICS)+'\n\n自主编导和自动混剪需要上传编导 Skill。可以按功能名继续问。'
    scores=[]
    for i,row in enumerate(TOPICS):
        words=[norm(w) for w in row[1].split()]+[norm(row[0])]
        hits={w for w in words if w in q}
        if not hits:continue
        # Prefer an operation over its context, e.g. 录屏怎么打码.
        primary={'打码','遮住','截断','导出','转写','降噪','撤销','调色','混剪','对齐','同步','分轨','找回','返修','字体','小窗','剪掉','静音'}
        generic={'录屏','口播','素材库','成片','演示','剪辑','怎么剪','历史版本','字幕','视频','批量','连接'}
        score=max(6 if w in primary else 1 if w in generic else min(len(w),5) for w in hits)
        scores.append((-score,-len(hits),i))
    if scores:
        best=sorted(scores)
        return guide(TOPICS[best[0][2]])
    if any(t in q for t in ('哪些功能','能做什么','能干什么','什么功能','能做啥','有什么用','都能干啥','有哪些用法','功能有哪些','能做哪些事','能做点什么','能做些什么','可以做什么','能干嘛','功能介绍','有什么能力')):
        return answer('全功能',tools)
    return start()
