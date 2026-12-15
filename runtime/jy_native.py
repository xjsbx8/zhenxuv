"""Optional native keyframe curves over zhenxuv's clipped, privacy-safe editable layers."""
import math

PROPS={'scale':('uniform_scale','KFTypeScaleX',.05,10.),
       'x':('position_x','KFTypePositionX',-3.,3.),
       'y':('position_y','KFTypePositionY',-3.,3.),
       'opacity':('alpha','KFTypeAlpha',0.,1.)}

def schema(env):
    point=env.obj(dict(frame=env.I,**{k:env.N for k in PROPS}),['frame'])
    return env.array_of(env.obj(dict(shot=env.S,track=env.enum('人物','录屏'),points=env.array_of(point)),
                                ['shot','track','points']))

def apply(builder, requests):
    if not requests:return
    if not isinstance(requests,list) or len(requests)>1000:raise ValueError('无效原生运镜')
    rows={r['id']:r for r in builder.timeline['shots']}
    for req in requests:
        row=rows.get(req['shot'])
        track=req['track']
        if not row or row['mode']!='editable' or track not in ('人物','录屏'):
            raise ValueError('目标镜头不可分层，不能追加原生运镜')
        clip=next((c for c in builder.job['clips'] if c.get('shot')==row['id'] and c['track']==track),None)
        if not clip or clip['kind']!='video' or 'native_curves' in clip:
            raise ValueError('目标视频轨道不存在或重复')
        if row.get('visible_frames') or row.get('layout') in ('focus','cover','product') and builder.seq[int(row['id'][1:])-1].get('motion'):
            raise ValueError('已有合成运镜，不能再次叠加原生动画')
        pts=req['points']
        if not 2<=len(pts)<=500:raise ValueError('每轨需要 2–500 个关键帧')
        last=-1
        keys=set(pts[0])-{'frame'}
        if not keys or not keys<=PROPS.keys():raise ValueError('缺少有效运镜属性')
        curves={PROPS[k][0]:[] for k in sorted(keys)}
        for pt in pts:
            f=pt['frame']
            if type(f)!=int or not last<f<row['frames'][1]-row['frames'][0] or set(pt)-{'frame'}!=keys:
                raise ValueError('关键帧需在镜内严格递增且各点属性一致')
            last=f
            for k in sorted(keys):
                code,_,lo,hi=PROPS[k];value=pt[k]
                if type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi:
                    raise ValueError('关键帧参数越界 '+k)
                if k=='scale':value*=clip['sx']
                if k in ('x','y'):value+=clip[k]
                curves[code].append([round(f*1000000/30),value])
        clip['native_curves']=curves
        row.setdefault('native',{})[track]=pts

def verify(job,content):
    props={v[0]:v[1] for v in PROPS.values()}
    count=0
    for track in content['tracks']:
        clips=[c for c in job['clips'] if c['track']==track['name']]
        for c,seg in zip(clips,track['segments'],strict=True):
            if not c.get('native_curves'):continue
            groups=seg['common_keyframes']
            actual={g['property_type']:g['keyframe_list'] for g in groups}
            if len(actual)!=len(groups) or len(groups)!=len(c['native_curves']):raise ValueError('原生关键帧组丢失')
            for code,pairs in c['native_curves'].items():
                found=actual.get(props[code],[])
                if len(found)!=len(pairs):raise ValueError('原生关键帧数量不符 '+code)
                for point,(t,v) in zip(found,pairs):
                    if point['time_offset']!=t or not 0<=t<c['duration'] or len(point['values'])!=1 or not math.isclose(point['values'][0],v,abs_tol=1e-6):
                        raise ValueError('原生关键帧时间或数值不符')
                    count+=1
    return count
