"""One attention plan for the physical camera, evidence plane, subject and caption.

All spans are [in, out) on the *edited* shot, in frames at 30 fps. Source frames
stay bound to their original event. Nothing in this module synthesizes audio.
"""
from __future__ import annotations

import json
import math
import re
from statistics import median
from pathlib import Path

import screen212

RATE=30


def layer(role,op,start,end,**attrs):
    return dict(role=role,op=op,start=int(start),end=int(end),**attrs)


def overlap(a,b):
    return a['start']<b['end'] and b['start']<a['end']


def rects(a,b,pad=0):
    x,y,w,h=a
    r,t,s,q=b
    return x<r+s+pad and r<x+w+pad and y<t+q+pad and t<y+h+pad


def _voice(e,verb,line):
    phrase=e.get('_phrase',[])
    text=''.join(ch[0] for ch in phrase)
    parts=e['captions']
    import pulse18
    offsets=[len(pulse18.norm(c)) for c in parts]
    pos=line-e['first']
    if not 0<=pos<len(parts):return
    lo=sum(offsets[:pos])
    window=text[lo:lo+offsets[pos]]
    if window.count(verb)!=1:return
    tokens=phrase[lo+window.index(verb):][:len(verb)]
    if not tokens or not all(row[2] for row in tokens):return
    return round(tokens[0][1]*RATE)-e['start']


def _check(e,link,index,cfg):
    key=link['source']
    item=index.get('screens212',{}).get(key)
    record=screen212._witness(index.get('screens212',{}),key,link['id'])
    if not record or record.get('verified_frames')!=record['sample'][1]-record['sample'][0] or not item or not cfg['files'].get(key) or item['chain']!=cfg['chains'].get(key):
        raise ValueError('录屏证据缺失或解码参数已变化')
    line=link['line']
    if not e['first']<=line<=e['last']:raise ValueError('录屏已脱离原句')
    raw=index['takes'][e['take']]['lines'][line][2]
    for text in (raw,e['captions'][line-e['first']]):
        if link.get('prior'):
            got=screen212._prompt_ref(text,index['screens212'],dict(kind='mode',id=link['prior'],source=key))
            if not got or got['following']!=link.get('following'):
                raise ValueError('缺少指代内容的连续状态')
        else:got=screen212._candidate(text,record)
        if not got or any(got[k]!=link[k] for k in ('box','id','kind','verb','onset')):
            raise ValueError('录屏与当前原声或字幕不一致')
    return item,record


def sync_window(n,anchor,lo,peak,hi):
    """Align the measured change. Trim only surplus lead or stable tail.
    No repeated frames, time stretch, or shifts into the next spoken shot."""
    if not 0<=anchor<n or not 0<=lo<peak<hi or hi-lo>180:return
    before,after=peak-lo,hi-peak
    if before<6 or after<12 or n<29:return
    # First try exact alignment. Keep the initial and settled states long
    # enough to read and retain at least half of each measured context.
    options=[]
    for i in range(max(0,anchor-6),min(n,anchor+7)):
        head,tail=min(i,before),min(n-i,after)
        start,stop=i-head,i+tail
        if head<max(6,min(12,before),before*.5) or tail<max(12,min(16,after),after*.5) or stop-start<29:continue
        # No one- or two-frame flashes of the initial composition.
        if 0<start<6 or 0<n-stop<6:continue
        options.append((abs(i-anchor),-(stop-start),i,start,stop,peak-head,peak+tail))
    if options:return min(options)[2:]


