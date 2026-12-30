"""Movement and continuity in actual screen coordinates, drawn as a separate alpha track."""
import math
import re
import cv2 as cv
import numpy as np
import performance214 as obs
import sequence215 as story
import interaction22

def clean_path(v):
    # Remove thin bright connections to clothing before testing available negative space.
    buf=np.zeros((480,270),np.uint8)
    cv.fillPoly(buf,[np.int32(v['poly'])],255)
    buf=cv.morphologyEx(buf,cv.MORPH_OPEN,cv.getStructuringElement(cv.MORPH_ELLIPSE,(9,9)))
    contours=cv.findContours(buf,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]
    if not contours:return []
    primary=max(contours,key=cv.contourArea)
    if cv.contourArea(primary)<v['area']*.68:return []
    return cv.approxPolyDP(primary,1.5,True).reshape(-1,2).tolist()

def phase(rows,group,anchor,n):
    # Match the change of speed as the speaker settles a prop or reaches the end of a stroke.
    lo=group[0][0];hi=min(group[-1][0]+1,n)
    def cost(j):
        t,xy,v=group[j]
        speeds=[obs.dist(xy,group[k][1]) for k in [j-1,j+1]]
        return abs(t-anchor)*.6+sum(speeds)*.34-(v.get('strength',0)*3 if isinstance(v,dict) else 0)
    apex=group[min(range(1,len(group)-1),key=cost)][0]
    return lo,apex,hi

def cadence(e):
    """Track a local face change only when both sides of the peak have observations."""
    rows=e.get('_tracking_rows',[])
    expr=[(round(v['t']*30),float(v['face'].get('arousal',0))) for v in rows if v.get('face')]
    peak=max(expr,key=lambda x:x[1],default=None)
    if not peak or peak[1]-float(np.median([v for _,v in expr]))<.09:return None
    if not any(t<peak[0]-3 for t,_ in expr) or not any(t>peak[0]+3 for t,_ in expr):return None
    return peak[0]

