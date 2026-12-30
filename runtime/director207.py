"""Dialogue structure -> evidence-linked reference retrieval -> restrained visual performance.
Host planning stays stdlib-only. No filename, source IDs, frame numbers or fixed palette in planning.
"""
import re,statistics,difflib

def norm(t):return ''.join(c for c in t if c.isalnum())
def shared(a,b):
    stop={'一个','这个','那个','还有','他们','我们','然后','就是','真的','的话','可以','一下','已经','之前','其实','时候','自己','都有','这么','这样','你们','所以'}
    blocks=difflib.SequenceMatcher(None,a,b,autojunk=False).get_matching_blocks()
    return [a[i:i+n] for i,_,n in blocks if n>=2 and a[i:i+n] not in stop]

def classify(lines):
    out=[]
    for i,t in enumerate(lines):
        kind,anchor,link='observe','',None
        # Relate an explicit reversal to a preceding assertion before scoring affect.
        for j in range(i-1,max(-1,i-4),-1):
            # A conditional, instruction or question doesn't assert that its object exists.
            if out[j]['beat'] in ('method','question','reversal') or re.search(
                    r'如果|假如|假设|只要|可以先|就能|能否|是否|是不是|有无|有没有|要不要|怎么|要是|比如说|举例|想象一下',lines[j]):
                continue
            common=shared(lines[j],t)
            m=re.search('根本没|从来没|并没有|没有|没曾|并不|反而|却|不是|不再|没',t)
            if m and common and any(w in t[m.end():] and not re.search('没(?:有)?'+re.escape(w)+'|不'+re.escape(w),lines[j]) for w in common):
                kind,anchor,link='reversal',m[0],j
                break
        if not anchor:
            m=re.search(r'(?:只要|可以先|只需要|试着|只用|这时再|记得先)(.{2,7}?)(?:一下|之后|就|便|即可|然后|$)',t)
            if m:kind,anchor='method',m[1]
            elif re.search(r'为什么|怎么才能|能不能|到底|凭什么|怎么办',t):kind='question'
            elif re.search('竟然|没想到|想不到|万万|居然|结果却',t):kind='surprise'
            elif re.search('终于|原来是|这就是|所以说|才发现',t):kind='resolve'
            else:
                m=re.search(r'(?:真正的|传说中的|最值得.{0,3}的|终于等到的|这就是|这才是|超好用的|意想不到的)(.{2,8}?)(?:出现了|来了|来啦|上线了|到了|$)',t)
                if m and not re.search('没|不|别|假',t):kind,anchor='promise',m[1]
        out.append(dict(beat=kind,stress=anchor,link=link))
    for i,val in enumerate(out):
        j=val['link']
        if j is not None and out[j]['beat']=='observe':
            out[j].update(beat='setup',answered_by=i)
    return out

def reference(data,beat):
    # A teacher can explain *after* showing a demo. Search the surrounding transcript
    # but only bind to non-replayed demonstration frames, never a tutorial overlay.
    terms={'promise':r'注意力|开头|開頭|开场|钩子|鉤子|聚集',
        'reversal':r'情绪|情緒|反差|吐槽|独白|缩回|放大|喜剧',
        'surprise':r'放大|喜剧|情绪|惊',
        'method':r'手部|手不|手势|动作|動作|跟住|跟随|操作|跟到|位移',
        'resolve':r'缩回|放松|留白|稳定|收尾'}.get(beat)
    if not terms:return
    scores=[]
    for c in data.get('measured',[]):
        if c.get('pedagogical_only') or c.get('replay_of') is not None or c.get('confidence',0)<.65:continue
        if not 0<=c['id']<len(data['examples']):continue
        peak=c['peak']
        for k,(a,b,phrase) in enumerate(data['teacher']):
            if abs(a-peak)>10 or not re.search(terms,phrase) or re.search('音效|声音|音乐|扩音器',phrase):continue
            score=c['confidence']+len(set(re.findall(terms,phrase)))*.35-abs(a-peak)*.045
            if beat in ('surprise','reversal') and c.get('technique_slug')=='emotional_three_beat':score+=.6
            if beat=='method' and abs((c.get('bg_net_scale') or 1)-1)>.07:score+=.3
            scores.append((score,k,c['id'],c))
    if scores:
        _,k,i,c=max(scores,key=lambda x:x[0])
        return dict(demo=i,reason=k,seen=c['purpose'],reference_frames=c.get('duration_frames') or 30,
            lesson207=dict(frame_s=c['peak'],phrase=data['teacher'][k][2],change=c.get('bg_net_scale'),confidence=c['confidence']))

