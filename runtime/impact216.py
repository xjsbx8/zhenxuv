"""Subject-relative visual accents. All coordinates in the actual composite."""
import math
import cv2 as cv
import numpy as np

def plan(e,p,previous):
    import ensemble212 as en
    if p['kind']!='shape':
        if p.get('carry') and previous and previous.get('kind')=='shape':
            old=previous['path'][-1][1]
            new=p['path'][0][1]
            length=math.dist(old,new)
            if length>=26 and p['end']-p['start']>=12:
                p['relay216']=dict(direction=[(old[k]-new[k])/length for k in range(2)],
                                   from_word=previous['word'],frames=min(9,(p['end']-p['start'])//2))
                p['review']=sorted(set(p['review']+[p['start']+3]))
        return
    polys=[np.asarray(o)*4 for _,_,o in p['path']]
    area=np.array([cv.contourArea(q.astype('float32')) for q in polys])
    points=np.vstack(polys)
    x,y=points.min(0)
    r,b=points.max(0)
    radius=max(np.linalg.norm(poly-np.array(pos)*4,axis=1).max() for poly,(_,pos,_) in zip(polys,p['path']))
    shift=min(55.,radius*.20)
    clear=not p['partial'] and min(x,y,1080-r,1920-b)>shift+22
    seen=0
    for row in e.get('_tracking_rows',[]):
        if not p['start']-2<=round(row['t']*30)<=p['end']+2:continue
        face=row.get('face') or {}
        if not face.get('box'):clear=False;break
        seen+=1
        if en.rects([x,y,r-x,b-y],[v*k for v,k in zip(face['box'],[1080,1920,1080,1920])],shift+20):
            clear=False;break
    clear=clear and seen>=len(polys) and area.min()>.68*area.max() and area.max()<1080*1920*.20
    dur=p['end']-p['start']
    large=bool(clear and dur>=15)
    p['impact216']=dict(style='settle' if large else 'trace',gain=float(shift/max(1,radius)) if large else 0.,
        reserve=int(math.ceil(shift+21)) if large else 14,side=1 if p['path'][0][1][0]<135 else -1,
        reason='轮廓完整且脸部留有空间' if large else '边缘、遮挡或时长限制，仅沿原景勾边')
    p['review']=sorted(set(p['review']+[p['start']+dur//3]))

def scale(spec,i,a,peak,b,strength):
    if not spec:return 1+strength*.052
    # Grow into the observed landing, then settle without a second bounce.
    u=max(0,i-peak)/max(1,b-peak-1)
    return 1+spec['gain']*strength*(.64+.36*math.exp(-6*u))

def paint(plate,alpha,edge,color,spec,phase,strength):
    h,w=alpha.shape
    # Shared light direction for the reveal and the following motion.
    band=np.linspace(0,1,w,dtype='float32')
    if spec['side']<0:band=band[::-1]
    light=np.exp(-((band-(phase*1.4-.2))/.16)**2)
    rim=edge>36
    base=np.array(color,'float32')
    shine=np.uint8(base+(255-base)*light[:,None])
    plate[rim,:3]=np.broadcast_to(shine,(h,w,3))[rim]
    coverage=np.maximum(alpha,edge)
    if spec['style']=='settle':
        shadow=cv.GaussianBlur(cv.resize(alpha,(max(1,w//4),max(1,h//4))),(13,13),2.1)
        blurred=cv.resize(shadow,(w,h))
        under=np.zeros_like(alpha)
        under[8:]=blurred[:-8]//2
        plate[(under>coverage),:3]=(19,14,12)
        coverage=np.maximum(coverage,under)
    plate[:,:,3]=np.uint8(coverage*strength)

def relay(line,p,locate,i):
    spec=p.get('relay216')
    if not spec:return
    u=(i-p['start'])/spec['frames']
    if not 0<=u<1:return
    v=np.array(spec['direction'])
    normal=np.array([-v[1],v[0]])
    tip=locate(i)
    def point(t):
        return tuple(np.int32(tip+v*(69-47*t)+normal*12*math.sin(math.pi*t)))
    cv.line(line,point(max(0,u-.32)),point(u),round(246*(1-u*u)),5,cv.LINE_AA)
    cv.circle(line,point(u),4,round(255*(1-u*u)),-1,cv.LINE_AA)


def check_join(events,i):
    """Recheck after edit/repair, before trusting a cue from a preceding shot."""
    e=events[i]
    p=e.get('stack212') or {}
    r=p.get('relay216')
    turn=(e.get('performance215') or {}).get('reveal216')
    if not r and not (turn and 'display_frame' in turn):return
    if not i:return '缺失铺垫镜头'
    prev=events[i-1]
    if prev['take']!=e['take'] or prev['last']+1!=e['first']:return '铺垫与回应已脱离原拍次或原句'
    if r:
        old=prev.get('stack212') or {}
        if (not p.get('carry') or old.get('kind')!='shape' or old.get('word')!=r['from_word']
           or abs(prev['end']-e['start'])>5 or old.get('ink')!=p.get('ink')):
            return '动作接续的原始展示或衔接已变化'
        a,b=old['path'][-1][1],p['path'][0][1]
        mag=math.dist(a,b)
        if mag<26 or math.dist(r['direction'],[(a[k]-b[k])/mag for k in range(2)])>.01:
            return '引导方向与实拍落点不符'
    if turn and 'display_frame' in turn:
        idx=int(turn['offset']>0)
        if (prev['last']!=turn['source'] or idx>=len(e['lines'])
            or not e['lines'][idx][2].startswith(turn['cue'])
            or abs(e['lines'][idx][0]-turn['at'])>1/30
            or round(turn['at']*30)-e['start']!=turn['display_frame']):
            return '反转字幕与实际原声不符'