def _screen(e,index,cfg,prior=None):
    link=e['screen212']
    item,rec=_check(e,link,index,cfg)
    anchor=_voice(e,link['verb'],link['line'])
    if anchor is None:return None,'unaligned_words'
    n=e['end']-e['start']
    lo,hi=rec['sample']
    peak=link['onset']
    if not link.get('prior'):lo=rec.get('default_in',lo)
    win=sync_window(n,anchor,lo,peak,hi)
    if not win:return None,'sync'
    cue,start,stop,lo,hi=win
    screen_w=item['w']
    screen_h=item['h']
    # Only decode the visible ROI. Round inwards for 4:2:0 so even the editable
    # layer cannot reveal a peripheral warning or excluded conversation.
    x,y,w,h=rec['region']
    l,t=2*math.ceil(x*screen_w/2),2*math.ceil(y*screen_h/2)
    r,b=2*math.floor((x+w)*screen_w/2),2*math.floor((y+h)*screen_h/2)
    rw,rh=r-l,b-t
    if min(rw,rh)<120:return None,'resolution'
    target=link['box']
    tx,ty,tw,th=target
    target=[(tx*screen_w-l)/rw,(ty*screen_h-t)/rh,tw*screen_w/rw,th*screen_h/rh]
    if min(target)<0 or sum(target[::2])>1 or sum(target[1::2])>1:return None,'outside_evidence'
    height=2*round(min(824,max(568,1080*rh/rw))/2)
    # A single, locked subject transform for the whole spoken phrase.
    rows=[row for row in e.get('_tracking_rows',[]) if start<=round(row['t']*RATE)<stop]
    faces=[r['face']['box'] for r in rows if (r.get('face') or {}).get('box')]
    if len(faces)<max(5,len(rows)*.68):return None,'subject_lost'
    if any(f[2]<=0 or f[3]<=0 for f in faces):return None,'invalid_face'
    bottom=max(f[1]+f[3] for f in faces)
    center=median(f[0]+f[2]/2 for f in faces)
    if max(abs(f[0]+f[2]/2-center) for f in faces)>.16:return None,'unstable_subject'
    # Protect both the screen endpoint and the mouth. The subject's shoulders
    # can extend into the blurred camera matte, never into the evidence plane.
    top=height+10
    scale=min(.86,(1358-top)/max(1,1920*bottom))
    if scale<.32:return None,'no_space'
    subject_w=2*round(540*scale)
    subject_h=2*round(960*scale)
    sx=min(1080-subject_w,max(0,round(540-center*subject_w)))
    subject=[sx,top,subject_w,subject_h]
    screen=[0,0,1080,height]
    # Account for pillarboxing. Resolve the crop against real decoded pixels,
    # rather than the outside dimensions of the frame.
    fit=min(1080/rw,height/rh)
    native=min(1.,2160/rw,1920/rh)/fit
    focus=max(1.,min(1.88,.77*1080/max(1,tw*screen_w*fit),.78*height/max(1,th*screen_h*fit),native))
    # Carry the same view across consecutive states of this one verified panel.
    carry=bool(prior and start==0 and cue>=22 and prior['source']==link['source']
               and prior['source_crop']==[l,t,rw,rh] and prior['screen']==screen)
    if carry:
        settle=max(2,cue-26)
        land=cue-4
    else:
        settle=cue+max(2,min(6,(stop-cue)//5))
        land=min(stop-9,settle+14)
    if land-settle<9 or focus<=1.04:focus=1.
    guide=max(cue+3,land+1)
    if focus==1. and not carry:guide=cue+4
    layers=[layer('evidence','recording',start,stop,box=screen),
            layer('subject','subject_matte',start,stop,box=subject),
            layer('environment','source_blur',start,stop)]
    animate=focus>1.04 or (carry and prior.get('zoom',1)>1.04)
    if animate:layers.append(layer('camera','panel_camera',settle+1,land+1))
    if min(target[2:])>=.011 and stop-guide>=6:
        layers.append(layer('guide','label_line',guide,stop))
    result=dict(mode='mixed',id=link['id'],source=link['source'],kind=link['kind'],
                start=start,end=stop,anchor=anchor,cue=cue,source_in=lo,source_out=hi,source_peak=peak,
                target=target,source_crop=[l,t,rw,rh],subject=subject,screen=screen,zoom=round(focus,4),
                settle=settle,land=land,layers=layers,declined=[],checked=link.get('checked',False),
                review=sorted({start,start+max(0,peak-lo-6),cue,settle,(settle+land)//2,land,stop-3,stop-1}))
    if carry:result['entry']=dict(target=prior['target'],zoom=prior['zoom'])
    return result,None


def _caption(e,core,focus,limit=68):
    """Only emphasize words already present on a single page, never add text."""
    import layout19
    pages=e['layout19']['captions']
    for (a,b,_),cap in zip(e['lines'],pages):
        i=max(0,round(a*RATE)-e['start'])
        j=min(e['end']-e['start'],round(b*RATE)-e['start'])
        if not i<=focus<j or j-i<16 or cap['text'].count(core)!=1 or cap.get('headline_only') or cap.get('embedded22'):continue
        left,right=cap['text'].split(core)
        base=cap['size']
        for sz in range(limit,base-1,-2):
            runs=[(s,z,q) for s,z,q in ((left,base,620),(core,sz,795),(right,base,620)) if s]
            width=sum(round(layout19.face(z,q).getlength(s)) for s,z,q in runs)+10*(len(runs)-1)
            box=[cap['cx']-width//2,cap['cy']-sz//2,width,sz]
            if width<=924 and _clear(e,box,i,j):break
        else:continue
        cap.update(runs207=runs,emphasis207=core,accent207=e.get('_tint207','#FFE5A9'),
                   smoke11=False,weight=795,size=sz,box=box,color=layout19.WHITE)
        return layer('text','spoken_accent',i,j,box=box)


def _clear(e,box,i,j):
    stack=e.get('stack212',{})
    if not (48<=box[0] and box[0]+box[2]<=1032 and 120<=box[1] and box[1]+box[3]<=1550):return False
    for row in e.get('_tracking_rows',[]):
        f=round(row['t']*RATE)
        if not i<=f<j:continue
        shift=stack.get('mode')=='mixed' and stack['start']<=f<stack['end']
        px,py,w,h=stack['subject'] if shift else [0,0,1080,1920]
        face=row.get('face') or {}
        if face.get('box'):
            x,y,a,b=face['box']
            if rects(box,[px+w*x,py+h*y,w*a,h*b],17):return False
        for hand in row.get('hands') or []:
            if hand.get('index'):
                hx,hy=hand['index'][:2]
                if rects(box,[px+w*hx-20,py+h*hy-20,40,40],8):return False
    return True


def _mixed_caps(e,prior=None):
    import layout19
    caps=e['layout19']['captions']
    # Refit all pages so the baseline cannot jump when entering a demonstration.
    for c in caps:
        size,weight,w,h=layout19.measure(c['text'],'caption',922)
        for key in ('headline_only','runs207','emphasis207','accent207','serif11'):c.pop(key,None)
        c.update(size=size,weight=665,cx=540,cy=1424,box=[540-w//2,1424-h//2,w,h],
                 color=layout19.WHITE,smoke11=False)
    # Search stable whole-shot placements. Moving the real subject by a few
    # pixels is preferable to a wandering caption or a crushed face.
    stack=e['stack212']
    sx,sy,w,h=stack['subject']
    # A side portrait leaves the opposite side for speech in tight closeups.
    # Try the larger, bottom-anchored placement when the centre is occupied.
    from itertools import product
    opts=product((1424,1456,1480,1488,1504,1518,1392,1376),range(-300,301,12),(0,1,-1))
    sh=1920-sy
    sw=2*round(sh*9/32)
    def rank(opt):
        y,dx,side=opt
        # A consecutive action in the same window keeps its camera side.
        if prior and prior['subject'][0] in (0,1080-prior['subject'][2]):
            direction=-1 if prior['subject'][0]==0 else 1
            preference=600 if side!=direction else 0
            previous=prior.get('caption_anchor',[540,1424])
            return preference+abs(y-previous[1])*1.8+abs(540+dx-previous[0])
        return abs(y-1424)+abs(dx)*.65+abs(side)*72
    for y,dx,side in sorted(opts,key=rank):
        x=max(0,min(1080-sw,sx-round((sh-h)*9/32))) if not side else 1080-sw if side>0 else 0
        stack['subject']=[x,sy,sw,sh]
        if stack['subject'][0]<0 or sum(stack['subject'][::2])>1080:continue
        if all(_clear(e,[c['box'][0]+dx,y-c['box'][3]//2,*c['box'][2:]],
                     round(a*RATE)-e['start'],round(b*RATE)-e['start'])
               for c,(a,b,_) in zip(caps,e['lines'])):
            for c in caps:
                c['cy']=y;c['box'][1]=y-c['box'][3]//2
                c['cx']+=dx;c['box'][0]+=dx
            stack['caption_anchor']=[540+dx,y]
            next(q for q in stack['layers'] if q['op']=='subject_matte')['box']=stack['subject']
            return True
    return False


def _mixed(e,index,cfg,prior=None):
    import copy
    stack,reason=_screen(e,index,cfg,prior)
    if reason:return reason
    meta=e['layout19']
    old=copy.deepcopy(meta['captions'])
    e['stack212']=stack
    if not _mixed_caps(e,prior):
        meta['captions']=old
        e.pop('stack212')
        return 'caption_collision'
    txt=_caption(e,e['screen212']['verb'],stack['anchor'],62)
    if txt:stack['layers'].append(txt)
    for key in ('direction207','interaction208','acting209','rise208','presenter11'):
        if meta.pop(key,None):stack['declined'].append(key)
    meta['notes']=[s for s in meta['notes'] if s!='字幕候选位置均有遮挡风险，请人工复核']
    e.setdefault('pulse',{})['design']='mixed212'
    return None


def _gated(e):
    d=e.get('_narrative20') or {}
    if e.get('presentation')=='classic' or e.get('auto_direct') is False:return 'manual_presentation'
    if any(l.get('op')=='privacy' for l in e.get('layers',[])) or e.get('document_context'):return 'privacy'
    if d.get('hold') or e.get('intent') in ('reaction','pause','hold') or e.get('declined20'):return 'hold'
    if e.get('visual_span'):return 'silent_visual'
    if e.get('picture_take') or e.get('proof19') or e.get('motion20') or e.get('space20'):return 'prior_evidence'
    if e.get('_manual19'):return 'explicit'
    return None


def _base_layers(e):
    n=e['end']-e['start']
    meta=e['layout19']
    active=[]
    for native in e.get('layers',[]):
        op=native['op']
        role=dict(depth='subject',focus='camera',type='text',crop='evidence',privacy='protection').get(op,'effect')
        a=max(0,round(native['a']*RATE))
        b=min(n,round(native['b']*RATE))
        if a<b:active.append(layer(role,op,a,b))
    g=meta.get('acting209',{})
    f=meta.get('interaction208',{})
    cam=meta.get('direction207',{}).get('camera')
    if cam:active.append(layer('camera','camera207',max(0,cam['start']),min(n,cam['end']+1)))
    if f.get('track'):active.append(layer('gesture','hand_trace',max(0,f['start']),min(n,f['end']+1)))
    if f.get('spot'):active.append(layer('detail','hand_detail',max(0,f['start']),min(n,f['end']+1)))
    if g.get('mode') in ('detail','pair','aside'):
        active.append(layer('detail','acting_'+g['mode'],max(0,g['start']),min(n,g['end']+1)))
    for c,(a,b,_) in zip(meta.get('captions',[]),e['lines']):
        if c.get('runs207'):
            lo=max(0,round(a*RATE)-e['start'])
            hi=min(n,round(b*RATE)-e['start'])
            if lo<hi:active.append(layer('text','spoken_accent',lo,hi,box=c['box']))
    return active


def _goal(e,index):
    """Require actual speech, dense visual tracking and an unoccupied composition."""
    m=e['layout19']
    if (e.get('layers') or e.get('actions') or m.get('rise208') or m.get('manual')
        or m.get('direction207',{}).get('camera') or not e.get('_phrase')
        or m.get('presenter11',{}).get('kind','speaker')!='speaker'
        or m.get('acting209',{}).get('mode') in ('aside','contain','pair','detail')
        or e['end']-e['start']<32 or any(c.get('headline_only') for c in m.get('captions',[]))):
        return
    take=index['takes'][e['take']]
    rows=e.get('_tracking_rows',[])
    if not rows or len(rows)<(e['end']-e['start'])*.35:return
    moments=[v for v in take.get('creative_moments',[]) if e['first']<=v['sentence_index']<=e['last']]
    if not moments:return
    return take,rows,moments


def _detail(e,rows,moments):
    """A moving lens over one uniquely witnessed object, using live pixels only."""
    import relations18
    from actions18 import verified_targets212
    n=e['end']-e['start']
    eligible={}
    for m in moments:
        if not m.get('has_verified_object'):continue
        if not re.search(r'这[个件款支瓶双只盒把一]|看[一这下]|细节|材质|质地|设计|包装|手感|颜色|展示|纹理|做工|接口|拿起|打开|对准|标[签志]',m.get('text','')):continue
        for o in verified_targets212(m):
            pos=round(RATE*o['showcase_t'])-e['start']
            if 0<=pos<n:eligible[o['track_id']]=o
    if len(eligible)!=1:return
    source=next(iter(eligible.values()))
    candidates=[]
    for obj in e.get('_shot_objects',[]):
        if obj.get('confidence',0)<.6 or obj.get('category')!=source.get('category'):continue
        if obj.get('ocr_labels') or not obj.get('hand_owner') or len(obj.get('measured20',[]))<6:continue
        peak=source['showcase_t']
        trajectory=obj.get('trajectory',[])
        if not trajectory:continue
        q=min(trajectory,key=lambda a:abs(a[0]-peak))
        if abs(q[0]-peak)>.135 or relations18._iou([q[1]-q[3]/2,q[2]-q[4]/2,q[3],q[4]],source['box'])<.48:continue
        # Dense tracks have their own ID namespace. Only use verified times
        # adjacent to the actual reveal. Never interpolate over a hand-off.
        frames=sorted(set(round(t*RATE)-e['start'] for t in obj['measured20']))
        pivot=round(peak*RATE)-e['start']
        frames=[i for i in frames if 0<=i<n and abs(i-pivot)<=26]
        if len(frames)<6 or min(abs(i-pivot) for i in frames)>3:continue
        if any(j-i>5 for i,j in zip(frames,frames[1:])):continue
        lo,hi=frames[0],frames[-1]+1
        if hi-lo<24 or not lo+4<=pivot<hi-4:continue
        if any(a<(e['start']+hi)/RATE and b>(e['start']+lo)/RATE for a,b in obj.get('occlusion_gaps',[])):continue
        path=[]
        for i in frames:
            t,x,y,w,h=min(trajectory,key=lambda a:abs((a[0]*RATE-e['start'])-i))
            if (abs(t*RATE-e['start']-i)>2 or min(w,h)<.013 or
                not (w/2<=x<=1-w/2 and h/2<=y<=1-h/2)):break
            if path and math.hypot(x*1080-path[-1][1],y*1920-path[-1][2])>100:break
            path.append([i,round(x*1080),round(y*1920),round(max(w*1080,h*1920))])
        if len(path)!=len(frames) or max(p[3] for p in path)>230:continue
        candidates.append((lo,hi,pivot,path))
    if len(candidates)!=1:return
    lo,hi,pivot,path=candidates[0]
    window=[r for r in rows if lo<=round(30*r['t'])<hi]
    if sum(bool(r.get('hands')) for r in window)<.65*max(1,len(window)):return
    size=max(112,round(max(p[3] for p in path)*1.28))
    placements=[]
    import design25
    if any(min(x,1080-x,y,1920-y)<size*.5+1 for _,x,y,_ in path):return
    # Use genuine vacant space. The smallest useful lens must still magnify.
    for side in (362,326,286):
        if side<size*1.23:break
        left,right=60,1020-side
        for x in ([right,left] if median(p[1] for p in path)<540 else [left,right]):
            for y in (320,540,760,930,170):
                box=[x,y,side,side]
                if not _clear(e,box,lo,hi):continue
                if any(rects(box,c['box'],22) for c in e['layout19']['captions']):continue
                if any(rects(box,[u-w/2,v-w/2,w,w],34) for _,u,v,w in path):continue
                if any(rects(box,[hx*1080-12,hy*1920-12,24,24],10)
                        for r in window for hand in r.get('hands',[]) for hx,hy,*_ in hand.get('landmarks',[])):continue
                metrics=e.get('_field25')
                noise=design25.quiet_corner(metrics,box) if metrics is not None else 0
                placements.append((noise+.35*(1-side/362),box))
    if not placements:return
    cost,box=min(placements,key=lambda pair:pair[0])
    # Retain one measured same-size alternate for a failed proof, not a guessed mirror.
    alternate=min(((value,b) for value,b in placements if b[2]==box[2]
                   and not rects(box,b,12)),key=lambda pair:pair[0],default=None)
    return dict(mode='object',start=lo,end=hi,anchor=pivot,box=box,diameter=size,path=path,
                object_id=source['track_id'],declined=[],review=[lo,lo+5,pivot,hi-6,hi-1],
                placement_cost=round(cost,3),
                alternate253=dict(box=alternate[1],cost=round(alternate[0],3)) if alternate else None,
                layers=_base_layers(e)+[layer('detail','live_detail',lo,hi,box=box)])


def _contact(e,take,rows,moments):
    """Follow the speaker's gesture. Face pixels never move with the backdrop."""
    m=e['layout19']
    fx=m.get('interaction208') or {}
    if not fx.get('track') or fx.get('spot') or len(fx['track'])<8:return
    if not any(q.get('has_hand_motion') for q in moments):return
    if not .14<=take.get('scene_summary',{}).get('matte_coverage',0)<=.86:return
    first,last=fx['start'],fx['end']
    n=e['end']-e['start']
    cue=fx.get('voice_frame')
    if not isinstance(cue,int) or not 0<=first<=cue<=last<n or last-first<20:return
    if any(q[0]-p[0]>5 or math.hypot(p[1]-q[1],p[2]-q[2])>105 for p,q in zip(fx['track'],fx['track'][1:])):return
    if not any(ok and abs(round(t*RATE)-e['start']-cue)<=4 for _,t,ok in e['_phrase']):return
    if e.get('intent') not in ('demonstrate','product','detail','explain') and not (m.get('acting209') or {}).get('mode')=='contact':return
    observed=[r for r in rows if first<=round(r['t']*30)<=last]
    boxes=[r['face']['box'] for r in observed if (r.get('face') or {}).get('box')]
    if len(boxes)<max(6,len(observed)*.75):return
    center=median(x+w/2 for x,y,w,h in boxes)
    if any(abs(x+w/2-center)>.105 for x,y,w,h in boxes):return
    start=max(0,first-7)
    stop=min(n,last+10)
    s=1 if median(q[1] for q in fx['track'])>center*1080 else -1
    # Emphasize a verifiable phrase already present on this subtitle page.
    if not any(c.get('runs207') for c in m['captions']):
        text=''.join(q[0] for q in e['_phrase'])
        keys=[v for v in (e.get('keyword'),(e.get('intent209') or {}).get('keyword')) if v and 2<=len(v)<=5]
        keys.extend(re.findall(r'颜色|深浅|质地|手感|厚度|纹理|细节|位置|形状|边缘|光泽|比例|开关|接口|按钮|差别|区别|效果',text))
        for key in dict.fromkeys(keys):
            if text.count(key)!=1:continue
            a=text.index(key)
            if not all(q[2] for q in e['_phrase'][a:a+len(key)]):continue
            frame=round(e['_phrase'][a][1]*RATE)-e['start']
            if first-8<=frame<=last+9 and _caption(e,key,frame,66):break
    active=_base_layers(e)+[layer('subject','separation',start,stop),
                            layer('camera','background_drift',start,stop)]
    return dict(mode='contact',start=start,end=stop,anchor=cue,sign=s,layers=active,
                review=sorted({start,first+3,cue,(first+last)//2,last-4,stop-1}),declined=[])


def kinetic(e,index):
    result=_goal(e,index)
    if not result:return
    take,rows,moments=result
    fx=e['layout19'].get('interaction208') or {}
    if not fx.get('track'):
        return _detail(e,rows,moments)
    return _contact(e,take,rows,moments)



def plan(cfg,index,events):
    import creative213,choice25
    documents=creative213.author(index,events,cfg)
    if any(e.get('performance215') for e in events):
        import stage215,interaction22
        for e,band in zip(events,interaction22.text_bands(events,index)):
            interaction22.bake(e,band)
        stage215.compose_plan(events,index)
    recent=-1000
    for pos,e in enumerate(events):
        if e.get('stack212',{}).get('mode')=='performance':
            recent=e['at']+e['stack212']['end']
            continue
        if pos in documents:
            creative213.apply(e,documents[pos])
            recent=e['at']+e['stack212']['end']
            continue
        if e.get('focus')!='compose' or not e.get('layout19'):continue
        if e['layout19'].get('source_text22'):continue
        gate=_gated(e)
        if e.get('screen212'):
            prior=e['screen212'].get('prior')
            if prior:
                prev=events[pos-1] if pos else {}
                saved=prev.get('stack212',{})
                if not (saved.get('mode')=='mixed' and saved['id']==prior and prev['take']==e['take']
                        and prev['last']+1==e['first']):
                    gate='lost_antecedent'
            carry=prior and not gate and saved['end']==prev['end']-prev['start'] and prev['at']+saved['end']==e['at']
            reason=gate or ('native_layers' if e.get('layers') else _mixed(e,index,cfg,saved if carry else None))
            if not reason:
                recent=e['at']+e['stack212']['end']
                continue
            if e['screen212'].get('checked'):
                raise ValueError('已确认的录屏无法安全合成，请重新预审。'+reason)
            e['stack212']=dict(mode='declined',declined=[reason],layers=_base_layers(e),review=[])
            continue
        if gate not in (None,'explicit'):continue
        if not gate and (e['at']-recent>=36 or e['layout19'].get('presentation')=='auto'):
            extra=choice25.competing_detail(e,index) or kinetic(e,index)
            if extra:
                if extra['mode']=='object':
                    import cutout213
                    cutout213.consider(e,extra,cfg,index)
                e['stack212']=extra
                recent=e['at']+extra['end']
                continue
            proof=choice25.discover_shape(e,index)
            if proof:
                import copy,stage215
                # Trial composition must not destroy the existing visual plan on rejection.
                trial=dict(e,performance215=proof,layout19=copy.deepcopy(e['layout19']),
                           pulse=copy.deepcopy(e.get('pulse') or {}))
                stage215.compose_plan([trial],index,observed=proof['source25'])
                if trial.get('stack212') and not validate(trial):
                    e.update(trial)
                    e['choice25']=dict(candidates=['shape','hold'],reason='原声与同一手持物的轮廓、位置和动作相符')
                    recent=e['at']+e['stack212']['end']
                    continue
        native=_base_layers(e)
        if native:
            e['stack212']=dict(mode='native',layers=native,declined=[],review=[])


def finish(e,d):
    import choice25
    d['choice25']=choice25.record(e)
    if e.get('rhythm217'):
        d['rhythm217']=e['rhythm217']
        if e['rhythm217']['choice']=='rest':
            d.update(chosen='留白',benefit=e['rhythm217']['reason'])
    turn=e.get('performance215',{}).get('reveal216')
    if turn and 'display_frame' in turn:d['reveal216']=dict(turn)
    stack=e.get('stack212')
    if not stack:return
    d['composition212']=dict(mode=stack['mode'],layers=[l['op'] for l in stack['layers']],
                            declined=list(stack['declined']))
    if stack['mode']=='mixed':
        d.update(chosen='实录与真人同屏',benefit='原声动词对齐可见状态变化，录屏运动停稳后再引导视线。')
        d['composition212'].update(event=stack['id'],verb_frame=stack['anchor'],change_frame=stack['cue'])
        d['risks']=[r for r in d['risks'] if r!='只有方法口述，无实操依据']
        d['risks'].append('核对录屏前后状态与隐私，变化本身不证明操作成功')
    elif stack['mode']=='document':
        d.update(chosen='分行阅读引导' if stack['kind']=='cluster' else '双页空间展开',
                 benefit='口播谈到文档与格式，实拍双页有可分辨的独立文字行。')
        d['risks'].append('指针和纸页运动为视觉引导，未证明自动编辑或处理耗时')
    elif stack['mode']=='performance':
        d.update(chosen='局部可见轮廓跟随' if stack.get('partial') else '实拍主体动态提取' if stack['kind']=='shape' else '跟随动作落点',
                 benefit='依据原声、连续实测位置与动作峰值安排动效，保留人物原景。')
        d['composition212'].update(peak=stack['anchor'],spoken=stack['word_frame'],carry=stack['carry'])
        if stack.get('impact216'):d['composition212']['impact']=stack['impact216']
        if stack.get('relay216'):d['composition212']['relay']=stack['relay216']
    elif stack['mode']=='contact':
        d.update(chosen='手势带动景深',benefit='人物与指尖保持原轨迹，原景在动作前后轻微分离并复位。')
    elif stack['mode']=='extracted':
        d.update(chosen='独立实物展示',benefit='外形展示取已验证的清晰实拍帧，轮廓独立提取。')
    elif stack['mode']=='object':
        d.update(chosen='同帧实物细节',benefit='以同一个手持物的连续观测为依据，在空位放大真实细节。')
    elif stack['mode']=='declined':d['risks'].append('录屏不能安全同屏，保留原构图')
    d['review_frames']=sorted(set(d['review_frames']+stack['review']))


def validate(e):
    stack=e.get('stack212')
    if not stack:return []
    n=e['end']-e['start']
    reasons=[]
    for entry in stack['layers']:
        if not 0<=entry['start']<entry['end']<=n:reasons.append('图层超出当前镜头')
    if stack['mode']=='performance':
        import stage215
        reasons.extend(stage215.validate(e))
    if stack['mode'] in ('contact','object','extracted'):
        a,b=stack['start'],stack['end']
        if _gated(e) or e.get('layers') or not 0<=a<=stack['anchor']<b<=n:
            reasons.append('动作区间、隐私或手工图层与自动分层冲突')
        if stack['mode'] in ('object','extracted') and (not _clear(e,stack['box'],a,b) or any(
            rects(stack['box'],c['box'],16) for c in e['layout19']['captions'])):
            reasons.append('实物细节遮挡人物或字幕')
    if stack['mode']=='document':
        a,b=stack['start'],stack['end']
        if (_gated(e) or not 0<=a<=stack['anchor']<b<=n or b-a!=stack['source_out']-stack['source_in']
                or stack['observations'][0]!=stack['source_in'] or stack['observations'][-1]<stack['source_out']
                or any(y-x>16 for x,y in zip(stack['observations'],stack['observations'][1:]))):
            reasons.append('纸页来源、口播或连续可见范围失效')
    if stack['mode']!='mixed':return reasons
    if _gated(e) or e['layers']:reasons.append('录屏与留白、独立编排或隐私保护相冲突')
    start,end,at=stack['start'],stack['end'],stack['cue']
    if (end-start!=stack['source_out']-stack['source_in'] or at-start!=stack['source_peak']-stack['source_in']
        or not (0<=start<=at-6 and at+12<=end<=n) or abs(at-stack['anchor'])>6):
        reasons.append('语音与录屏变化不匹配或缺少完整前后状态')
    if rects(stack['screen'],stack['subject']):reasons.append('录屏遮挡人物')
    for c,(a,b,t) in zip(e['layout19']['captions'],e['lines']):
        if not _clear(e,c['box'],round(a*RATE)-e['start'],round(b*RATE)-e['start']):
            reasons.append('字幕与人物或操作区域冲突')
    return reasons


# Keep render telemetry outside the approval hash. Counting a planned layer is
# insufficient: each recorded sample below was submitted to a real draw path.
def note(e,i,ops):
    if not e.get('stack212'):return
    own=e.setdefault('_draw212',{})
    # Native markers may run their pass-through function outside the active span.
    active={x['op'] for x in e['stack212']['layers'] if x['start']<=i<x['end']}
    keys=set()
    for name in ops:
        if name in ('frames','presenter11'):continue
        if name=='interaction208':
            fx=e.get('layout19',{}).get('interaction208') or {}
            if 'hand_trace' in active and fx.get('track') and fx['start']<i<fx['end']:
                keys.add('hand_trace')
                if 'hand_detail' in active:keys.add('hand_detail')
        elif name=='acting209':
            mode=e.get('layout19',{}).get('acting209',{}).get('mode')
            if 'acting_'+str(mode) in active:keys.add('acting_'+mode)
        else:
            key=name[:-3] if name.endswith('212') else name
            if key in active:keys.add(key)
    own.setdefault(i,set()).update(keys)


def caption_drawn(e,i,style):
    if not style.get('runs207'):return
    use=e.setdefault('_used21',{})
    use['spoken_accent']=use.get('spoken_accent',0)+1
    note(e,i,('spoken_accent',))


def coverage(e):
    steps=e.get('_draw212',{})
    if not e.get('stack212'):return None
    counts={}
    for active in steps.values():
        for key in sorted(active):counts[key]=counts.get(key,0)+1
    stack=e['stack212']
    peak=max(steps,key=lambda i:(len(steps[i]),-i)) if steps else None
    return dict(mode=stack['mode'],samples=len(steps),drawn=counts,
                concurrent=max(map(len,steps.values()),default=0),peak_frame=peak,
                together=sorted(steps.get(peak,())),
                unobserved=sorted({l['op'] for l in stack['layers']}-set(counts)))


def verify_draw(e,full=False):
    """A report may not claim a recording or cutout that never reached the renderer."""
    stack=e.get('stack212') or {}
    mode=stack.get('mode')
    required={'extracted':{'isolated_subject'},'document':{'document_live'},'mixed':{'recording','source_blur','subject_matte'},
              'contact':{'separation','background_drift'},'object':{'live_detail'}}
    if mode=='performance':required[mode]={'subject_lift','ink_edge'} if stack['kind']=='shape' else {'gesture_ink'}
    if mode not in required:return
    lo,hi=stack['start'],stack['end']
    checks=e.get('_draw212',{})
    necessary=set(range(lo,hi)) if full else set(stack['review'])
    if not necessary or not all(required[mode]<=checks.get(i,set()) for i in necessary):
        raise ValueError('缺少实际合成记录，无法通过图层核对')
    if any(ops & required[mode] and not lo<=i<hi for i,ops in checks.items()):
        raise ValueError('合成超出已核准的原声范围')
    if mode=='document':
        op='cursor_group' if stack['kind']=='cluster' else 'page_space'
        painted=sum(op in ops for ops in checks.values())
        if not painted or (full and painted<(hi-lo)*.35):
            raise ValueError('纸页或光标未得到充分绘制，请核对实际可见区域')
    if full and any(x in coverage(e)['unobserved'] for x in ('label_line','panel_camera','hand_trace','spoken_accent')):
        raise ValueError('关键辅助手法未绘制，需核对其覆盖范围')


def reconcile(rows,shots):
    """Report actual shot disposition; an observation alone is not a composition."""
    out=[]
    for raw in rows:
        item=dict(raw)
        if item['status']=='matched':
            shot=shots[item['shot']-1]
            stack=shot.get('stack212') or {}
            submitted=(shot.get('render212') or {}).get('drawn',{}).get('recording',0)
            if stack.get('mode')=='mixed' and stack['id']==item['event'] and submitted:
                item.update(status='composed',sample_count=submitted,
                            delta_frames=stack['cue']-stack['anchor'])
            else:item.update(status='declined',reasons=stack.get('declined') or ['not_drawn'])
        out.append(item)
    return out
