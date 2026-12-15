"""Check the first three seconds and visual pacing. No subjective retention percentage."""
from live_media import frames_at


def inspect(seq,choice):
    checked=[]
    first=None
    solo_start=None
    sequence=[]
    issues=[]
    for shot,(a,b) in zip(seq,frames_at(seq)):
        m=shot.get('motion',{})
        transition=round(30*m.get('stage_delay',0)) if shot.get('overlay') else 0
        if shot.get('screen_window'):transition=shot['screen_window'][0]
        at=min(b,a+transition)
        if a<90:
            checked.append(dict(shot=shot['id'],start=a,end=min(b,90),layout=shot['layout'],
                    visible_at=at if shot.get('overlay') and at<min(b,90) else None))
        if shot.get('overlay'):
            if first is None:first=at
            if solo_start is not None:sequence.append((solo_start,at))
            solo_start=None
            stop=a+shot['screen_window'][1] if shot.get('screen_window') else b
            if stop-at<15:issues.append(dict(shot=shot['id'],rule='brief',note='辅助画面不足半秒，请复核可读性'))
        elif solo_start is None:solo_start=a
    if solo_start is not None:sequence.append((solo_start,b))
    if choice['opening']!='preserve' and (first is None or first>=90):
        issues.append(dict(rule='opening',note='前三秒没有可验证的辅助画面，请核对素材与编导策略'))
    if sequence and sequence[0][0]==0 and sequence[0][1]>=150:
        issues.append(dict(rule='hold',note='前五秒保持主轨，请核对是否符合本次编导意图'))
    return dict(strategy=choice['opening'],first_three_seconds=checked,first_overlay_frame=first,
                review=issues,reason=choice['rationale'])


def apply_limits(seq,profile,report):
    from live_media import total
    limit=profile.get('max_seconds')
    if limit and total(seq)>limit+.001:
        raise ValueError('超出上传 Skill 的时长上限，请 Agent 重新选句，原话不会自动截断')
    for c in seq:
        if any(word.casefold() in c.get('caption','').casefold() for word in profile.get('avoid',[])):
            report['review'].append(dict(shot=c['id'],rule='avoid',note='字幕命中上传 Skill 的避用词，请复核原声'))
    return report
