"""Review cut windows using the actual composites, before debug labels or after encoding."""
import cv2 as cv
import numpy as np

def samples(i,count,n):
    offsets={0,1,2,5,10,15,20,25,29}
    return ({j for j in offsets if j<n} if i else set()) | (
        {n-j-1 for j in offsets if j<n} if i+1<count else set())

def protected(e):
    return any(l.get('op')=='privacy' for l in e.get('layers',[]))

def caption_check(e):
    """Only repair in a known coordinate system and keep one baseline per shot."""
    import layout19
    from studio import smooth
    layout=e['layout19']
    if e.get('stack212',{}).get('mode')=='mixed':return  # validated in output coordinates by ensemble212
    if layout.get('acting209'):
        import acting209
        guarded=acting209.guard(e)
        if guarded:return guarded
    fx=layout.get('presenter11') or {}
    if e.get('_proof19') is not None:return
    if any(l.get('op') in ('focus','depth','crop') for l in e.get('layers',[])):return
    items=[]
    title=fx.get('title') or {}
    for (a,b,_),s in zip(e['lines'],layout['captions']):
        if s.get('headline_only') or s.get('embedded22'):continue
        start,stop=round(30*a)-e['start'],round(30*b)-e['start']
        boxes=[]
        for row in e.get('_tracking_rows') or []:
            f=round(row['t']*30)
            if not start<=f<stop:continue
            delta=0
            if title.get('variant')=='open' and title['start']<=f<title['end']:
                delta=round(322*(1-smooth((f-title['end']+9)/8)))
            face=row.get('face') or {}
            for k in ('mouth_box','eyes_box','box'):
                if face.get(k):
                    x,y,w,h=face[k]
                    boxes.append((1080*x,1920*y+delta,1080*w,1920*h))
            for hand in row.get('hands',[]):
                if hand.get('index'):
                    x,y=hand['index'][:2]
                    boxes.append((1080*x-25,1920*y+delta-25,50,50))
        for ob in e.get('_shot_objects') or []:
            if not ob.get('ocr_labels'):continue
            points=ob.get('trajectory') or []
            for stamp in ob.get('measured20',[]):
                f=round(stamp*30)-e.get('picture_start',e['start'])
                if not points or not start<=f<stop:continue
                t,x,y,w,h,*_=min(points,key=lambda pt:abs(pt[0]-stamp))
                if abs(t-stamp)>.085 or any(lo<=stamp<=hi for lo,hi in ob.get('occlusion_gaps',[])):continue
                delta=0
                if title.get('variant')=='open' and title['start']<=f<title['end']:
                    delta=round(322*(1-smooth((f-title['end']+9)/8)))
                boxes.append(((x-w/2)*1080,(y-h/2)*1920+delta,w*1080,h*1920))
        for l in e.get('layers',[]):
            if l.get('design_box'):boxes.append(l['design_box'])
            if l.get('op')=='privacy':
                x,y,w,h=l['rect']
                boxes.append((x*1080,y*1920,w*1080,h*1920))
        cam=layout.get('direction207',{}).get('camera')
        if cam:
            # Both extremes enclose every intermediate position of a fixed-point push.
            u,v=cam['center']
            z=cam['amount']
            boxes.extend([(x+(x-u*1080)*z,y+(y-v*1920)*z,w*(1+z),h*(1+z)) for x,y,w,h in boxes])
        detail=layout.get('interaction208') or {}
        if detail.get('spot') and start<detail['end'] and stop>detail['start']:
            px,py,r=detail['spot']
            boxes.append((px-r-12,py-r-12,2*r+24,2*r+24))
        action=e.get('stack212') or {}
        if action.get('mode')=='performance' and (action.get('kind')=='shape' or (action['start']<stop and action['end']>start)):
            if action['kind']=='shape':
                # Reserve the actual moving silhouette, not its padded encoder crop.
                pts=[p for _,_,poly in action['path'] for p in poly]
                pad=action.get('impact216',{}).get('reserve',12)
                x,y=np.min(pts,axis=0)*4-pad
                a,b=np.max(pts,axis=0)*4+pad
                boxes.append((x,y,a-x,b-y))
            else:boxes.append(action['box'])
        tile=layout19.tile(s)
        items.append((s,tile.shape[1],tile.shape[0],boxes))
    def clear(cx,cy,w,h,boxes):
        return all(abs(cx-x-a/2)>(w+a)/2+10 or abs(cy-y-b/2)>(h+b)/2+10 for x,y,a,b in boxes)
    def verified():
        return all(clear(s['cx'],s['cy'],w,h,boxes) for s,w,h,boxes in items)
    if verified():return
    if layout.get('manual') or e.get('_manual19') or protected(e) or e.get('auto_direct') is False:
        return dict(verified=False,action='已锁定的镜头存在字幕遮挡风险，保留原位置')
    old=[(s['cx'],s['cy']) for s,*_ in items]
    candidates=[(x,y) for x in range(348,733,24) for y in range(1200,1490,16)]
    if e.get('performance215'):
        candidates.extend((x,y) for x in range(180,906,12) for y in range(1112,1513,12))
    if not e.get('performance215') and e.get('direction208') and not layout.get('interaction208') and not e.get('layers') and not e.get('picture_take') and not title:
        # Reframe a tight shot only when the entire face stays in frame. Translate all obstacles together.
        top=min([row['face']['box'][1]*1920 for row in e.get('_tracking_rows',[]) if row.get('face') and row['face'].get('box')]+[300])
        for dy in range(24,min(201,round(top)-37),12):
            for x,y in [(540,1424),(540,1460),(540,1488),(420,1488),(660,1488)]:
                if all(w/2+48<=min(x,1080-x) and clear(x,y+dy,w,h,boxes) for _,w,h,boxes in items):
                    layout['rise208']=dy
                    for s,w,h,boxes in items:
                        boxes[:]=[(u,v-dy,ww,hh) for u,v,ww,hh in boxes]
                        ww,hh=s['box'][2:]
                        s.update(cx=x,cy=y,box=[round(x-ww/2),round(y-hh/2),ww,hh])
                    return dict(before=old,after=[x,y],rise=dy,verified=verified(),action='等比平移近景，字幕与面部留出间隔')
    if e.get('direction208') or e.get('spine284'):
        # Reserve a second reading band in negative space. No relaxation of collision tests.
        candidates.extend((x,y) for y in (1510,1524,216,240,264,288,312) for x in range(300,781,24))
    for x,y in sorted(candidates,key=lambda p:sum(1.5*abs(p[0]-a)+abs(p[1]-b) for a,b in old)):
        if not all(w/2+48<=min(x,1080-x) and clear(x,y,w,h,boxes) for _,w,h,boxes in items):continue
        for s,*_ in items:
            w,h=s['box'][2:]
            s.update(cx=x,cy=y,box=[round(x-w/2),round(y-h/2),w,h])
        return dict(before=old,after=[x,y],verified=verified(),action='整镜字幕避开可见人脸、手指和已读到文字的实物')
    if (e.get('performance215') or e.get('spine284')) and not title and not e.get('layers'):
        # Tight close-ups can leave only a short clean band to one side.
        def refit(s,size):
            spec=dict(s,size=size,smoke11=False)
            if s.get('runs207'):
                runs=[(t,size+6 if t==s['emphasis207'] else size,z) for t,_,z in s['runs207']]
                width=sum(round(layout19.face(v,z).getlength(t)) for t,v,z in runs)+10*(len(runs)-1)
                spec.update(runs207=runs,size=size+6,box=[0,0,width,size+6])
            return spec
        # A moving hand can consume the entire lower band. Keep the same
        # safety margins and test upper negative space before blocking.
        candidates.extend((x,y) for y in (1520,1524) for x in range(180,906,12))
        for upper,size in ((upper,size) for upper in (False,True) for size in (46,44,42,40,38)):
            if upper and size==46:
                candidates=[(x,y) for y in (240,264,288,312) for x in range(180,906,12)]
            trial=[refit(s,size) for s,*_ in items]
            sizes=[layout19.tile(v).shape[:2] for v in trial]
            for x,y in sorted(candidates,key=lambda p:abs(p[1]-1424)+abs(p[0]-540)):
                if not all(w/2+48<=min(x,1080-x) and clear(x,y,w,h,boxes) for (s,_,_,boxes),(h,w) in zip(items,sizes)):continue
                for (s,_,_,_),spec,(h,w) in zip(items,trial,sizes):
                    s.update(spec)
                    if s.get('runs207'):w,h=spec['box'][2:]
                    else:w,h=w-32,h-32
                    s.update(cx=x,cy=y,box=[x-w//2,y-h//2,w,h])
                    if s.get('runs207'):
                        for layer in e.get('stack212',{}).get('layers',[]):
                            if layer['op']=='spoken_accent':layer['box']=s['box']
                return dict(before=old,after=[x,y],verified=True,action='近景侧边安全区排版')
    if not e.get('performance215') and e.get('intent209') and not title and not e.get('layers') and not layout.get('rise208'):
        import acting209
        if acting209.safe(e) and all(w<945 and h<=160 for _,w,h,boxes in items):
            # Keep the complete picture in a dedicated 9:16 region, no facial landmark under a glyph.
            layout['acting209']=dict(mode='contain',label='完整画面留白',start=0,end=e['end']-e['start']-1)
            for s,*_ in items:
                w,h=s['box'][2:]
                s.update(cx=540,cy=1470,box=[540-w//2,1470-h//2,w,h])
            return acting209.guard(e)
    return dict(verified=False,action='字幕没有安全位置，请复核')

class Window:
    def __init__(self,events,encoded=False):
        self.events=events
        self.encoded=encoded
        self.frames={}
        self.wanted=set()
        for i,e in enumerate(events):
            n=e['end']-e['start']
            relative=samples(i,len(events),n)
            if encoded:relative=set(range(min(n,30)))|set(range(max(0,n-30),n))
            self.wanted.update(e['at']+j for j in relative)

    def add(self,j,image):
        if j in self.wanted:
            self.frames[j]=cv.resize(image,(108,192),interpolation=cv.INTER_AREA)

    def finish(self,audit):
        results=[]
        for i,right in enumerate(self.events[1:],1):
            left=self.events[i-1]
            cut=right['at']
            keys=sorted(j for j in range(max(left['at'],cut-30),min(cut+30,right['at']+right['end']-right['start'])) if j in self.wanted)
            data=dict(cut=cut,frames=keys,errors=[],warnings=[],attention=attention(left,right))
            if data['attention'].get('large_shift'):data['warnings'].append('人物视线位置明显变化，请核对构图')
            results.append(data)
            errors=data['errors']
            missing=[j for j in keys if j not in self.frames]
            if missing or not {cut-1,cut}<=self.frames.keys():
                errors.append('缺少切点核对帧')
                continue
            # Exclude the lower subtitle zone from the brightness and seam measurements.
            rgb={j:self.frames[j][:130] for j in keys}
            lum={j:cv.cvtColor(a,cv.COLOR_BGR2GRAY).astype(np.float32) for j,a in rgb.items()}
            means={j:float(a.mean()) for j,a in lum.items()}
            data['luma_step']=round(means[cut]-means[cut-1],2)
            if abs(data['luma_step'])>70:data['warnings'].append('明暗反差大，请核对是否有意切换')
            data['black']=[j for j in keys if self.frames[j].mean()<2]
            if data['black']:errors.append('切点附近有黑帧')
            flashes=[]
            for j,b in lum.items():
                if j-1 not in lum or j+1 not in lum:continue
                a,c=lum[j-1],lum[j+1]
                if abs(means[j]-means[j-1])<50 or abs(means[j]-means[j+1])<50:continue
                if np.abs(a-c).mean()<19 and np.mean(((b-a)>45)&((b-c)>45)|((a-b)>45)&((c-b)>45))>.62:flashes.append(j)
            data['flashes']=flashes
            if flashes:errors.append('相邻帧恢复原亮度，疑似单帧闪变')
            p=right.get('space20') or {}
            required=bool(p.get('join20',{}).get('seam') or (p.get('method')=='space' and p['direction']=='out'))
            diff=cv.absdiff(rgb[cut],rgb[cut-1])
            data.update(seam_required=required,mae=round(float(diff.mean()),4),
                        changed_fraction=round(float(np.mean(diff.max(axis=2)>18)),5))
            if required and (data['mae']>3 or data['changed_fraction']>.03):errors.append('已承诺衔接的焦点发生画面跳变')
        audit['encoded_cuts20' if self.encoded else 'preview_cuts20']=results
        for i,r in enumerate(results,1):
            for reason in r['errors']:
                audit['passed']=False
                audit['issues'].append(dict(shot_index=i,take=self.events[i]['take'],dimension='pixels20',
                           severity='error',detail=reason,cut=r['cut']))
        return results


def decode(path,start,sample,chain):
    """One seek for nearby samples. Follow the render clock even on VFR phone footage."""
    import subprocess as sp
    groups=[]
    for j in sample:
        if not groups or j-groups[-1][-1]>90:groups.append([])
        groups[-1].append(j)
    for group in groups:
        offset=0 if group[0]<90 else group[0]
        keep='+'.join(f'eq(n,{j-offset})' for j in group)
        filters=f"fps=30,tpad=stop_mode=clone:stop_duration=0.1,select='{keep}',{chain}"
        cmd=['ffmpeg','-nostdin','-v','error','-threads','4','-ss',str((start+offset)/30),'-i',str(path),
             '-an','-vf',filters,'-fps_mode','passthrough','-frames:v',str(len(group)),'-pix_fmt','bgr24','-f','rawvideo','-']
        with sp.Popen(cmd,stdout=sp.PIPE) as reader:
            for j in group:
                data=reader.stdout.read(1920*1080*3)
                if len(data)!=1920*1080*3:raise ValueError(f'切点预审缺少源帧 {j}')
                yield j,np.frombuffer(data,np.uint8).reshape(1920,1080,3).copy()
        if reader.returncode:raise ValueError('预审核对帧解码失败')

def attention(left,right):
    """Projected, observed positions only. A face position does not establish identity."""
    from studio import smooth
    tracks=right.get('decision20',{}).get('track_join20',[])
    def face(e,tail):
        if e.get('_proof19') is not None or protected(e) or any(l.get('op') in ('crop','focus','depth') for l in e.get('layers',[])):return
        f=e['end']-e['start']-1 if tail else 0
        title=e.get('layout19',{}).get('presenter11',{}).get('title',{})
        rows=e.get('_tracking_rows') or []
        if not rows:return
        row=min(rows,key=lambda r:abs(r['t']*30-f))
        obj=row.get('face') or {}
        if abs(row['t']*30-f)>4 or len(obj.get('all_boxes') or [])>1:return
        box=obj.get('eyes_box') or obj.get('box')
        if not box:return
        x,y,w,h=box
        dy=-e.get('layout19',{}).get('rise208',0)
        if title.get('variant')=='open' and title['start']<=f<title['end']:
            dy=round(322*(1-smooth((f-title['end']+9)/8)))
        return ('eyes' if obj.get('eyes_box') else 'face'),[round((x+w/2)*1080),round((y+h/2)*1920+dy)]
    if tracks and all(e.get('_proof19') is None and not e.get('layers') and not e.get('layout19',{}).get('presenter11',{}).get('title') for e in (left,right)):
        return dict(basis='tracked',observations=[dict(left=m['left'],right=m['right'],relative_gap=m['gap']) for m in tracks])
    a,b=face(left,True),face(right,False)
    if not a or not b or a[0]!=b[0]:return dict(basis='unmeasured')
    dist=float(np.linalg.norm((np.array(a[1])-b[1])/[1080,1920]))
    return dict(basis=a[0],left=a[1],right=b[1],offset=round(dist,4),large_shift=dist>.22)
