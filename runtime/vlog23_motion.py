"""M23.7. Select local action continuations, then seal masks before proof."""
import hashlib
import re
import math
import render_book as book

GUIDE = ('主动观察同一情绪线中可迁移的动作和干净空景，不问用户要坐标。按候选图自行填写可选 motion。'
         '主体的 subject 和 beat.gesture 都摘自 beat.detail。point 可省略以自动定位单一动作，多主体时用 beat.sample 图中可核实的主体内部归一化点，'
         '手持物用 held，点在实物上，描述接触的手。空景 kind=scene 省略 point，subject 写可见环境，注明落脚面和障碍。纯备用空景用 build 加空字幕，至少两个不同画面才评估换景。'
         'thread 用同一短语说明画面共同表达的情绪。只有艺术联想成立、无隐私或事实误导才写 safe=true。'
         '不确定、纪实证据、操作示范或用户不要换景时，在 discover 省略 field 或标 safe=false，compose 省略 motion 并用 visual.purpose=hold。无需指定镜头、切点和手法。')
FORMAT = dict(kind='person / held / object / scene',subject='细节原词',thread='共同情绪线',
              safe='布尔值',point='可选，主体所在的 [x,y]，范围 0 到 1，空景不填')


def validate(note):
    if 'motion' not in note:
        return
    a = note['motion']
    if not isinstance(a, dict) or a.get('kind') not in ('person','object','held','scene'):
        raise ValueError('未知动态观察')
    scene = a['kind']=='scene'
    required = set(FORMAT)-({'point'} if scene or 'point' not in a else set())
    if set(a)!=required or type(a['safe']) is not bool:
        raise ValueError('仅接受可见主体、位置、情绪联系和安全判断')
    beat = note.get('beat') or {}
    if any(not isinstance(a[k],str) or not a[k].strip() or len(a[k])>30 for k in ('thread','subject')):
        raise ValueError('请简述主体和情绪联系')
    if not isinstance(beat,dict) or not isinstance(beat.get('detail'),str) or a['subject'] not in beat['detail']:
        raise ValueError('主体须来自可见细节')
    if not scene:
        if not beat.get('gesture'):raise ValueError('缺少主体动作')
        if 'point' not in a:return
        p = a['point']
        if not beat.get('gesture') or not isinstance(p,list) or len(p)!=2 or not all(
                type(x) in (int,float) and 0<x<1 for x in p):
            raise ValueError('动态主体需可见动作及图内观察点')


def candidates(plan, notes):
    # A blank beat is a conscious pause. A shared label alone cannot override it.
    out = []
    for s in plan['shots']:
        a = notes.get(s['id'])
        p = s.get('beat',{}).get('pressure',0)
        if not a or a['kind']=='scene' or not a['safe'] or s['role']=='rest' or p<1:
            continue
        if s['role']=='close' and p<3 or plan['arc']=='quiet' and p<3:
            continue
        priority = p + .4*(s['role']=='pivot') + .18*(s['role']=='hook')
        out.append((priority,s,a))
    return sorted(out,key=lambda x:-x[0])


