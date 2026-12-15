"""Render-only presenter / demonstration handoffs. Times are integer output frames."""
import math
from composition import RATIOS

DEMO=('pip','focus','cover','floating')
def smooth(x):
    x=max(0.,min(1.,x))
    return x*x*x*(10+x*(6*x-15))

def prepare(seq,pool,ratio):
    from live_media import frames_at
    out=[dict(c) for c in seq]
    bounds=list(frames_at(out))
    W,H=RATIOS[ratio]
    for i,c in enumerate(out):
        c['_frames']=bounds[i][1]-bounds[i][0]
        if not i:continue
        p=out[i-1]
        same=p['source']==c['source'] and abs(p['end']-c['start'])<.0001
        if same and p.get('volume',1)==c.get('volume',1):
            p['_join_out']=c['_join_in']=True
            # Keep a single 48 kHz clock across frame-rounded cuts of continuous narration.
            if p.get('motion') and c.get('motion'):
                start=p.get('_audio_start',p['start'])
                p['_audio_duration']=p['_frames']/30
                c['_audio_start']=round(start+p['_audio_duration'],7)
                c['_audio_duration']=max(.001,c['end']-c['_audio_start'])
        if c.get('screen_window') or p.get('screen_window'):continue
        s=c.get('motion',{})
        if not s or not p.get('motion') or s.get('transition',.58)<=0 or s.get('stage_delay'):continue
        entering=p['layout']=='solo' and c['layout'] in DEMO
        leaving=c['layout']=='solo' and p['layout'] in DEMO
        if not (entering or leaving):continue
        if not all(pool[v['source']]['w'] for v in (p,c)):continue
        screen=c if entering else p
        src=pool[screen['overlay']]
        if src['w']<=src['h'] or H<=W:continue
        if p.get('_phase') or c.get('_phase') or min(p['_frames'],c['_frames'])<10:continue
        if any(v['motion'].get('columns') or v['motion'].get('pack',{}).get('stage') for v in (p,c)):continue
        # Leave room for short clauses and early pointer actions. Never extend the cut.
        beats=[round(e['t']*30) for e in s.get('points',[]) if e.get('click')]
        duration=max(2,round(s.get('transition',.46 if entering else .4)*30))
        span=min(duration,max(4,int(c['_frames']*.64)))
        if entering:
            lead=round(s.get('screen_lead',.24 if same else .38)*30)
            lead=min(lead,span-1,p['_frames']//2)
            if p.get('_return') or p.get('overlay') or p['motion'].get('stage_delay'):lead=0
            if beats:span=min(span,lead+max(3,min(beats)-1))
            span=min(span,lead+c['_frames']-1)
            info=dict(kind='enter',early=lead,hold=0,span=span,cut=not same,
                      boundary=bounds[i][0],screen=screen['overlay'],source_time=screen['overlay_start'])
            if lead:
                p['_early']=dict(info,target={k:v for k,v in c.items() if not k.startswith('_')})
            c['_enter']=info
        else:
            hold=min(round(s.get('screen_tail',.20)*30),max(0,c['_frames']-span-2))
            end=p['overlay_start']+min(p['_frames']-1,max(0,math.floor((p['end']-p['start'])*30-.0001)))/30
            if p['motion'].get('_screen_runs'):end=(p['motion']['_screen_runs'][-1][1]-1)/30
            if p.get('loop'):end%=src['duration']
            c['_return']=dict(kind='return',early=0,hold=hold,span=span,cut=not same,
                              boundary=bounds[i][0],screen=p['overlay'],source_time=min(end,max(0,src['duration']-1/30)))
    return out

def describe(seq):
    result=[]
    for c in seq:
        h=c.get('_enter') or c.get('_return')
        if h:
            start=h['boundary']-h['early']+h['hold']
            result.append(dict(h,shot=c['id'],start=start,end=start+h['span']))
    return result

def geometry(c,prev,t,d,W,H,aspect):
    """Move the host along a smooth path about its visual anchor. Screen stays on axis."""
    import motion
    n=round(t*30)
    h=c.get('_early')
    if h and n>=c['_frames']-h['early']:
        j=n-c['_frames']
        solo=motion.pose(c,t,d,W,H,aspect)[0]
        target=h['target']
        demo=motion.pose(target,0,target['end']-target['start'],W,H,aspect)
    elif c.get('_enter'):
        h=c['_enter'];j=n
        if j+h['early']>=h['span'] and not (h['cut'] and j<6):return None
        prev_d=max(1/30,(prev.get('_frames',round((prev['end']-prev['start'])*30))-1)/30)
        solo=motion.pose(prev,prev_d,prev_d,W,H,aspect)[0]
        demo=motion.pose(c,t,d,W,H,aspect)
    elif c.get('_return'):
        h=c['_return'];j=n
        if j>=h['span']+h['hold']:return None
        solo=motion.pose(c,t,d,W,H,aspect)[0]
        prev_d=max(1/30,(prev.get('_frames',round((prev['end']-prev['start'])*30))-1)/30)
        demo=motion.pose(prev,prev_d,prev_d,W,H,aspect)
    else:return None
    entering=h['kind']=='enter'
    elapsed=j+h['early'] if entering else h['span']+h['hold']-j
    u=smooth(elapsed/h['span'])
    if h['cut'] and entering and h['early']>=4:
        u=smooth((j+h['early'])/h['early'])
    tiny,screen=demo
    # Interpolate size logarithmically. Keep the selected face point on a smooth arc.
    anchor_x,anchor_y=tiny[7:9]
    def interp(a,b):return a+(b-a)*u
    w=math.exp(interp(math.log(max(1,solo[2])),math.log(max(1,tiny[2]))))
    height=math.exp(interp(math.log(max(1,solo[3])),math.log(max(1,tiny[3]))))
    x=interp(solo[0]+solo[2]*anchor_x,tiny[0]+tiny[2]*anchor_x)-w*anchor_x
    y=interp(solo[1]+solo[3]*anchor_y,tiny[1]+tiny[3]*anchor_y)-height*anchor_y
    # Avoid crossing the operation with a large host panel.
    y+=max(0,tiny[1]-H*.47)*.35*4*u*(1-u)
    alpha=interp(solo[5],tiny[5])
    host=(x,y,w,height,interp(solo[4],tiny[4]),alpha,*motion.mix(solo[6:],tiny[6:],u))
    exposure=smooth(elapsed/max(1,min(h['early'] if entering and h['cut'] and h['early']>=4 else h['span'],h['span']*.76)))
    factor=.955+.045*u
    sx,sy,sw,sh,r,opacity=screen[:6]
    panel=(sx+sw*(1-factor)/2,sy+sh*(1-factor)/2,sw*factor,sh*factor,r,opacity*exposure,*screen[6:])
    return host,panel

