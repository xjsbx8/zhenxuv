"""Reference-led montage. Only the measured cadence, not the old timeline, is input."""
from pathlib import Path
import cv2 as cv,numpy as np
import math,json
from concurrent.futures import ThreadPoolExecutor
import lock224,match224,index224

def align_groups(ref):
    n=ref['n']
    # Collapse bursts too fast to read. The longest sustained matches earn extra time.
    bursts=match224.burst_groups(ref['cuts'])
    return [b for b in bursts if b[0]>.055*n and b[-1]<n*.89]

def beat(ref):
    intervals=np.diff([0]+ref['cuts']+[ref['n']])
    readable=intervals[(intervals>=12)&(intervals<=34)]
    expected=np.clip(np.median(readable) if len(readable) else 18,15,20)
    return round(ref['n']/expected/4)*4 or 4

def describe(out,views):
    import landmark
    vocab=landmark.labels+[
        ('an ornate ceiling inside an elegant building','穹顶','wide'),
        ('an ornate hallway with columns and arches','回廊','wide'),
        ('the illuminated grand lobby of a luxurious hotel','大堂','wide'),
        ('an escalator and handrails inside a shopping mall','扶梯','motion'),
        ('cinematic view of a lit street at night','夜街','wide'),
        ('a neon cityscape at night with glowing signs','霓虹','wide'),
        ('a broad avenue with lamps and trees','林荫道','motion'),
        ('illuminated buildings reflected on the water at night','水岸','wide'),
        ('a closeup of the floor or pavement without scenery','地面','skip'),
        ('an empty wall or a hedge blocking the view','遮挡','skip'),
        ('a close up of a metal railing','栏杆','skip'),
        ('a commercial advertisement or a text sign','广告牌','skip')]
    vision=landmark.Vision(vocab)
    images=[]
    for v in views:
        k=v['k'];r=min(match224.load(out/(k+'.json')),key=lambda r:abs(r['t']-v['t']))
        with (out/(k+'.bin')).open('rb') as stream:
            stream.seek(r['offset']);image=cv.imdecode(np.frombuffer(stream.read(r['size']),np.uint8),1)
        y=round(len(image)*v['cy']-76)
        chip=image[y:y+152]
        images.append(chip)
        g=cv.cvtColor(chip,cv.COLOR_BGR2GRAY)
        v['acutance']=float(cv.Laplacian(g,cv.CV_32F).var()/max(1,cv.Sobel(g,cv.CV_32F,1,0).var()+cv.Sobel(g,cv.CV_32F,0,1).var()))
        v['texture']=float(np.mean(cv.Canny(g,60,155)>0))
    for j in range(0,len(views),8):
        feats,probs=vision.read(images[j:j+8])
        for i,(vec,sc) in enumerate(zip(feats,probs)):
            v=views[j+i];top=int(np.argmax(sc))
            v['tag']=vocab[top][1];v['role']=vocab[top][2]
            v['vec']=vec
            v['merit']=float(v['score']+.28*min(1,v['texture']/.13)+.18*min(.5,v['color'])-.02*max(v['motion']-15,0)+
                (.1 if v['role']=='wide' else 0)-(.7 if v['role']=='skip' else 0))

