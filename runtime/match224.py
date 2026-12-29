"""Choose recurring foreground and geometry from unlabeled footage."""
from collections import defaultdict,Counter
import json,math
import cv2 as cv,numpy as np
from index224 import read

def load(path):return json.loads(path.read_text('utf8'))

def candidates(out,info):
    # Prefer sizable, unobstructed foreground with similar aspect across unrelated takes.
    pool=defaultdict(list); views=[]
    for k,m in info.items():
        if m['orientation_review']:continue
        rows=load(out/(k+'.json'))
        with (out/(k+'.bin')).open('rb') as stream:
            for idx,r in enumerate(rows):
                stream.seek(r['offset'])
                im=cv.imdecode(np.frombuffer(stream.read(r['size']),np.uint8),1)
                h,w=im.shape[:2]
                if r['t']<.75 or r['t']>m['duration']-.75:continue
                for cls,prob,x,y,a,b in r['boxes']:
                    if (prob<.42 or min(x,y,w-x-a,h-y-b)<3 or not .18*w<=b<=.56*w or
                        not .12*w<=a<=.54*w or not .34<a/b<1.7):continue
                    # Orientation and handedness must agree within a run. Never infer personal identity.
                    if cls=='person':continue
                    patch=im[y:y+b,x:x+a]
                    gray=cv.cvtColor(patch,cv.COLOR_BGR2GRAY)
                    sat=cv.cvtColor(patch,cv.COLOR_BGR2HSV)[:,:,1]
                    if gray.std()<22:continue
                    center=((x+a/2)/w,(y+b/2)/h)
                    scale=b/w
                    detail=min(1,float(gray.std())/60)
                    rank=prob+.13*detail+.12*float(np.mean(sat>90))+.08*min(1,scale/.35)
                    pool[cls].append(dict(k=k,t=r['t'],box=[x,y,a,b],p=prob,rank=rank,center=center,
                        ratio=a/b,scale=scale,cls=cls))
                if min(r['t'],m['duration']-r['t'])<1.1:continue
                if any(c in ('cell phone','remote','book','laptop') and p>.38 and a*b>1100 for c,p,x,y,a,b in r['boxes']):continue
                if any(c=='person' and p>.48 and b>h*.21 for c,p,x,y,a,b in r['boxes']):continue
                # Select the strongest wide slice without tracking individual lights.
                thumb=cv.resize(im,(96,round(96*h/w)),interpolation=cv.INTER_AREA)
                gray=cv.cvtColor(thumb,cv.COLOR_BGR2GRAY)
                hsv=cv.cvtColor(thumb,cv.COLOR_BGR2HSV)
                local=[]
                for j in range(5):
                    y=round((len(gray)-54)*(.23+j*.119))
                    a=gray[y:y+54];b=hsv[y:y+54]
                    if min(a.shape)<44 or a.mean()<30 or a.std()<24:continue
                    f=cv.GaussianBlur(a,(9,9),2).astype('f')
                    sym=float(np.corrcoef(f.flatten(),f[:,::-1].flatten())[0,1]) if f.std()>2 else 0
                    if not np.isfinite(sym):sym=0.
                    focus=min(1,cv.Laplacian(a,cv.CV_32F).var()/1350)
                    color=float(np.mean((b[:,:,1]>88)&(a>68)))
                    lit=float(np.mean((a>135)&(a<246)))
                    merit=.45*min(1,a.std()/68)+.24*focus+.6*min(.42,color)+.34*min(.36,lit)+.25*sym-.022*abs(2-j)
                    feat=cv.resize(thumb[y:y+54],(12,7),interpolation=cv.INTER_AREA)
                    local.append(dict(k=k,t=r['t'],cy=(y+27)/len(gray),score=float(merit),sym=sym,
                                  feature=feat,light=float(a.mean()),color=color))
                if local:views.append(max(local,key=lambda x:x['score']))
    return pool,views

def family(pool):
    chains=[]
    for cls,items in pool.items():
        for seed in items:
            group={}
            for a in items:
                dx=abs(a['center'][0]-seed['center'][0])
                if dx>.17 or abs(math.log(a['scale']/seed['scale']))>.35 or abs(math.log(a['ratio']/seed['ratio']))>.36:continue
                fit=a['rank']-.45*dx-.22*abs(math.log(a['ratio']/seed['ratio']))
                if a['k'] not in group or fit>group[a['k']][0]:group[a['k']]=(fit,a)
            if len(group)>=3:
                chains.append((sum(v[0]**2 for v in group.values()),[v[1] for v in group.values()]))
    return max(chains,key=lambda t:t[0])[1] if chains else []