def window(masks, action, shot, plan, peak):
    import numpy as np
    from vlog23_track import Reject
    # Score contiguous valid action. Do not span an occlusion or a caption onset.
    ok = np.array([m is not None for m in masks])
    ok[:3] = False
    ok[-3:] = False
    import cv2 as cv
    import vlog23_render
    for cap in plan['captions']:
        start,end,cy,_,_=cap
        if end<=shot['at'] or start>=shot['at']+len(masks):
            continue
        _,_,y,ink,_=vlog23_render.label(cap)
        area=np.zeros((1920,1080),np.uint8)
        area[y:y+len(ink)]=ink
        glyphs=cv.resize(area,(270,480),interpolation=cv.INTER_AREA)>40
        for i,m in enumerate(masks):
            t=shot['at']+i
            if m is not None and start<=t<end:
                if t-start<5 or (glyphs.any() and (m[glyphs]>120).mean()>.08):
                    ok[i]=False
    pressure=shot['beat']['pressure']
    best=None
    beat=1800/plan['bpm']
    if not ok[peak]:
        raise Reject('动作证据帧丢失或与字幕冲突')
    for i in range(len(ok)):
        if not ok[i]:
            continue
        for j in range(i+10,min(len(ok),i+int(min(52,beat*(1+.35*pressure))))+1):
            if not ok[i:j].all():
                break
            if not i<=peak<j:
                continue
            a=action[i:j]
            if np.mean(a>.48)<.65 or np.median(a)<.58 or np.quantile(a,.95)>19:
                continue
            score=float(np.minimum(a,6).mean())*math.sqrt(j-i)/(1+.018*abs((i+j)/2-peak))
            if best is None or score>best[0]:
                best=score,i,j
    if not best:
        from vlog23_track import Reconsider
        raise Reconsider('无完整独立动作区间，或与字幕、留白冲突')
    return best[1:]


