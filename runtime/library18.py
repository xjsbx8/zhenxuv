"""M18.2 Design-System Technique Library (Eyecannndy / ShotDeck / Apple-Material Motion Tokens).

Every technique stores:
- intent (创作目的)
- when_applicable (适用条件)
- required_evidence (所需素材与机器可核验条件)
- choreography (执行方式、图层 Z 序与缓动 Token)
- forbidden_when (禁用条件与机器否决项)
- fallback_plan (替代方案)
- cross_domain_map (跨品类自主迁移映射：母婴电商 / AI工具教学 / 真人娱乐 / 旅行)
- provenance (参考片来源、示范与讲解时间码、逆向参数与置信度)
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import sqlite3
import uuid
from tokens18 import TECHNIQUE_TAXONOMY


SEED_TECHNIQUES = [
    {
        'id': 'tech-spatial-pullback-01',
        'slug': 'spatial_pullback_reveal',
        'name': '主体稳定、环境后退 (Spatial Z-Pullback)',
        'taxonomy': 'spatial_parallax',
        'taxonomy_label': TECHNIQUE_TAXONOMY['spatial_parallax'],
        'intent': '制造前后景空间拉扯与心理冲击，在数字/结论抛出瞬间迅速抓住观众注意力并腾出人物背后视觉排版空间',
        'when_applicable': '数量揭示（如“这7个”“三种方法”）、价格悬念对比、意外结果揭晓、核心观点转折',
        'triggers': ['数字', '数量', '价格', '这7个', '七个', '三种', '方法', '居然', '概率', '回购', '第一', '唯一'],
        'required_evidence': {
            'person_matte_min': 0.14,
            'person_matte_max': 0.88,
            'min_duration_s': 1.1,
            'requires_object': False,
            'requires_hand_motion': False,
        },
        'choreography': {
            'actions': ['person_isolate', 'bg_pullback', 'behind_giant_type'],
            'z_layers': ['L01_bg', 'L02_fill', 'L03_env_text', 'L05_person', 'L06_outline', 'L09_caption'],
            'easing_token': 'expo_punch',
            'duration_frames': 12,
            'bg_scale_from': 1.28,
            'bg_scale_to': 1.00,
            'subject_stabilize': True,
            'sound_role': 'air_whoosh_soft',
        },
        'forbidden_when': {
            'predicates': ['severe_face_occlusion', 'background_unfillable', 'solemn_serious_tone'],
            'description': '人物面部被大面积遮挡、原背景边缘残缺无法环境延展补全、或严肃科普/致歉/负面风险告知语境',
        },
        'fallback_plan': {
            'actions': ['detail_focus', 'token_emphasis'],
            'description': '保持原景不强行抠像，改用 1.08x 轻微景别推进或直接切换至实物证据镜头配侧边胶囊强调词',
        },
        'cross_domain_map': {
            'mother_baby_ecommerce': '“反复回购的这7个”：人物抠像稳定，环境快速后退，背后出现数量大字',
            'ai_tool_tutorial': '“7个隐藏实用功能”：主讲人与录屏背景分层后撤，背后浮现功能编号',
            'live_entertainment': '“7种离谱经历”：人物定格微描边，场景反差压暗后退突出荒诞数字',
            'travel_vlog': '“7个必去宝藏机位”：旅人与风景产生 Z 轴视差展开，地名融入远景层',
        },
        'provenance': {
            'source': 'mother_baby_reference_0312',
            'demo_span': [190.82, 192.80],
            'explain_span': [193.50, 203.18],
            'teacher_summary': '人物抠像之后保持不动，整个背景画面快速往后一蹿，产生强烈视觉拉扯与心理冲击',
            'confidence': 0.92,
        },
    },
    {
        'id': 'tech-emotional-3beat-02',
        'slug': 'emotional_three_beat',
        'name': '情绪三段式推拉 (3-Beat Emotional Snap)',
        'taxonomy': 'rhythmic_3beat',
        'taxonomy_label': TECHNIQUE_TAXONOMY['rhythmic_3beat'],
        'intent': '像剪辑师在观众面前打响指，把游离注意力强行拉回，同时用搞怪/反差消解敏感话题（如谈钱/翻车）的严肃感，随后收回到真诚表达',
        'when_applicable': '情绪转折、吐槽自嘲、敏感价格/痛点反转、高能包袱落点（“本来不想买…但是…”“实在没招了”）',
        'triggers': ['但是', '结果', '居然', '这个钱', '心甘情愿', '进货', '没招', '依然', '奇怪', '离谱', '本来'],
        'required_evidence': {
            'person_matte_min': 0.10,
            'min_duration_s': 1.4,
            'requires_object': False,
            'requires_face': True,
        },
        'choreography': {
            'actions': ['emotion_push_pull', 'token_emphasis', 'contrast_drop'],
            'z_layers': ['L01_bg', 'L03_env_text', 'L05_person', 'L08_accent_text', 'L09_caption', 'A02_sfx'],
            'easing_token': 'emphasized_decel',
            'beats': ['natural_tell', 'keyword_punch_in_1.22x', 'snap_back_to_sincere_1.0x'],
            'duration_frames': 16,
            'sound_role': 'snap_accent',
        },
        'forbidden_when': {
            'predicates': ['no_emotional_turn', 'continuous_fast_operation'],
            'description': '平铺直叙的参数说明段、或手指正在做精细屏幕操作需要观众看清细节时禁用突然推拉',
        },
        'fallback_plan': {
            'actions': ['reaction_hold'],
            'description': '仅保留人物真实停顿反应与句末重音字色对比，不做突兀画面缩放',
        },
        'cross_domain_map': {
            'mother_baby_ecommerce': '谈“这个钱花得心甘情愿”时突然推进+四角大字裂变，再收回讲真心话',
            'ai_tool_tutorial': '对比手动折腾半天 vs 一键搞定时的痛点反差推进与干净回落',
            'live_entertainment': '包袱关键词突然怼脸停顿半拍，再回落到真实无奈表情',
            'travel_vlog': '旅途突发小插曲表情特写反差推进，随后切回开阔风景释然',
        },
        'provenance': {
            'source': 'mother_baby_reference_0332',
            'demo_span': [208.92, 211.44],
            'explain_span': [211.44, 246.68],
            'teacher_summary': '短视频情绪三段论：关键词突然放大像打响指拉回注意力，敏感话题娱乐化后再把画面收回去讲真心话',
            'confidence': 0.94,
        },
    },
    {
        'id': 'tech-causal-object-relay-03',
        'slug': 'causal_object_relay',
        'name': '实物视觉接力与跟手聚焦 (Causal Object & Gesture Relay)',
        'taxonomy': 'causal_object_relay',
        'taxonomy_label': TECHNIQUE_TAXONOMY['causal_object_relay'],
        'intent': '让镜头推进、轮廓高亮与标签排版由真实手部拿取/指向动作驱动，强化信息传达的指引感与真实交互感',
        'when_applicable': '口播点名具体商品/工具/界面区域，且画面中手部真实拿起、指向或切换多个实物对象',
        'triggers': ['这一套', '这个', '第一', '第二', '第三', '修容盘', '眼影', '面霜', '身体乳', '比如', '你看', '找到'],
        'required_evidence': {
            'min_duration_s': 0.9,
            'requires_object': True,
            'requires_hand_motion': True,
        },
        'choreography': {
            'actions': ['action_follow', 'person_outline', 'along_object_type', 'object_relay'],
            'z_layers': ['L01_bg', 'L04_product', 'L05_person', 'L07_hand_fg', 'L08_accent_text', 'L09_caption'],
            'easing_token': 'spring_out',
            'duration_frames': 14,
            'causal_chain': ['detect_reach', 'contact_rim_pulse', 'follow_to_center', 'along_object_label', 'handoff_next'],
            'sound_role': 'soft_pop_focus',
        },
        'forbidden_when': {
            'predicates': ['no_verified_object', 'static_hands_only', 'privacy_region_overlap'],
            'description': '素材中没有对应实物或真实手势移动、或目标区域包含未脱敏隐私信息时严禁强行弹出假商品图',
        },
        'fallback_plan': {
            'actions': ['gaze_lead'],
            'description': '无实物轨迹时保持真实自然口播原景，仅按视线留白排放精简关键词',
        },
        'cross_domain_map': {
            'mother_baby_ecommerce': '念到面霜/身体乳名字时往前蹿一下视觉聚焦，讲右边跟右边、讲左边跟左边',
            'ai_tool_tutorial': '鼠标或手指点向哪个软件面板/按钮，镜头与胶囊标签就跟手聚焦到对应操作区',
            'live_entertainment': '随演员掏出道具或手指指向的方向联动弹出吐槽标签',
            'travel_vlog': '随旅人手指指向或视线转移，依次聚焦远方地标并沿建筑轮廓浮现地名',
        },
        'provenance': {
            'source': 'mother_baby_reference_0415',
            'demo_span': [251.98, 255.00],
            'explain_span': [255.52, 267.10],
            'teacher_summary': '产品出来念到名字就往前蹿一下视觉聚焦，用关键帧紧跟手部重点动作，讲到右边跟右边，讲到左边跟左边',
            'confidence': 0.91,
        },
    },
    {
        'id': 'tech-acoustic-void-04',
        'slug': 'acoustic_hook_void',
        'name': '开场听觉留白与阶梯进乐 (Acoustic Negative Space)',
        'taxonomy': 'acoustic_void',
        'taxonomy_label': TECHNIQUE_TAXONOMY['acoustic_void'],
        'intent': '开头去掉 BGM 干扰信号，营造面对面真诚唠嗑/吐槽氛围，让观众把 100% 注意力放在核心钩子文案与语调上；钩子结束再进音乐形成情绪阶梯上升',
        'when_applicable': '前 3 秒核心痛点提问、悬念开场、真诚吐槽式起手句',
        'triggers': ['想问', '朋友', '有些东西', '大家', '你知道', '为什么', '每次'],
        'required_evidence': {
            'min_duration_s': 1.5,
            'requires_clear_voice': True,
            'opening_only': True,
        },
        'choreography': {
            'actions': ['rhythm_break'],
            'z_layers': ['L01_bg', 'L05_person', 'L09_caption', 'A01_voice', 'A03_bgm_delayed'],
            'easing_token': 'smooth_in_out',
            'bgm_entry': 'after_hook_sentence',
            'sound_role': 'dry_voice_then_stepped_bgm',
        },
        'forbidden_when': {
            'predicates': ['raw_clip_has_diegetic_music', 'pure_montage_no_speech'],
            'description': '原片现场自带不可分离的音乐节拍、或无口播纯空镜卡点片禁用',
        },
        'fallback_plan': {
            'actions': [],
            'description': '音乐从首帧以 -24dB 极低铺底进入，人声段自动闪避',
        },
        'cross_domain_map': {
            'mother_baby_ecommerce': '前3秒“有些东西一旦买了哪怕小贵…”纯原声钩子，进正文瞬间阶梯拉起轻快 BGM',
            'ai_tool_tutorial': '开场痛点提问纯干声直击问题，开始演示操作时切入节奏感电子铺底乐',
            'live_entertainment': '开场冷幽默独白零配乐留白，反转句落点再进鼓点',
            'travel_vlog': '开场保留现场海浪/风声与旅人独白原声，画面展开全景时再进主旋律',
        },
        'provenance': {
            'source': 'mother_baby_reference_0137',
            'demo_span': [87.06, 92.74],
            'explain_span': [95.50, 149.02],
            'teacher_summary': 'BGM 从第三秒钩子讲完之后才进，开头听觉留白去掉干扰信号，钩子结束后进音乐让情绪阶梯式上升',
            'confidence': 0.96,
        },
    },
    {
        'id': 'tech-contour-isolation-05',
        'slug': 'contour_rim_isolation',
        'name': '实物/主体轮廓描边强调 (Contour & Rim Highlight)',
        'taxonomy': 'contour_isolation',
        'taxonomy_label': TECHNIQUE_TAXONOMY['contour_isolation'],
        'intent': '在复杂居家环境或多物品同框中瞬间把核心产品/主体勾勒出来，降低观众视觉搜索成本，并可配合反差音效制造冷幽默收尾',
        'when_applicable': '展示关键产品特写、多物品同框点名、或结尾“真爱粉/总结陈列”高光定格',
        'triggers': ['真爱', '这款', '就是它', '总结', '最后', '推荐', '同款', '券后', '变成'],
        'required_evidence': {
            'min_duration_s': 0.8,
            'requires_object_or_matte': True,
        },
        'choreography': {
            'actions': ['object_extract', 'person_outline', 'object_showcase'],
            'z_layers': ['L01_bg', 'L04_product', 'L05_person', 'L06_outline', 'L08_accent_text', 'L09_caption'],
            'easing_token': 'emphasized_decel',
            'outline_styles': ['solid_stroke', 'glow_rim', 'dashed_outline'],
            'duration_frames': 18,
            'sound_role': 'gentle_chime',
        },
        'forbidden_when': {
            'predicates': ['outline_occludes_small_text', 'blurry_motion_smear'],
            'description': '目标正在剧烈运动拖影、或描边会覆盖手机屏幕/包装上的关键小字证据时禁用粗描边',
        },
        'fallback_plan': {
            'actions': ['evidence_magnify'],
            'description': '改用干净圆角局部证据放大卡，保留清晰文字可读性',
        },
        'cross_domain_map': {
            'mother_baby_ecommerce': '结尾展示整套面霜身体乳时勾出精致发光/虚线轮廓，突出“真爱粉”反差感',
            'ai_tool_tutorial': '在密集软件界面中给目标结果卡片或核心按钮加上高亮呼吸描边',
            'live_entertainment': '给画面角落的关键搞笑道具勾出虚线描边引导观众寻宝',
            'travel_vlog': '远景建筑或特色美食出场时短暂勾勒微光轮廓再自然消隐',
        },
        'provenance': {
            'source': 'mother_baby_reference_0442',
            'demo_span': [279.40, 282.60],
            'explain_span': [282.60, 296.46],
            'teacher_summary': '产品出来时把轮廓勾出来（单层/发光/虚线描边均可），主要目的是在复杂环境里强调主体',
            'confidence': 0.90,
        },
    },
    {
        'id': 'tech-swiss-split-type-06',
        'slug': 'swiss_split_behind_type',
        'name': '瑞士网格四角/双侧遮挡大字 (Swiss Grid Occluded Typography)',
        'taxonomy': 'kinetic_swiss_type',
        'taxonomy_label': TECHNIQUE_TAXONOMY['kinetic_swiss_type'],
        'intent': '利用人物头部与双肩两侧的天然负空间拆分四字或双词大字，结合人物真实前景遮挡形成杂志级纵深排版，绝不遮挡五官',
        'when_applicable': '四字成语/强烈态度词（如“心甘情愿”“反复回购”“实在没招”）、核心价格或双字重音词（“进货”“真香”）',
        'triggers': ['心甘情愿', '反复回购', '实在没招', '进货', '真香', '离谱', '救命', '绝了', '半小时'],
        'required_evidence': {
            'person_matte_min': 0.15,
            'min_duration_s': 1.0,
        },
        'choreography': {
            'actions': ['person_isolate', 'behind_giant_type', 'occluded_interleave'],
            'z_layers': ['L01_bg', 'L02_fill', 'L03_env_text', 'L05_person', 'L09_caption'],
            'easing_token': 'emphasized_decel',
            'stagger_frames': 4,
            'grid_mode': 'split_shoulder_or_four_corner',
        },
        'forbidden_when': {
            'predicates': ['full_frame_closeup_no_void', 'busy_text_background'],
            'description': '极特写占满全屏毫无左右肩部与头顶留白、或背景本身已有大量文字图表时禁用背后大字',
        },
        'fallback_plan': {
            'actions': ['token_emphasis'],
            'description': '退化为单侧留白区瑞士网格胶囊短签或字幕关键词高亮分词',
        },
        'cross_domain_map': {
            'mother_baby_ecommerce': '“心 甘 / 情 愿”拆入画面四角与人物肩后，形成对称张力与前景遮挡纵深',
            'ai_tool_tutorial': '核心效率结论词（如“秒 级 / 出 片”）置于主讲人双肩后方留白网格',
            'live_entertainment': '高能态度词左右分列人物耳侧并按字音错位弹入',
            'travel_vlog': '城市/山海双字地名巨大化嵌入人物/山脊背后的天空负空间',
        },
        'provenance': {
            'source': 'mother_baby_reference_0339',
            'demo_span': [215.72, 223.46],
            'explain_span': [218.82, 231.02],
            'teacher_summary': '在人物背后四角与双肩留白区拆分排版大字，利用主体前景遮挡建立空间层次而不挡视线',
            'confidence': 0.89,
        },
    },
    {
        'id': 'tech-evidence-compare-07',
        'slug': 'evidence_magnify_compare',
        'name': '局部证据提取与前后对照 (Evidence Extract & Before/After)',
        'taxonomy': 'split_evidence',
        'taxonomy_label': TECHNIQUE_TAXONOMY['split_evidence'],
        'intent': '当手机小字、上妆局部细节或实测结果在全屏中难以看清时，从原画面实证帧提取清晰局部并排/放大呈现，让观众眼见为实',
        'when_applicable': '展示实测前后变化、手机优惠/价格小字证据、眼下遮瑕/肤质细节查验、多方法结果对比',
        'triggers': ['你看', '可以看到', '明显', '存在', '变成', '对比', '前', '后', '价格', '折', '省了', '半小时'],
        'required_evidence': {
            'min_duration_s': 1.0,
            'requires_verified_roi': True,
        },
        'choreography': {
            'actions': ['evidence_magnify', 'before_after_split', 'token_emphasis'],
            'z_layers': ['L01_bg', 'L04_product', 'L05_person', 'L08_accent_text', 'L09_caption'],
            'easing_token': 'spring_out',
            'duration_frames': 15,
        },
        'forbidden_when': {
            'predicates': ['unverified_claim', 'privacy_exposed_in_roi'],
            'description': '严禁伪造原片不存在的对比效果；截取区域若含私人账号/通知隐私则必须避开或脱敏',
        },
        'fallback_plan': {
            'actions': ['detail_focus'],
            'description': '直接对准已核实的原画面局部做平滑光学推近聚焦',
        },
        'cross_domain_map': {
            'mother_baby_ecommerce': '提取商品核心成分或亲肤细节特写卡与真人讲述同框印证',
            'ai_tool_tutorial': '将处理前后的界面局部或终端输出放大悬浮于不遮挡操作手的位置',
            'live_entertainment': '把人物微表情细节局部定格放大作为喜剧证据',
            'travel_vlog': '同一机位昼夜/晴雨实拍画面并列对照',
        },
        'provenance': {
            'source': 'studio_editorial_standard_v18',
            'demo_span': [252.00, 260.20],
            'explain_span': [255.52, 260.20],
            'teacher_summary': '实证细节优先：小目标在口播提及时提取局部清晰证据呈现，绝不遮挡主操作与人脸',
            'confidence': 0.90,
        },
    },
]


def _db(root: Path) -> sqlite3.Connection:
    folder = Path(root) / 'Techniques18'
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / 'techniques18.sqlite3', timeout=10)
    conn.execute(
        'CREATE TABLE IF NOT EXISTS technique_cards ('
        'id TEXT PRIMARY KEY, slug TEXT, taxonomy TEXT, name TEXT, '
        'confidence REAL, source TEXT, body TEXT NOT NULL)'
    )
    return conn


def ensure_seeded(root: Path) -> list[dict]:
    folder = Path(root) / 'Techniques18'
    folder.mkdir(parents=True, exist_ok=True)
    conn = _db(root)
    try:
        with conn:
            for card in SEED_TECHNIQUES:
                body = json.dumps(card, ensure_ascii=False, indent=2)
                conn.execute(
                    'INSERT OR IGNORE INTO technique_cards(id, slug, taxonomy, name, confidence, source, body) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (
                        card['id'],
                        card['slug'],
                        card['taxonomy'],
                        card['name'],
                        float(card.get('provenance', {}).get('confidence', 0.85)),
                        card.get('provenance', {}).get('source', 'seed'),
                        body,
                    ),
                )
                json_path = folder / f"{card['id']}.json"
                if not json_path.exists():
                    json_path.write_text(body, 'utf8')
        rows = [json.loads(r[0]) for r in conn.execute('SELECT body FROM technique_cards ORDER BY confidence DESC, id ASC')]
    finally:
        conn.close()
    return rows


def ingest_reverse_study(root: Path, reference_tag: str, study_cards: list[dict]) -> list[dict]:
    """Persist reverse-engineered tutorial demonstrations (excluding teacher/pedagogical overlays) into library."""
    ensure_seeded(root)
    folder = Path(root) / 'Techniques18'
    saved = []
    conn = _db(root)
    try:
        with conn:
            for c in study_cards:
                if c.get('pedagogical_only') or c.get('is_replay_only'):
                    continue
                conf = float(c.get('confidence', 0.0))
                if conf < 0.52 or not c.get('inferred_technique'):
                    continue
                tech = c['inferred_technique']
                raw_key = f"{reference_tag}:{c.get('id')}:{tech.get('slug','custom')}"
                cid = 'learned-' + hashlib.sha256(raw_key.encode('utf8')).hexdigest()[:14]
                card = {
                    'id': cid,
                    'slug': tech.get('slug', 'learned_pattern'),
                    'name': tech.get('name', '参考片逆向技法'),
                    'taxonomy': tech.get('taxonomy', 'spatial_parallax'),
                    'taxonomy_label': TECHNIQUE_TAXONOMY.get(tech.get('taxonomy', 'spatial_parallax'), ''),
                    'intent': tech.get('intent', c.get('creative_purpose', '强化视觉焦点与叙事节奏')),
                    'when_applicable': tech.get('when_applicable', '口播关键词或动作峰值处'),
                    'triggers': tech.get('triggers', []),
                    'required_evidence': tech.get('required_evidence', {'min_duration_s': 0.9}),
                    'choreography': tech.get('choreography', {}),
                    'forbidden_when': tech.get('forbidden_when', {
                        'predicates': ['severe_face_occlusion', 'no_matching_evidence'],
                        'description': '主体严重遮挡或缺乏对应实拍证据时禁用',
                    }),
                    'fallback_plan': tech.get('fallback_plan', {
                        'actions': ['detail_focus'],
                        'description': '回退至平滑景别微调或自然原景',
                    }),
                    'cross_domain_map': tech.get('cross_domain_map', {}),
                    'provenance': {
                        'source': reference_tag,
                        'demo_id': c.get('id'),
                        'demo_span': c.get('demo_span'),
                        'explain_span': c.get('explain_span'),
                        'teacher_summary': c.get('spoken', '')[:160],
                        'reverse_metrics': c.get('reverse_deconstruction', {}),
                        'confidence': round(conf, 2),
                    },
                }
                body = json.dumps(card, ensure_ascii=False, indent=2)
                conn.execute(
                    'INSERT OR REPLACE INTO technique_cards(id, slug, taxonomy, name, confidence, source, body) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (cid, card['slug'], card['taxonomy'], card['name'], card['provenance']['confidence'], reference_tag, body),
                )
                tmp = folder / (uuid.uuid4().hex + '.tmp')
                tmp.write_text(body, 'utf8')
                os.replace(tmp, folder / f'{cid}.json')
                saved.append(card)
    finally:
        conn.close()
    return saved


def _bigrams(text: str) -> set[str]:
    s = re.sub(r'\s+', '', str(text).lower())
    return {s[i:i + 2] for i in range(max(0, len(s) - 1))} | set(re.findall(r'[a-z0-9]+|[\u4e00-\u9fff]', s))


def recall(root: Path, query: str = '', limit: int = 6) -> list[dict]:
    """Retrieve structured technique cards ranked by semantic trigger, intent, and cross-domain applicability."""
    cards = ensure_seeded(root)
    # Also include any legacy JSON cards if present without crashing
    folder = Path(root) / 'Techniques18'
    known_ids = {c['id'] for c in cards if 'id' in c}
    for f in folder.glob('*.json'):
        try:
            raw = json.loads(f.read_text('utf8'))
            if isinstance(raw, dict) and raw.get('id') and raw['id'] not in known_ids and 'intent' in raw:
                cards.append(raw)
                known_ids.add(raw['id'])
        except Exception:
            continue
    if not query.strip():
        return cards[:limit]
    q_grams = _bigrams(query)
    scored = []
    for c in cards:
        trig_hits = sum(3.5 for t in c.get('triggers', []) if t and t in query)
        hay = ' '.join([
            c.get('name', ''),
            c.get('intent', ''),
            c.get('when_applicable', ''),
            json.dumps(c.get('cross_domain_map', {}), ensure_ascii=False),
        ])
        overlap = len(q_grams & _bigrams(hay))
        conf = float(c.get('provenance', {}).get('confidence', 0.8))
        score = trig_hits + overlap * 0.45 + conf
        if score > 0.9:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return [c for _, c in scored[:limit]] or cards[:min(3, limit)]


def evaluate_applicability(card: dict, moment: dict, scene_info: dict) -> dict:
    """Check a technique card's required_evidence and forbidden_when against measured scene facts."""
    req = card.get('required_evidence', {})
    forbid = set(card.get('forbidden_when', {}).get('predicates', []))
    reasons_blocked = []

    dur = float(moment.get('duration', scene_info.get('duration', 2.0)))
    matte_cov = float(moment.get('matte_coverage', scene_info.get('person', {}).get('matte_coverage', 0.45)))
    has_obj = bool(moment.get('has_verified_object') or scene_info.get('has_verified_object'))
    has_hand = bool(moment.get('has_hand_motion') or scene_info.get('has_hand_motion'))
    face_occ = bool(moment.get('severe_face_occlusion', False))
    is_opening = bool(moment.get('is_opening', False))

    if dur < float(req.get('min_duration_s', 0.5)):
        reasons_blocked.append(f"片段时长 {dur:.2f}s 短于最小要求 {req.get('min_duration_s')}s")
    if 'person_matte_min' in req and matte_cov < float(req['person_matte_min']):
        reasons_blocked.append(f"人物主体占比 {matte_cov:.2f} 不足，不宜强行抠像分层")
    if 'person_matte_max' in req and matte_cov > float(req['person_matte_max']):
        reasons_blocked.append(f"人物特写过满 ({matte_cov:.2f})，背景空间不足以独立后退")
    if req.get('requires_object') and not has_obj:
        reasons_blocked.append('画面未检测到已核实的实物/界面目标，禁止虚构商品弹出')
    if req.get('requires_hand_motion') and not has_hand:
        reasons_blocked.append('画面无明显手势引导轨迹，不宜强加跟手关键帧')
    if req.get('opening_only') and not is_opening:
        reasons_blocked.append('开场听觉留白仅适用于首段钩子')
    if 'severe_face_occlusion' in forbid and face_occ:
        reasons_blocked.append('命中禁用条件：面部存在严重遮挡')

    if reasons_blocked:
        return {
            'technique_id': card['id'],
            'slug': card['slug'],
            'name': card['name'],
            'eligible': False,
            'blocked_reasons': reasons_blocked,
            'recommended_actions': card.get('fallback_plan', {}).get('actions', []),
            'resolution': 'fallback',
            'fallback_note': card.get('fallback_plan', {}).get('description', ''),
        }
    return {
        'technique_id': card['id'],
        'slug': card['slug'],
        'name': card['name'],
        'eligible': True,
        'blocked_reasons': [],
        'recommended_actions': card.get('choreography', {}).get('actions', []),
        'easing_token': card.get('choreography', {}).get('easing_token', 'emphasized_decel'),
        'sound_role': card.get('choreography', {}).get('sound_role', 'none'),
        'resolution': 'primary',
    }