def burst_groups(cuts):
    groups=[]
    for c in cuts:
        if not groups or c-groups[-1][-1]>6:groups.append([])
        groups[-1].append(c)
    return [g for g in groups if len(g)>=4]

def stable_pool(views,info):
    from concurrent.futures import ThreadPoolExecutor
    all_by_key=defaultdict(list)
    for item in sorted(views,key=lambda x:x['score'],reverse=True):
        rows=all_by_key[item['k']]
        if len(rows)<12 and all(abs(item['t']-x['t'])>3 for x in rows):rows.append(item)
    def check(k):
        result=[]
        cap=cv.VideoCapture(info[k]['proxy'])
        for v in all_by_key[k]:
            first=max(0,int((v['t']-.78)*cap.get(5)))
            cap.set(1,first)
            seq=[]
            for j in range(round(1.56*cap.get(5))):
                if not cap.grab():break
                if j%4:continue
                ok,im=cap.retrieve()
                if not ok:break
                w=160;h=round(w*im.shape[0]/im.shape[1])
                y=round(v['cy']*h)-45
                seq.append(cv.cvtColor(cv.resize(im,(w,h),interpolation=cv.INTER_AREA)[y:y+90],cv.COLOR_BGR2GRAY))
            if len(seq)<8:continue
            delta=[cv.absdiff(x,y).mean() for x,y in zip(seq,seq[1:])]
            speed=float(np.median(delta))
            if np.max(delta)>57 or speed>36:continue
            v.update(motion=speed,score=v['score']-.014*abs(speed-10)-.009*np.std(delta))
            result.append(v)
        cap.release()
        return result
    with ThreadPoolExecutor(3) as ex:
        return [r for rows in ex.map(check,all_by_key) for r in rows]

def shortlist(out,info,ref):
    raw,views=candidates(out,info)
    anchors=family(raw) if ref['reference']['intent']=='anchor_cut' else []
    views=stable_pool(views,info)
    rank=Counter()
    chosen=[]
    def pick(weight,eligible=lambda v:True):
        options=[]
        for v in views:
            if not eligible(v) or any(v['k']==u['k'] and abs(v['t']-u['t'])<5 for u in chosen):continue
            if chosen and chosen[-1]['k']==v['k']:continue
            diff=min([float(cv.absdiff(v['feature'],u['feature']).mean()) for u in chosen]+[100.])
            if diff<16:continue
            quality=v['score']+weight(v)-rank[v['k']]*.18+.002*min(65,diff)
            options.append((quality,v))
        if not options:return False
        v=max(options,key=lambda z:z[0])[1]
        chosen.append(v);rank[v['k']]+=1
        return True
    def detail(v):return .55*v['sym']
    for j in range(10):
        if not pick(detail,lambda v:v['sym']>.51 and v['motion']<22):break
    aligned=len(chosen)
    for j in range(54):
        if not pick(lambda v:.18*v['color']):break
    views=[{k:val for k,val in r.items() if k!='feature'} for r in chosen]
    return dict(anchors=anchors,geometry=views[:aligned],wide=views[aligned:],bursts=burst_groups(ref['cuts']))

def sheet(out,info,short):
    rows=[]
    for key in ('anchors','geometry','wide'):
        for v in short[key]:
            k=v['k']
            row=min(load(out/(k+'.json')),key=lambda r:abs(r['t']-v['t']))
            with (out/(k+'.bin')).open('rb') as f:
                f.seek(row['offset']);im=cv.imdecode(np.frombuffer(f.read(row['size']),np.uint8),1)
            if 'box' in v:
                x,y,w,h=v['box'];cv.rectangle(im,(x,y),(x+w,y+h),(0,255,255))
                cy=(y+h/2)/len(im)
            else:cy=v['cy']
            start=max(0,min(len(im)-152,round(cy*len(im)-76)))
            im=cv.resize(im[start:start+152],(244,137))
            cv.putText(im,key[0]+k+' %.1f'%v['t'],(2,14),0,.43,(0,255,255),1,cv.LINE_AA)
            rows.append(im)
    if rows:
        while len(rows)%5:rows.append(np.zeros_like(rows[0]))
        (out/'picks.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(rows[i:i+5]) for i in range(0,len(rows),5)]))[1])

if __name__=='__main__':
    import sys
    from pathlib import Path
    from index224 import write
    cv.setNumThreads(1);out=Path(sys.argv[1]);info=load(out/'files.json')
    short=shortlist(out,info,load(out/'reference.json'))
    write(out/'short.json',short)
    sheet(out,info,short)
    print(short['anchors'],short['bursts'])