def arrange(data,shots):
    graph=classify([norm(''.join(s['captions'])) for s in shots])
    for i,(s,g) in enumerate(zip(shots,graph)):
        t=data['takes'][s['take']]
        if t.get('scene_summary',{}).get('shot_scale') not in ('CU','MCU','MS','ECU'):continue
        if s.get('document_context') or s.get('analysis206',{}).get('objects') or s['intent']=='demonstrate':continue
        if g['link'] is not None and shots[g['link']]['take']!=s['take']:continue
        s['direction207']=g
        beat=g['beat']
        if beat in ('observe','setup','question'):continue
        ref=reference(data,beat)
        if not ref:continue
        s.update(ref)
        if beat=='reversal':
            s.update(arc='answer',intent='contrast',why='与前句有共同内容和相反说法，保留转述的语境，核对否定词和表情。')
        elif beat=='promise':
            s.update(intent='introduce',why='从原声中提取承诺的主体，等说到它再强调。')
        elif beat=='method':
            s.update(intent='explain',why='方法承接问题，优先核实动作，没有操作证据时只保留讲述。')
        else:s.update(why='让实测反应决定节奏，收束时保留阅读时间。')
        if len(s['captions'])!=1:continue
        t=s['captions'][0].replace('|','')
        cut=None
        if beat=='reversal':
            m=re.search('(?:说|讲|问|表示|回答|回应|告诉我)(?=我|他|她|你|没有|根本|从来|这)',t)
            if m:cut=m.end()
        if beat=='method':
            m=re.search('就能|就会|即可|就可以|然后',t)
            if m and len(t)>14 and len(t)-m.start()<=15:cut=m.start()
            elif m:
                clause=re.search('(?:他|她|你|我|它)(?=在|是|会|用|把)',t[m.end():])
                if clause:cut=m.end()+clause.start()
        if cut and 3<=cut<=15 and 3<=len(t)-cut<=15:
            s['captions']=[t[:cut]+'|'+t[cut:]]
            if beat=='reversal':g['reported']=True