def schedule(lo,hi,action,shot,plan,capacity):
    import numpy as np
    beat = 1800/plan['bpm']
    p=shot['beat']['pressure']
    speed=float(np.median(action[lo:hi]))
    spacing=max(5,round(beat/(1.25+.6*p+min(speed,5)*.33)))
    from continuity258 import urgency
    if not shot['at'] and shot['role']=='hook' and urgency(plan.get('topic','')):
        spacing=min(spacing,max(5,round(beat/4)))
    # A release needs time to see each place. Never add cuts to reach a quota.
    mood=plan.get('direction',{}).get(shot.get('id'),{})
    if mood.get('release',0)>0:
        spacing=round(spacing*(1+.28*mood['release']))
    count=min(capacity,(hi-lo)//5,max(2,round((hi-lo)/spacing)))
    if count<2:
        return []
    result=[lo]
    for k in range(1,count):
        ideal=lo+(hi-lo)*k/count
        left=max(result[-1]+5,math.floor(ideal-spacing*.45))
        right=min(hi-5*(count-k),math.ceil(ideal+spacing*.45))
        def value(i):
            phase=(i+shot['at'])/(beat/2)
            return float(action[i])-.16*abs(i-ideal)-.55*abs(phase-round(phase))
        result.append(max(range(left,right+1),key=value))
    return result+[hi]


def selections(plan,cards,notes,shot,a,used):
    import numpy as np
    pool=[]
    for key,note in notes.items():
        if not note['safe'] or note['kind']!='scene' or note['thread']!=a['thread'] or key in used:
            continue
        c=cards[key]
        if c['quality']<.38 or c.get('intrusion',0)>.18 or c['fps']<29.9:
            continue
        if any(s['take']==c['take'] and s['start']<c['end'] and
               s['start']+s['n']*s['speed']/30>c['start'] for s in plan['shots']):
            continue
        pool.append(key)
    prev=np.float32(cards[shot['id']]['signature'])
    ranked=[]
    while pool:
        def merit(key):
            c=cards[key]
            return c['quality']-.55*c['energy']+.35*min(1,float(np.abs(prev-c['signature']).mean())/52)
        key=max(pool,key=merit)
        pool.remove(key)
        sig=np.float32(cards[key]['signature'])
        if any(np.abs(sig-cards[b]['signature']).mean()<12 for b in ranked+[shot['id']]):
            continue
        ranked.append(key)
        prev=sig
    return ranked


def compatible(frames,masks,person):
    import cv2 as cv
    import numpy as np
    if len(frames)!=len(masks):
        return False
    prev=None
    for frame,m in zip(frames,masks):
        g=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
        if g.std()<9 or (prev is not None and cv.absdiff(prev,g).mean()>48):
            return False
        prev=g
        edge=cv.Canny(g,65,155)
        band=cv.subtract(cv.dilate(m,np.ones((17,17),np.uint8)),m)>90
        if band.any() and (edge[band]>0).mean()>.21:
            return False
        if person:
            # Reject busy surfaces and strong straight boundaries at the feet.
            y,x=np.where(m>135)
            if not len(x):
                return False
            foot=edge[max(0,y.max()-9):y.max()+10,x.min():x.max()+1]
            if (foot>0).mean()>.15 or (foot>0).mean(axis=1).max()>.72:
                return False
    return True


def plan_changes(plan,cards,brief,root,read,tracker=None):
    import numpy as np
    import cv2 as cv
    import vlog23_track as track
    notes={v['id']:v['motion'] for v in brief['observations'] if 'motion' in v}
    if not notes:
        return []
    tracker=tracker or track.trace
    import continuity258 as review,recover265
    used=set()
    decisions=[]
    accepted=[]
    for _,s,a in candidates(plan,notes):
        reason=dict(id=s['id'],subject=a['subject'],gesture=s['beat']['gesture'],thread=a['thread'])
        decisions.append(reason)
        try:
            if review.held(a,s):
                a=dict(a,kind='held')
                reason['grip258']=True
            if s.get('speed',1)*cards[s['id']]['fps']<29.9:
                raise track.Reject('帧率不足以保留连续动作')
            if any(max(t['at']-s['at']-s['n'],s['at']-t['at']-t['n'])<10 for t in accepted):
                raise track.Reject('相邻段落留白')
            pool=selections(plan,cards,notes,s,a,used)
            if len(pool)<2:
                raise track.Reject('缺少两个独立、不同且与主题相符的安全背景')
            # Bound the expensive pass around the observed event. Decode at original
            # shot cadence so mask indices are identical at export.
            peak=s['evidence_frame']
            left=max(0,peak-52)
            right=min(s['n'],peak+53)
            frames=[f for i,f in enumerate(read(plan['provided'][s['take']],s,True)) if left<=i<right]
            if len(frames)!=right-left or peak>=s['n']:
                raise track.Reject('观察窗口不完整')
            import reconsider253
            masks,energy,lo,hi=reconsider253.window(frames,peak,a,tracker,s,plan,left,reason)
            audit=reason['review258']={}
            if tracker is track.trace:
                refs=[frames[lo-left-10],frames[lo-left-6]] if lo-left>=10 and a['kind']=='held' else []
                masks[lo:hi]=review.matte(frames[lo-left:hi-left],masks[lo:hi],a['kind']=='person',audit,refs)
            layers=reconsider253.place(pool,plan,cards,brief,read,masks,energy,s,a['kind'],lo,hi,reason,
                                         source=(frames,left) if tracker is track.trace else None)
            if len(layers)<2 or layers[-1]['offset']+layers[-1]['n']<=peak:
                reason['eligible_reframe']=True
                if recover265.enabled(plan) and tracker is track.trace and 'fallback265' in plan:
                    alt=recover265.local_focus(frames,masks,lo,hi,left,s,plan,root,reason)
                    if alt:plan['fallback265'][s['id']]=alt
                if len(layers)>=2:raise track.Reject('可用背景未覆盖动作证据')
                raise track.Reject('背景重复、遮挡、过密或持续时间不足')
            hi=layers[-1]['offset']+layers[-1]['n']
            tail=review.lead(plan,s,lo,hi,masks,cards,layers,read,audit)
            if tail and plan.get('engine27'):
                import audit27
                tail=audit27.guard_tail(s,hi,masks,frames,left,tail,audit)
            digest=save_masks(root,masks[lo:hi])
            if tail:
                trim=tail['trim']
                s['tail258']=tail
                s['evidence_frame']-=trim
                for z in layers:z['offset']-=trim
                lo-=trim
                hi-=trim
                energy=energy[trim:]
            for trial in reason.get('trials253',[]):
                if trial['strategy']=='caption_band' and trial['accepted']:
                    next(c for c in plan['captions'] if c[0]==trial['caption'])[2]=trial['cy']
            s['motion']=dict(first=lo,last=hi,alpha=digest,layers=layers,kind=a['kind'])
            reason.update(status='dynamic',start=s['at']+lo,end=s['at']+hi,
                          median_motion=round(float(np.median(energy[lo:hi])),3),
                          backgrounds=[v['id'] for v in layers])
            used.update(reason['backgrounds'])
            accepted.append(s)
        except track.Reject as exc:
            reason.update(status='plain',reason=str(exc))
        except (OSError,ImportError,RuntimeError,ValueError,cv.error) as exc:
            reason.update(status='plain',reason='跟踪不可用，保留原镜头 '+type(exc).__name__)
    for shot in plan['shots']:
        spec=notes.get(shot['id'])
        if spec and spec['kind']!='scene' and not any(d['id']==shot['id'] for d in decisions):
            decisions.append(dict(id=shot['id'],status='plain',reason='缺少安全依据或保留情绪留白'))
    for item in decisions:
        for trial in item.get('trials253',[]):
            trial['committed']=trial['accepted'] and item['status']=='dynamic'
            if trial['committed'] and trial['strategy']=='reschedule27':
                s=next(v for v in plan['shots'] if v['id']==item['id'])
                offsets={z['offset']+s.get('tail258',{}).get('trim',0) for z in s['motion']['layers']}
                trial['committed']=trial['replacement'] in offsets
    plan['motion_review']=decisions
    return decisions


def apply(frames,shot,names,root,read,proxy):
    import numpy as np
    import cv2 as cv
    m=shot.get('motion')
    if not m:
        return
    alpha=load_masks(root,m)
    if shot.get('tail258'):
        tail=shot['tail258']
        extra=list(read(names[tail['take']],tail,proxy))
        if not 0<len(extra)==tail['n']<len(frames):raise ValueError('入点补时素材不足')
        trim=tail.get('trim',len(extra))
        if not 0<trim<=len(extra) or len(frames)-len(extra)<m['last']:
            raise ValueError('入点或补时与主体动作冲突')
        frames[:]=frames[trim:len(frames)-len(extra)+trim]+extra
    cursor=m['first']
    for layer in m['layers']:
        take=layer['take']
        if not 0<=take<len(names) or layer['offset']!=cursor:
            raise ValueError('背景或切点异常')
        if take==shot['take'] and layer['start']<shot['start']+shot['n']*shot['speed']/30 and layer['start']+layer['n']/30>shot['start']:
            raise ValueError('背景与主镜头重叠')
        bg=list(read(names[take],layer,proxy))
        if len(bg)!=layer['n']:
            raise ValueError('背景读取不足，须重新预审')
        for b in bg:
            fg=frames[cursor]
            a=alpha[cursor-m['first']]
            if a.shape!=fg.shape[:2]:
                a=cv.resize(a,(fg.shape[1],fg.shape[0]),interpolation=cv.INTER_LINEAR)
            w=cv.cvtColor(a,cv.COLOR_GRAY2BGR)
            frames[cursor]=cv.add(cv.multiply(fg,w,scale=1/255),cv.multiply(b,255-w,scale=1/255))
            cursor+=1
    if cursor!=m['last']:
        raise ValueError('动作区间未完整覆盖')


def save_masks(root,masks):
    import numpy as np
    mat=np.stack(masks)
    digest=hashlib.sha256(mat.tobytes()).hexdigest()
    target=root/('alpha-'+digest+'.npz')
    np.savez_compressed(target,alpha=mat)
    book.seal(target)
    return digest

def load_masks(root,m):
    import numpy as np
    digest=m['alpha']
    if not re.fullmatch('[0-9a-f]{64}',digest):
        raise ValueError('无效蒙版')
    p=root/('alpha-'+digest+'.npz')
    if not book.valid(p):
        raise ValueError('蒙版已变化，请重新预审')
    with np.load(p,allow_pickle=False) as archive:
        alpha=archive['alpha']
    if (alpha.shape!=(m['last']-m['first'],480,270) or alpha.dtype!=np.uint8
        or hashlib.sha256(alpha.tobytes()).hexdigest()!=digest):
        raise ValueError('蒙版与审核记录不符')
    return alpha