def compose_plan(events,index,*,observed=None):
    import ensemble212 as en
    refs=story.lessons(index)
    last=None
    last_end=-500
    for j,e in enumerate(events):
        meta=e.get('performance215')
        if not meta or e.get('focus')!='compose' or not e.get('layout19'):last=None;continue
        g=en._gated(e)
        e.setdefault('pulse',{})['response_peak215']=cadence(e)
        rows=e.get('_tracking_rows',[])
        n=e['end']-e['start']
        if g or not rows or e.get('screen212') or e.get('actions') or e.get('stack212') or n<15:
            last=None;continue
        if any(l.get('op') not in ('type','ring','zoom','crop') for l in e.get('layers',[])):
            last=None;continue
        txt=''.join(e['captions']).replace('|','')
        raw=''.join(x[2] for x in index['takes'][e['take']]['lines'][e['first']:e['last']+1])
        if any(story.BLOCK.search(t) or story.BAD.search(t) for t in [raw,txt]):
            last=None;continue
        role=meta['beat']
        if role not in ('show','use'):last=None;continue
        ref=refs.get('shape' if role=='show' else 'tool')
        proof=observed if len(events)==1 else None
        if proof:ref=dict(source='measured_object',frame=proof['frame'])
        if not ref: last=None;continue
        keyword=e.get('keyword','')
        if not keyword: last=None;continue
        anchor=en._voice(e,keyword,e['first'])
        if anchor is None:
            # Corrected ASR may still have a time-certified part of a noun.
            parts=[en._voice(e,ch,e['first']) for ch in keyword if ch in raw and len(keyword)>1]
            anchor=next((a for a in parts if a is not None),None)
        if anchor is None or not 0<=anchor<n:last=None;continue
        choices=[]
        for kind in (('shape','hand') if role=='show' else ('tool','hand')):
            if proof and kind!='shape':continue
            group=interaction22.pick(rows,kind,anchor,n,meta['observed'].get('grip',0)>0,e['layout19'].get('source_text22'),show=role=='show')
            if not group:continue
            if kind=='hand' and not any(r.get('hands') for r in rows if abs(30*r['t']-anchor)<18):continue
            lo,apex,hi=phase(rows,group,anchor,n)
            if e['at']+lo-last_end<9 and e['layout19'].get('presentation')!='auto':continue
            if kind=='shape':
                # Exclude shadows and stationary clothing. Only copy moving image pixels.
                if max(obs.dist(q,group[0][1]) for _,q,_ in group)<4 and not all(v['grip'] for _,_,v in group):continue
                if any(v['cy']>394 or v['area']>34800 for _,_,v in group):continue
                if any(not clean_path(v) for _,_,v in group):continue
                import choice25
                if not choice25.bound_shape(group,proof):continue
            elif any(p[1]>357 or p[1]<34 for _,p,_ in group):continue
            if last and kind==last['kind'] and e['at']+lo-last_end<32 and e['layout19'].get('presentation')!='auto':continue
            score=(6 if kind=='shape' else 3 if kind=='tool' else 0)+min(1,(hi-lo)/30)-abs(apex-anchor)/32
            choices.append((score,kind,group,lo,apex,hi))
        if not choices:last=None;continue
        _,kind,group,lo,peak,hi=max(choices,key=lambda q:q[0])
        # A visual link is not a claim that two similar-looking objects are identical.
        carry=bool(last and last['kind']=='shape' and kind in ('tool','hand') and e['at']+lo-last_end<58 and e['take']==events[j-1]['take']
                   and e['first']==events[j-1]['last']+1)
        if carry and (e['layout19'].get('source_text22') or any(r.get('cut22') for r in rows) or abs(e['start']-events[j-1]['end'])>5 or
                      events[j-1]['at']+events[j-1]['end']-events[j-1]['start']!=e['at'] or
                      meta.get('predecessor')!=j-1):carry=False
        color=last['ink'] if carry else e.get('_tint207','#FFE7AC')
        path=[[t,xy,clean_path(v) if kind=='shape' else []] for t,xy,v in group]
        if kind=='shape' and any(not poly for _,_,poly in path):last=None;continue
        name='subject_lift' if kind=='shape' else 'gesture_ink'
        rect=bound(path,kind)
        if kind!='shape' and rect[1]+rect[3]>1554: last=None;continue
        partial=kind=='shape' and any(obs.cropped(v) for _,_,v in group)
        layers=[en.layer('subject' if kind=='shape' else 'guide',name,lo,hi,box=rect)]
        if kind=='shape':layers.append(en.layer('guide','ink_edge',lo,hi,box=rect))
        p=dict(mode='performance',kind=kind,start=lo,anchor=peak,end=hi,path=path,box=rect,ink=color,
               partial=partial,carry=carry,word_frame=anchor,word=keyword,reference=ref,declined=[],
               layers=layers,review=sorted({lo,(lo+peak)//2,peak,(peak+hi)//2,hi-1}))
        if carry and kind in ('tool','hand'):
            dx=last['path'][-1][1][0]-path[0][1][0]
            if abs(dx)>20:p['entry_side']=1 if dx>0 else -1
        import impact216
        impact216.plan(e,p,last)
        if e['layout19'].get('source_text22'):
            p['protect_text22']=e['layout19']['source_text22']
        p['interaction22']=dict(mode='contour' if kind=='shape' else 'contact',samples=len(group),
                                travel=round(max(obs.dist(q,group[0][1]) for _,q,_ in group),2),weight=1.)
        # Single attention owner. Explicit edits and privacy were vetoed above.
        e['layers']=[];e['layers_json']='[]'
        e['stack212']=p
        m=e['layout19']
        for key in ('direction207','interaction208','acting209','rise208','presenter11'):
            if m.pop(key,None):p['declined'].append(key)
        for c in m['captions']:
            for key in ('headline_only','runs207','emphasis207','accent207','serif11'):c.pop(key,None)
        e['_tint207']=color
        if kind=='shape' and not m.get('source_text22'):
            # Keep all pages on the side away from the lifted subject.
            edge=min(pt[0] for _,_,poly in path for pt in poly)*4
            right=max(pt[0] for _,_,poly in path for pt in poly)*4
            for c in m['captions']:
                if max(edge,1080-right)>=c['box'][2]+88:
                    c['cx']=round((edge+24)/2 if edge>1080-right else (1080+right-24)/2)
                    c['box'][0]=c['cx']-c['box'][2]//2
        label=en._caption(e,keyword,anchor,62)
        if label:layers.append(label)
        e['pulse']['design']='performance_'+kind
        last=p;last_end=e['at']+hi

def bound(path,kind):
    xy=np.array([pt for _,pos,poly in path for pt in (poly if kind=='shape' else [pos])])*4
    u,v=np.maximum(0,xy.min(0)-84)//2*2
    r,b=np.minimum([1080,1920],xy.max(0)+86)//2*2
    return list(map(int,(u,v,r-u,b-v)))

def validate(e):
    p=e['stack212']
    import ensemble212
    f=[q[0] for q in p['path']]
    if any(r.get('cut22') and f[0]<round(r['t']*30)<=f[-1] for r in e.get('_tracking_rows',[])):
        return ['轨迹跨越原始切点']
    if (ensemble212._gated(e) or e['layers'] or p['start']!=f[0] or p['end']!=f[-1]+1
        or not f[0]<=p['anchor']<=f[-1] or any(not 0<b-a<=4 for a,b in zip(f,f[1:]))
        or p['box']!=bound(p['path'],p['kind'])):return ['手持轨迹、遮挡或时钟不连续']
    return []

def drawing(im,e,i,mark,sink):
    from panel212 import _smooth,_over
    import impact216
    p=e['stack212']
    x,y,w,h=p['box'];path=p['path']
    a,peak,b=p['start'],p['anchor'],p['end']
    strength=min(_smooth((i-a+1)/max(2,min(7,peak-a+1))),_smooth((b-i)/max(2,min(8,b-peak))))
    phase=(i-a+1)/(b-a)
    color=tuple(bytes.fromhex(p['ink'].lstrip('#'))[::-1])
    local=lambda pt:np.asarray(pt,dtype='float32')*4-[x,y]
    src=im[y:y+h,x:x+w]
    plate=np.zeros((h,w,4),np.uint8)
    if p['kind']=='shape':
        # A moving matte uses two adjacent observations. Avoid carrying a frozen still.
        pair=sorted(path,key=lambda q:abs(q[0]-i))[:2]
        def raster(v):
            alpha=np.zeros((h,w),np.uint8)
            cv.fillPoly(alpha,[local(v[2]).astype('int32')],255,cv.LINE_AA)
            return cv.morphologyEx(alpha,cv.MORPH_OPEN,cv.getStructuringElement(cv.MORPH_ELLIPSE,(17,17)))
        mask=raster(pair[0])
        centre=local(pair[0][1])
        if pair[0][0]!=i:
            left=max((r for r in path if r[0]<i),key=lambda r:r[0])
            right=min((r for r in path if r[0]>i),key=lambda r:r[0])
            ratio=(i-left[0])/(right[0]-left[0])
            centre=local(left[1])*(1-ratio)+local(right[1])*ratio
            def move(v):
                mat=np.eye(2,3,dtype='float32');mat[:,2]=centre-local(v[1])
                return cv.warpAffine(raster(v),mat,(w,h))
            mask=cv.addWeighted(move(left),1-ratio,move(right),ratio,0)
            mask=np.uint8(mask>121)*255
        spec=p.get('impact216')
        mat=cv.getRotationMatrix2D(tuple(centre),0,impact216.scale(spec,i,a,peak,b,strength))
        mask=cv.warpAffine(mask,mat,(w,h))
        plate[:,:,:3]=cv.warpAffine(src,mat,(w,h),borderMode=cv.BORDER_REPLICATE)
        alpha=cv.GaussianBlur(mask,(7,7),1.15)
        edge=cv.subtract(cv.dilate(alpha,cv.getStructuringElement(cv.MORPH_ELLIPSE,(13,13))),alpha)
        if p.get('partial'):
            if x==0:edge[:,:20]=0
            if x+w>=1080:edge[:,-20:]=0
            if y+h>=1920:edge[-20:]=0
        if spec:
            impact216.paint(plate,alpha,edge,color,spec,phase,strength)
            if p.get('interaction22',{}).get('weight',1)>1:
                thick=cv.subtract(cv.dilate(alpha,cv.getStructuringElement(cv.MORPH_ELLIPSE,(21,21))),alpha)
                band=(thick>56)&(edge<=56)
                plate[band,:3]=color
                plate[band,3]=round(224*strength)
        else:
            plate[edge>56,:3]=color
            plate[:,:,3]=np.uint8(np.maximum(alpha,edge)*strength)
        rim=edge>56
        if alpha.any():mark('subject_lift')
        if rim.any():mark('ink_edge')
    else:
        # The drawing deliberately leaves the finger or implement tip unobstructed.
        def locate(t):
            pts=np.array([xy for _,xy,_ in path])
            fs=[q[0] for q in path]
            return local([np.interp(t,fs,pts[:,c]) for c in (0,1)])
        side=1 if np.mean([pos[0] for _,pos,_ in path])<135 else -1
        def centre(t):
            return np.int32((locate(t-1)+2*locate(t)+locate(t+1))/4+[side*(35+(14*(1-_smooth((t-a)/6)) if p.get('carry') else 0)),-13])
        if p.get('entry_side') and all(25<pos[0]<245 for _,pos,_ in path):side=p['entry_side']
        line=np.zeros((h,w),np.uint8)
        impact216.relay(line,p,locate,i)
        pos=centre(i)
        for j in range(max(a+1,i-8),i+1):
            cv.line(line,centre(j-1),centre(j),255-(i-j)*24,4,cv.LINE_AA)
        boost=p.get('interaction22',{}).get('weight',1)
        interaction22.draw_contact(line,pos,side,phase,boost)
        if boost>1:line=cv.dilate(line,np.ones((4,4),np.uint8))
        border=cv.GaussianBlur(cv.dilate(line,np.ones((5,5),np.uint8)),(7,7),1.6)
        plate[:,:,:3]=np.where((line>34)[:,:,None],np.uint8(color),np.uint8([28,22,19]))
        plate[:,:,3]=np.uint8(np.maximum(line,border*(.78 if boost>1 else .55))*strength)
        if line.any():mark('gesture_ink')
    if p.get('protect_text22'):
        text=p['protect_text22']
        clearance=np.abs(np.arange(h)+y-text['y'])-text['h']/2
        plate[:,:,3]=np.uint8(plate[:,:,3]*np.clip((clearance[:,None]-3)/16,0,1))
    if sink:
        sink(im,None)
        e['_accent212']=plate
    out=im.copy()
    out[y:y+h,x:x+w]=_over(src,plate)
    return out