def fit(events):
    import brief11,layout19
    last=-999
    for e in events:
        g=e.get('direction207',{})
        meta=e.get('layout19',{})
        if not (g and e.get('lesson207') and brief11.enabled(e) and meta and not e.get('declined20')):continue
        if (e.get('proof19') or e.get('picture_take') or e.get('layers') or e.get('document_context')
                or e.get('motion20') or meta.get('presenter11',{}).get('title') or e['_narrative20']['hold']):continue
        rows=e.get('_tracking_rows',[])
        faces=[r['face']['box'] for r in rows if r.get('face',{} ) and r['face'].get('box')]
        if len(faces)<max(5,.78*len(rows)):continue
        x,y,w,h=[statistics.median(a) for a in zip(*faces)]
        if h<.15 or max(f[0]+f[2]/2 for f in faces)-min(f[0]+f[2]/2 for f in faces)>.22:continue
        n=e['end']-e['start']
        if n<30:continue
        phrase=e.get('_phrase',[])
        text=''.join(z[0] for z in phrase)
        focus=g['stress']
        idx=text.find(focus) if focus else -1
        if idx<0 or text.count(focus)!=1:continue
        timed=phrase[idx:idx+len(focus)]
        if sum(t[2] for t in timed)<.6*len(timed):continue
        cue=max(0,min(n-1,round(timed[0][1]*30)-e['start']))
        beat=g['beat']
        fx=dict(beat=beat,anchor=focus,cue=cue,lesson=e['lesson207'],mode='原景',link=g.get('link'))
        meta['direction207']=fx
        moment=e['at']+cue
        if moment-last<54:continue
        acts=[a for a in e.get('_acting_events',[]) if a.get('confidence',0)>=.6
              and abs(a['apex_t']*30-cue)<=13 and all(.025<z<.975 for z in a.get('anchor_xy',[0,0])[:2])]
        if beat=='method':acts=[a for a in acts if a.get('side')!='face']
        # Expressive change and spoken stress must coincide. No synthetic action on an offscreen hand.
        act=min(acts,key=lambda a:abs(a['apex_t']*30-cue)) if acts else None
        if (act and beat in ('reversal','method') and n>=52 and h<.52
            and act['confidence']>=.75 and abs((e['lesson207'].get('change') or 1)-1)>=.06
            and max(f[0]+f[2]/2 for f in faces)-min(f[0]+f[2]/2 for f in faces)<.09
            and max(f[1]+f[3]/2 for f in faces)-min(f[1]+f[3]/2 for f in faces)<.09):
            peak=round(act['apex_t']*30)
            center=[x+w/2,y+.44*h]
            if act.get('side')!='face':
                center=[.65*a+.35*b for a,b in zip(center,act['anchor_xy'])]
            apex=round((2*cue+peak)/3)
            depth=min(.047,max(.032,(.55-h)*.5),max(.034,abs(1-(e['lesson207']['change'] or 1))*.52))
            if apex>=10 and n-apex>=14 and all(f[0]>.045 and f[0]+f[2]<.955 and f[1]>.055 for f in faces):
                fx.update(camera=dict(start=max(0,apex-17),peak=apex,hold=min(n-12,apex+12),end=min(n-1,apex+34),
                    amount=round(depth,4),center=center,reason=act['kind'],observed=peak),mode='动作跟随')
        if beat in ('promise','reversal'):
            for (a,b,line),cap in zip(e['lines'],meta['captions']):
                if focus not in line or len(line)>14 or b-a<.68 or cap.get('headline_only'):continue
                if beat=='reversal' and not (act or g.get('reported')):continue
                import re as regex
                # Use the original sentence, one line. Emphasis replaces the old caption.
                core=focus
                if beat=='reversal':
                    m=regex.search(regex.escape(focus)+r'.{0,2}',line)
                    core=m[0]
                elif len(core)>6:continue
                fsize=116 if beat=='promise' else 86
                wt=880 if beat=='promise' else 760
                runs=[]
                left,right=line.split(core,1)
                for size in range(fsize,59,-2):
                    normal=50 if beat=='promise' else 54
                    runs=[(s,sz,weight) for s,sz,weight in [(left,normal,570),(core,size,wt),(right,normal,570)] if s]
                    width=sum(round(layout19.face(sz,weight).getlength(s)) for s,sz,weight in runs)+10*(len(runs)-1)
                    if width<=920:break
                if width>920 or size<62:continue
                cy=round(max(1336,min(1420,max(f[1]+f[3] for f in faces)*1920+size*.65+75)))
                if cy-size*.59<max(f[1]+f[3] for f in faces)*1920+32:continue
                cap.update(runs207=runs,emphasis207=core,accent207=e.get('_tint207','#FFFDF8'),smoke11=False,weight=wt,size=size,cx=540,cy=cy,
                    box=[540-width//2,cy-size//2,width,size],color=layout19.WHITE)
                fx['mode']='语义排版' if 'camera' not in fx else '表情与引语'
                break
        if fx['mode']!='原景':last=moment
def amount(cam,i):
    def ease(t):
        t=max(0,min(1,t))
        return t*t*t*(10+t*(-15+6*t))
    return cam['amount']*min(ease((i-cam['start'])/max(1,cam['peak']-cam['start'])),ease((cam['end']-i)/max(1,cam['end']-cam['hold'])))
def camera(im,fx,i):
    import cv2
    cam=fx.get('camera')
    if not cam:return im
    scale=amount(cam,i)
    if scale<.0001:return im
    x,y=cam['center']
    return cv2.warpAffine(im,cv2.getRotationMatrix2D((x*1080,y*1920),0,1+scale),(1080,1920),flags=cv2.INTER_CUBIC)
def typeset(s):
    import cv2,numpy as np
    from PIL import Image,ImageDraw,ImageFilter
    from layout19 import face
    runs=s['runs207']
    w,h=s['box'][2:]
    art=Image.new('RGBA',(w+40,h+52))
    style=s.get('design25')
    shade,outline='#080612be','#120E1740'
    if style:
        base='#ffffff' if style['polarity']=='dark' else '#000000'
        shade=base+'%02X'%round(78+202*style['backing'])
        outline=base+'40'
    def ink(shadow):
        x=20
        for text,size,weight in runs:
            font=face(size,weight)
            color='#fffdf8' if text!=s['emphasis207'] else s['accent207']
            if style:color=tuple(reversed(style['emphasis' if text==s['emphasis207'] else 'ink']))
            ImageDraw.Draw(art).text((x,h+15+(size-h)*.13+(4 if shadow else 0)),text,font=font,anchor='ls',
                fill=shade if shadow else color,stroke_width=(3+round(style['backing']*4) if style else 3) if shadow else 1,
                stroke_fill=(shade if style else '#090711bd') if shadow else outline)
            x+=round(font.getlength(text))+10
    ink(True)
    art=art.filter(ImageFilter.GaussianBlur(5))
    ink(False)
    return cv2.cvtColor(np.array(art),cv2.COLOR_RGBA2BGRA)