def assembly(out,info,ref,short):
    bursts=align_groups(ref)
    n=ref['n'];unit=n/beat(ref)
    views=short['wide']+short['geometry']
    if len(views)<4:raise ValueError('可用环境变化不足')
    describe(out,views)
    def track(v):
        return lock224.sample(info[v['k']],v,max(6,round(unit*.4)),True)
    with ThreadPoolExecutor(3) as pool:
        moving=[s for s in pool.map(track,short['anchors']) if s]
    locked=lock224.register(moving)
    aligned=[v for v in short['geometry'] if v['role']!='skip' and v['motion']<18 and v['texture']>.16 and v['acutance']>.054]
    aligned=sorted(aligned,key=lambda v:v['sym']+.35*v['merit'],reverse=True)
    # Align the order of runs to the reference, carry over only independently feasible matches.
    groups=[]
    for i,b in enumerate(bursts):
        detail=i==0 and len(locked)>=3
        if detail:
            run=locked[:min(7,len(b)+1)]
            for v in run:
                v.pop('path',None)
        elif len(aligned)>=3:
            run=[]
            for a in aligned:
                if any(a['k']==z['k'] for z in run):continue
                take=lock224.sample(info[a['k']],a,max(7,round(unit*.5)))
                if take:
                    take.update(kind='axis')
                    run.append(take)
                if len(run)>=min(5,len(b)):break
            aligned=[]
        else:continue
        if len(run)<3:continue
        last=sum(s['n'] for s in run)
        at=round(round(np.mean(b)/unit)*unit-last*.5)
        if at<20 or at+last>n-45 or (groups and at-groups[-1][1]<27):continue
        groups.append((at,at+last,run))
    reserved={(s['k'],s['t']) for _,_,run in groups for s in run}
    pool=[v for v in views if (v['k'],v['t']) not in reserved and v['role']!='skip']
    guide=[];used=[];at=0
    # Similar imagery within a phrase, a fresh premise after the next burst.
    for pos,(start,end,run) in enumerate(groups+[(n,n,[])]):
        if run==[] and start!=n:continue
        gap=start-at
        if gap<1:continue
        nearby=[f for f in ref['cuts'] if at+10<f<start-10]
        desired=max(1,round(gap/max(24,min(42,1.46*unit+5))))
        count=min(desired,max(1,round((len(nearby)+1)*.76)))
        if end==n:count=max(1,count-1)
        stops=[at]
        for j in range(1,count):
            target=at+(gap-(min(35,gap*.25) if end==n else 0))*j/count
            near=[f for f in nearby if stops[-1]+18<=f<=start-19*(count-j)]
            q=min(near,key=lambda x:abs(target-x)) if near else target
            if abs(q-target)>10:q=target
            point=round(round(q*2/unit)*unit/2)
            if point>=stops[-1]+17 and start-point>=18:stops.append(point)
        stops.append(start)
        for j,(a,z) in enumerate(zip(stops,stops[1:])):
            print('phrase',a,z,'remaining',len(pool)-len(used),flush=True)
            def score(v):
                duplicate=max([float(v['vec']@x['vec']) for x in used]+[0])
                diversity=sum(v['k']==x['k'] for x in used)
                # Environment to foreground and back, retain location if possible.
                bridge=(run[0] if run and z==start else guide[-1] if guide and j==0 else {})
                relevance=.27 if bridge.get('k')==v['k'] else 0.
                # Keep related settings in adjacent cuts but avoid repeating the same location.
                continuity=.085 if used and v['tag']==used[-1]['tag'] and j else 0
                if used and j and v['k']==used[-1]['k']:continuity=0
                direction=continuity-.12*max(0,v['cy']-.48)+.08*(1-abs(v['light']/160-a/n))
                return (v['merit']-.08*diversity-.11*int(a==0 and v['motion']>12)-1.34*max(0,duplicate-.67)
                        +relevance+direction+.1*v['sym']*(not used or z==n))
            candidates=sorted(pool,key=score,reverse=True)
            picked=None
            for v in candidates:
                if used and v['k']==used[-1]['k']:continue
                if any(v is x for x in used):continue
                if v['texture']<.134 or v['acutance']<.054 or v['motion']>20 or v['t']-(z-a)/60<0:continue
                if any(v['k']==s['k'] and abs(v['t']-s['t'])<3 for _,_,seq in groups for s in seq):continue
                s=lock224.sample(info[v['k']],v,z-a)
                if s:
                    picked=s
                    used.append(v)
                    break
            if not picked:raise ValueError('没有足够的稳定镜头支撑参考节奏')
            guide.append(picked)
        guide.extend(run)
        at=end
    at=0
    for s in guide:
        s.pop('vec',None)
        s['at']=at;at+=s['n']
        s['why']={'scene':'保留场地与运动方向','detail':'连续变景，保持前景位置与比例','axis':'以画面中轴和透视呼应上一镜'}[s['kind']]
    assert at==n
    return guide

def plan(out,short=None):
    ref=match224.load(out/'reference.json');info=match224.load(out/'files.json')
    short=short or match224.shortlist(out,info,ref)
    match224.sheet(out,info,short)
    guide=assembly(out,info,ref,short)
    print('shots',[(s['k'],s.get('tag') or s['cls'],s['n'],s['kind']) for s in guide],flush=True)
    index224.write(out/'edit.json',guide)
    return guide

if __name__=='__main__':
    import sys
    cv.setNumThreads(2)
    d=Path(sys.argv[1]);plan(d,match224.load(d/'short.json'))