def remember(root: Path, out: Path, events: list[dict], reference_tag: str = 'session_verified') -> list[dict]:
    """Save verified creative transfer decisions (with applicability & forbidden conditions, zero private paths)."""
    ensure_seeded(root)
    folder = Path(root) / 'Techniques18'
    conn = _db(root)
    cards = []
    try:
        with conn:
            for e in events:
                layers = e.get('layers', [])
                ops = [
                    {k: l[k] for k in ('op', 'action', 'easing', 'edge', 'behind', 'pill', 'z_role') if k in l}
                    for l in layers
                ]
                if not ops and not e.get('actions'):
                    continue
                payload = {
                    'observation': e.get('seen', ''),
                    'purpose': e.get('why', ''),
                    'actions': e.get('actions') or ops,
                    'example': e.get('sample', {}).get('end') if isinstance(e.get('sample'), dict) else None,
                    'explanation': e.get('lesson', [None])[0] if isinstance(e.get('lesson'), list) else None,
                }
                key = 'verified-' + hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
                card = {
                    'id': key,
                    'slug': e.get('technique_slug', 'verified_transfer'),
                    'name': e.get('technique_name') or e.get('seen', '已验证创作迁移')[:28],
                    'taxonomy': e.get('taxonomy', 'spatial_parallax'),
                    'taxonomy_label': TECHNIQUE_TAXONOMY.get(e.get('taxonomy', 'spatial_parallax'), ''),
                    'intent': e.get('why', ''),
                    'when_applicable': e.get('when_applicable', e.get('seen', '')),
                    'triggers': e.get('triggers', []),
                    'required_evidence': e.get('required_evidence', {'min_duration_s': 0.8}),
                    'choreography': {
                        'actions': e.get('actions', []),
                        'layer_ops': ops,
                        'easing_token': e.get('easing_token', 'emphasized_decel'),
                    },
                    'forbidden_when': e.get('forbidden_when', {
                        'predicates': ['no_matching_evidence', 'privacy_risk'],
                        'description': '缺乏实拍动作/对象证据或触及隐私区域时禁用',
                    }),
                    'fallback_plan': e.get('fallback_plan', {
                        'actions': [],
                        'description': '保持真实口播原景与干净字幕',
                    }),
                    'provenance': {
                        'source': reference_tag,
                        'demo_end_s': payload['example'],
                        'teacher_start_s': payload['explanation'],
                        'confidence': float(e.get('confidence', 0.86)),
                    },
                }
                text = json.dumps(card, ensure_ascii=False, indent=2)
                conn.execute(
                    'INSERT OR REPLACE INTO technique_cards(id, slug, taxonomy, name, confidence, source, body) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (key, card['slug'], card['taxonomy'], card['name'], card['provenance']['confidence'], reference_tag, text),
                )
                tmp = folder / (uuid.uuid4().hex + '.tmp')
                tmp.write_text(text, 'utf8')
                os.replace(tmp, folder / f'{key}.json')
                cards.append(card)
    finally:
        conn.close()
    (Path(out) / 'techniques.json').write_text(json.dumps(cards, ensure_ascii=False, indent=2), 'utf8')
    return cards


def publish(root: Path, out: Path, events: list[dict], save: bool = False) -> dict:
    vis = Path(out) / 'visual'
    if not (vis / 'seed.json').exists():
        return {}
    if save:
        remember(root, out, events)
    dest = Path(root) / 'Visual' / ('studio-' + Path(out).name)
    dest.parent.mkdir(exist_ok=True, parents=True)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(vis, dest)
    return {'editor': str(dest), 'techniques_saved': bool(save)}
