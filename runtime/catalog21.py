"""Shared action definitions. No media or inference dependencies."""
ACTION_CATALOG = {
    # 1. 人物
    'person_freeze':       {'category': 'person',     'label': '人物定格',     'needs': 'person'},
    'person_isolate':      {'category': 'person',     'label': '人物抽离',     'needs': 'matte'},
    'person_outline':      {'category': 'person',     'label': '轮廓强调',     'needs': 'matte_or_object'},
    'person_advance':      {'category': 'person',     'label': '人物前移',     'needs': 'matte'},
    # 2. 空间
    'bg_pullback':         {'category': 'space',      'label': '背景后退',     'needs': 'matte'},
    'parallax_drift':      {'category': 'space',      'label': '视差运动',     'needs': 'matte'},
    'space_expand':        {'category': 'space',      'label': '空间展开',     'needs': 'matte'},
    'local_dof':           {'category': 'space',      'label': '局部景深',     'needs': 'matte'},
    # 3. 商品
    'object_extract':      {'category': 'product',    'label': '实物提取',     'needs': 'object'},
    'object_showcase':     {'category': 'product',    'label': '独立陈列',     'needs': 'object'},
    'hand_follow_pop':     {'category': 'product',    'label': '跟手出现',     'needs': 'hand'},
    'multi_object_array':  {'category': 'product',    'label': '多商品排列',   'needs': 'multi_object'},
    # 4. 文字
    'behind_giant_type':   {'category': 'typography', 'label': '人物背后大字', 'needs': 'matte'},
    'along_object_type':   {'category': 'typography', 'label': '沿物体排版',   'needs': 'object'},
    'occluded_interleave': {'category': 'typography', 'label': '遮挡穿插',     'needs': 'matte'},
    'token_emphasis':      {'category': 'typography', 'label': '分词强调',     'needs': 'voice'},
    # 5. 镜头
    'action_follow':       {'category': 'camera',     'label': '动作跟随',     'needs': 'hand_or_object'},
    'gaze_lead':           {'category': 'camera',     'label': '视线引导',     'needs': 'person'},
    'detail_focus':        {'category': 'camera',     'label': '局部聚焦',     'needs': 'any'},
    'emotion_push_pull':   {'category': 'camera',     'label': '情绪推拉',     'needs': 'person'},
    # 6. 转场
    'action_match_cut':    {'category': 'transition', 'label': '动作匹配',     'needs': 'any'},
    'occlusion_wipe':      {'category': 'transition', 'label': '遮挡转场',     'needs': 'any'},
    'gesture_wipe':        {'category': 'transition', 'label': '手势擦除',     'needs': 'hand'},
    'object_relay':        {'category': 'transition', 'label': '对象接力',     'needs': 'object'},
    # 7. 情绪
    'sudden_freeze':       {'category': 'emotion',    'label': '突然静止',     'needs': 'any'},
    'rhythm_break':        {'category': 'emotion',    'label': '节奏中断',     'needs': 'voice'},
    'contrast_drop':       {'category': 'emotion',    'label': '反差回落',     'needs': 'any'},
    'reaction_hold':       {'category': 'emotion',    'label': '反应镜头',     'needs': 'person'},
    # 8. 信息
    'before_after_split':  {'category': 'info',       'label': '前后对照',     'needs': 'comparison'},
    'multi_view_grid':     {'category': 'info',       'label': '多画面并列',   'needs': 'multi_moment'},
    'evidence_magnify':    {'category': 'info',       'label': '局部证据放大', 'needs': 'object_or_roi'},
}


