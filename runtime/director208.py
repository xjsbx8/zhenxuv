"""M20.8. Pick grounded procedure beats, then negotiate attention with a moving performer."""
import re, math, statistics as st
from difflib import SequenceMatcher
from collections import Counter
ASK=r'怎[么麼樣样]|如何|为什|為什|想问|想問|有没有|有没有人|是不是|怎么办|到底|困[扰擾]|教你'
ACT=r'先|第[一二三四1234]|接下|再来|然[後后]|拿|用|[涂塗拍推按拧拉擦揉搓掰摊铺抹盖遮叠撕画點点放貼贴装切压掛挂拌刷喷倒拎夹]([上开下到在一好住着了掉出]|[两几])|给它|把它|这[儿里边邊個个样樣]'
RES=r'看[下到看出起一下]|发[现現]|[效结結]果|[对對]比|依[旧舊]|[还還]是|明[显顯]|[好完]了|變得|变得|之后|之後|[区區][别別]|有没[有]|左边|右边'
SWITCH=r'第[二三四234]|另外|另一个|另一[种種边側]|换[个一成]|相反|反过来|接下[来來]|再[试来換换]|但是'
def hit(pattern,t):return bool(re.search(pattern,t))
def similar(a,b):
    m=SequenceMatcher(None,a,b,autojunk=False)
    return max(m.ratio(),m.find_longest_match().size/max(8,min(len(a),len(b)))*.91)
def integrity(seq):
    # Do not promise a numbered set when the selected demonstrations fall short.
    nums='零一二三四五六七八九'
    def number(ch):return nums.index(ch) if ch in nums else int(ch)
    def ok(i,b):
        m=re.search(r'(?<!第)([二三四五六七八九2-9])(?:个|個|种|種|套|条|條)(?:办法|步[骤驟]|方法|技巧|方案|做法|思路|原因|重点|重點|建[议議])',b['t'])
        if not m:return True
        rest=seq[i+1:]
        cited={number(v) for a in rest for v in re.findall(r'第([一二三四五六七八九1-9])',a['t'])}
        if any(a['step'] and a['hands'] for a in rest[:1]):cited.add(1)
        return set(range(1,number(m[1])+1)).issubset(cited)
    return [b for i,b in enumerate(seq) if ok(i,b)]

def procedure(data,pool,seconds,corrections):
    import director207,editor206,story19,outcome209
    blocks=[]
    # Group by continuous speech. Only the uncorrected transcript votes for selection.
    for row in pool:
        k,j=row['take'],row['j']
        take=data['takes'][k]
        t=story19.norm(take['lines'][j][2])
        if hit('再[说来來]一遍|([嗯啊]){2}|[开開]始[录錄]|等一下[啊哈]|别录|[試试]音|关注我|[点點]赞|[订訂][阅閱]',t):continue
        v,acts,objs=editor206.visual(take,j)
        m=next((m for m in take.get('creative_moments',[]) if m['sentence_index']==j),{})
        manual=bool(m.get('has_hand_motion') or m.get('active_gestures') or any(a.get('side') not in (None,'face') for a in acts))
        if not outcome209.usable(take['words'][j]):continue
        conf=[w[3] for w in take['words'][j] if w[2].strip()]
        prev=blocks[-1] if blocks else None
        if not (prev and prev['k']==k and j==prev['items'][-1]['j']+1 and row['lo']-prev['end']<.78
                and row['hi']-prev['start']<6.6 and similar(prev['t'],t)<.62
                and not (hit(SWITCH,t[:5]) and len(prev['t'])>9)):
            prev=dict(k=k,t='',start=row['lo'],items=[],hands=False,qualities=[],q=[])
            blocks.append(prev)
        prev.update(end=row['hi'],t=prev['t']+t,hands=prev['hands'] or manual)
        prev['items'].append(row);prev['qualities'].append(v);prev['q'].extend(conf)
    if len({b['k'] for b in blocks})<3 or sum(b['hands'] for b in blocks)<2:return
    vocab=Counter(w for b in blocks for w in story19.words(b['t']))
    candidates=[]
    for pos,b in enumerate(blocks):
        t=b['t'];span=b['end']-b['start']
        if len(t)<4 or len(t)/span<1.45 or len(t)/span>10:continue
        ask=hit(ASK,t) and not hit('可以看到|能看到|有没有发现',t)
        verdict=outcome209.verdict(t) if not ask else ''
        res=bool(verdict) or (hit(RES,t) and not ask)
        step=hit(ACT,t) and not ask
        change=hit(SWITCH,t)
        if not (ask or step or res or change or b['hands']):continue
        dangling=hit('([然之]后|但是|因为|首先|就是|然后呢|一个|的时候|接下来|去把|的话|所以|用这个|去给|我就|这里的|有点|先把|[在给把让])$',t)
        if verdict and t.endswith(('存在','还在','會在','会在')):dangling=False
        dangling=dangling or outcome209.hanging(t)
        last_line=data['takes'][b['k']]['lines'][b['items'][-1]['j']][2]
        b.update(verdict=verdict,terminal=res and outcome209.qualified(last_line))
        restart=hit(r'(.{3,7})\1|[呃嗯]{2}|一二三[开開]',t)
        support=sum(vocab[w]>1 for w in story19.words(t))
        conf=st.mean(b['q']) if b['q'] else .58
        score=st.mean(b['qualities'])*2+conf*2-1.6+min(.85,support*.18)+min(1,len(t)/13)+.75*b['hands']-.35*span-3*restart-1.8*dangling
        b.update(ask=ask,res=res,step=step,change=change,dangling=dangling,score=score,pos=pos,cost=span+.15)
        candidates.append(b)
    if not any(b['res'] for b in candidates) or not any(b['step'] and b['hands'] for b in candidates):return
    beam=[(0,0,[])]
    for b in candidates:
        add=[]
        for score,cost,seq in beam:
            if b['cost']+cost>seconds or len(seq)>=10 or (seq and b['ask']):continue
            if not seq and (b['res'] or b['change'] or hit('^(然后|所以|因为|但是|这样|它就|那我就)',b['t'])):continue
            if b['res'] and not any(a['step'] for a in seq):continue
            if outcome209.duplicate(seq,b):continue
            if any(similar(a['t'],b['t'])>=.56 for a in seq):continue
            gain=b['score']+3.2*b['ask']+1.5*(b['step'] and b['hands'])+1.1*b['res']
            if b['res']:
                gain+=1.65*b['terminal']-1.9*(not b['terminal'])
                gain-=1.0*hit('可能|好像|不确定',b['t'])
            if seq:
                a=seq[-1]
                adjacent=a['k']==b['k'] and a['items'][-1]['j']+1==b['items'][0]['j']
                if a['dangling'] and not adjacent:continue
                gain+=1.2*adjacent+1.3*(a['step'] and b['res'])+1.4*(a['res'] and b['change'])
                gain-=2.5*(a['res'] and b['res'] and not adjacent and not b['change'])
                gain-=1.55*(a['step'] and b['step'] and not adjacent and not b['change'])
                gain-=min(2,(b['pos']-a['pos']-1)*.19)
                if b['k']==a['k'] and not adjacent:gain-=1
            add.append((score+gain,cost+b['cost'],seq+[b]))
        beam=sorted(beam+add,key=lambda v:v[0],reverse=True)[:256]
    valid=[x for x in beam if len(x[2])>=3 and x[2][-1]['terminal'] and not x[2][-1]['dangling'] and any(b['hands'] and b['step'] for b in x[2])]
    if not valid:return
    score,cost,seq=max(valid,key=lambda x:x[0])
    seq=integrity(seq)
    if len(seq)<3 or not any(b["step"] and b["hands"] for b in seq):return
    cost=sum(b["cost"] for b in seq)
    shots=[]
    for b in seq:
        items=b['items'];k=b['k'];take=data['takes'][k];j=items[0]['j']
        role='question' if b['ask'] else 'result' if b['res'] else 'switch' if b['change'] else 'action' if b['hands'] else 'context'
        intent,beat,reason={'question':('introduce','promise','用当事人的问题建立观看目标'),
            'action':('demonstrate','method','把视线带向实际动手的位置，有连续轨迹才表现细节'),
            'switch':('contrast','reversal','在方法改变时更新视觉重心'),
            'result':('result','resolve','停在原景让观众自行判断结果，保留否定与程度词'),
            'context':('explain','method','交代操作上下文，缺少动作证据就保留讲述')}[role]
        ref=story19.transfer(data,dict(question='hook',action='detail',switch='turn',result='payoff',context='flow')[role])
        learned=director207.reference(data,beat)
        if learned:ref.update(learned)
        ref['why']=reason+'。'+ref['seen']
        value,acts,objs=editor206.visual(take,j)
        shots.append(dict(take=k,first=j,last=items[-1]['j'],captions=[story19.caption(x['text']) for x in items],
            focus='compose',arc='flow',intent=intent,keyword='',anchor='',cue='none',document_context=False,
            analysis206=dict(strength=round(value,4),acting=[a['kind'] for a in acts],objects=[a.get('track_id') for a in objs],check_words=any(x['j'] in take.get('audio206',{}).get('low',[]) for x in items)),
            direction208=dict(role=role,manual=b['hands'],previous=shots[-1]['direction208']['role'] if shots else None,score=round(b['score'],3)),**ref))
    return dict(version='20.8',shots=shots,ranking206={},eligible=len(pool),target_s=seconds,estimated_s=round(cost,2),strategy='procedure208',score=round(score,3),calibration='ranking only',corrections=corrections)


def path(rows,n,cues):
    # Nearest wrist + tip continuity. Break on cuts, missing detections or hand swaps.
    trails=[]
    for row in rows:
        f=row.get('face') or {}
        if not f.get('box') or f.get('face_count',1)>1:continue
        i=round(row['t']*30)
        for h in row.get('hands',[]):
            p=h.get('pinch_anchor') if 'pinch' in str(h.get('gesture')) else h.get('index')
            if not p or 'wrist' not in h or not (0<=i<n and .066<p[0]<.934 and .09<p[1]<.72):continue
            finger='index'
            lm=h.get('landmarks',[])
            if len(lm)==21 and 'pinch' not in str(h.get('gesture')):
                # A folded index does not trump a different fingertip actually reaching the face.
                def length(v,w):return math.hypot((v[0]-w[0])*1080,(v[1]-w[1])*1920)
                l,top,width,height=f['box']
                def score(idx):
                    x,y=lm[idx][:2]
                    inside=(l-.02<x<l+width+.02 and top<y<top+height)
                    return length(lm[idx],lm[0])+.5*length(lm[idx],lm[idx-3])+85*inside+28*(idx==8)
                finger=max((8,12,16,20),key=score)
                p=lm[finger]
                if not (.066<p[0]<.934 and .09<p[1]<.72):continue
            x,y=round(p[0]*1080),round(p[1]*1920)
            w=tuple(round(v*b) for v,b in zip(h['wrist'],[1080,1920]))
            opts=[(math.dist(t[-1][1:3],(x,y))+.48*math.dist(t[-1][3],w),j) for j,t in enumerate(trails) if 0<i-t[-1][0]<=4 and (h.get('side'),finger)==t[-1][4]]
            if not opts or min(opts)[0]>155:trails.append([]);idx=-1
            else:idx=min(opts)[1]
            trails[idx].append((i,x,y,w,(h.get('side'),finger),f['box']))
    best=None
    for t in trails:
        if len(t)<7:continue
        for i,(_,x,y,w,side,face) in enumerate(t):
            pivot=t[i][0]
            err=min((abs(c-pivot) for c in cues),default=n)
            if err>30:continue
            sel=[u for u in t if pivot-18<=u[0]<=pivot+32]
            if len(sel)<7 or sel[-1][0]-sel[0][0]<13:continue
            drift=max(math.dist(u[1:3],(x,y)) for u in sel)
            if drift<10:continue
            near=face[0]-.06<x/1080<face[0]+face[2]+.06 and face[1]<y/1920<face[1]+face[3]+.08
            rank=len(sel)*1.5-err*.56+near*12+min(5,drift/18)-max(0,drift-240)*.03
            if not best or best[0]<rank:best=rank,sel,near
    if not best:return
    _,sel,near=best
    line=[]
    for i,x,y,*_ in sel:
        win=[u for u in sel if abs(u[0]-i)<=5]
        line.append([i,round(st.mean(u[1] for u in win)),round(st.mean(u[2] for u in win))])
    return dict(track=line,landmark=str(sel[0][4][1]),start=line[0][0],end=line[-1][0],near=near)

def free_corner(rows,fx,captions):
    # No inset over face, moving hand, lower captions or phone action column.
    obs=[]
    for row in rows:
        if not fx['start']-3<=row['t']*30<=fx['end']+3:continue
        for obj in [row.get('face')]+row.get('hands',[]):
            if obj and obj.get('box'):
                x,y,w,h=obj['box']
                obs.append([x*1080,y*1920,w*1080,h*1920])
    obs.extend(c['box'] for c in captions)
    def gap(x,y):
        return min(math.hypot(max(u-x,0,x-u-w),max(v-y,0,y-v-h)) for u,v,w,h in obs)
    _,px,py=fx['track'][len(fx['track'])//2]
    options=[]
    for rad in (157,137,118):
        for x in (rad+55,980-rad):
            for y in (1230-rad,rad+189,670,940):
                if gap(x,y)<rad+28:continue
                d=math.hypot(px-x,py-y)
                if d<rad+90 or d>810:continue
                options.append((rad-d*.105,x,y,rad))
    if options:return list(max(options)[1:])

def emphasis(e,faces):
    import layout19
    for a,cap in zip(e['lines'],e['layout19']['captions']):
        text=a[2]
        if a[1]-a[0]<.65 or len(text)>15 or cap.get('headline_only'):continue
        m=re.search(r'第[一二三四1234][步次种个樣样]|[怎为為][么麼样樣]|如何|有没有|有沒有|到底|[对對]比|另外|[还還]是|但是|[换換]一[个種种]',text)
        if not m or text.count(m[0])!=1:continue
        core=m[0];left,right=text.split(core)
        for size in range(99,63,-3):
            runs=[(s,sz,w) for s,sz,w in [(left,52,610),(core,size,840),(right,52,610)] if s]
            width=sum(round(layout19.face(sz,w).getlength(s)) for s,sz,w in runs)+10*(len(runs)-1)
            if width<=907:break
        if width>907 or max(f[1]+f[3] for f in faces)*1920+65>cap['cy']-size*.55:continue
        cap.update(runs207=runs,emphasis207=core,accent207=e.get('_tint207','#fff2c9'),smoke11=False,
            weight=840,size=size,cx=540,box=[540-width//2,cap['cy']-size//2,width,size],color=layout19.WHITE)
        return dict(mode='口播重音',anchor=core,start=max(0,round(a[0]*30)-e['start']),end=min(e['end']-e['start']-1,round(a[1]*30)-e['start']-1))

def fit(events):
    import brief11
    last=-1000;zoom=-1000
    for e in events:
        g=e.get('direction208')
        meta=e.get('layout19')
        if not g or not meta or not brief11.enabled(e):continue
        meta.pop('interaction208',None)
        for cap in meta['captions']:
            if not cap.get('text'):continue
            cap.update(smoke11=False,color='#FFFDF8',weight=660)
        if any(e.get(k) for k in ('declined20','proof19','picture_take','motion20','layers','document_context','visual_span')):continue
        if meta.get('presenter11',{}).get('title') or e['_narrative20']['hold'] or e['_narrative20']['repeated']:continue
        role=g['role'];rows=e.get('_tracking_rows',[])
        faces=[r['face']['box'] for r in rows if (r.get('face') or {}).get('box')]
        if len(faces)<max(5,.6*len(rows)) or role=='result':continue
        n=e['end']-e['start'];fx=None
        if role in ('action','context','switch','question') and (e.get('lesson207') or e.get('_source_only21')):
            letters=e.get('_phrase',[])
            text=''.join(z[0] for z in letters)
            cues=[round(letters[m.start()][1]*30)-e['start'] for m in re.finditer(ACT+'|'+ASK+'|'+SWITCH,text) if letters[m.start()][2]]
            if cues:
                # A sustained verb phrase can finish on contact, well after its first syllable.
                lo,hi=min(cues),max(cues)+72
                cues.extend(round(z[1]*30)-e['start'] for z in letters if z[2] and lo<=round(z[1]*30)-e['start']<=hi and z[0].isalnum())
            trace=path(rows,n,cues) if cues else None
            if trace and e['at']+trace['start']-last>28:
                dur=trace['end']-trace['start']
                spot=free_corner(rows,trace,meta['captions']) if dur>=26 and role!='question' and e['at']-zoom>116 else None
                if spot:
                    trace.update(mode='指尖细节',spot=spot);zoom=e['at']+trace['end']
                else:trace.update(mode='手势引线')
                trace['voice_frame']=min(cues,key=lambda c:abs(c-(trace['start']+trace['end'])/2))
                fx=trace
        if not fx and role in ('question','switch') and e['at']-last>25:
            fx=emphasis(e,faces)
        if fx:
            meta['interaction208']=fx
            last=e['at']+fx['end']

def paint(im,fx,i):
    if not fx.get('track') or not fx['start']<=i<=fx['end']:return im
    import cv2 as cv,numpy as np
    t=np.array(fx['track'])
    x,y=[round(np.interp(i,t[:,0],t[:,j])) for j in [1,2]]
    a=min(1,(i-fx['start'])/5,(fx['end']-i)/6)
    a=a*a*(3-2*a)
    if a<=0:return im
    before=im;im=im.copy()
    def stroke(points,weight=4):
        pts=np.round(points).astype('int32')
        cv.polylines(im,[pts+[1,2]],False,(45,34,29),weight+2,cv.LINE_AA)
        cv.polylines(im,[pts],False,(193,235,255),weight,cv.LINE_AA)
    # The picture always comes from this same original frame, before any overlay.
    if fx.get('spot'):
        u,v,r=fx['spot']
        r=round(r*(.93+.07*a))
        h=round(r/1.83)
        cx,cy=max(h,min(1080-h,x)),max(h,min(1920-h,y))
        patch=cv.resize(before[cy-h:cy+h,cx-h:cx+h],(2*r,2*r),interpolation=cv.INTER_CUBIC)
        yy,xx=np.ogrid[-r:r,-r:r]
        mask=np.clip(r-.75-np.hypot(yy,xx),0,1)[:,:,None].astype('float32')
        back=im[v-r:v+r,u-r:u+r]
        back[:]=(patch*mask+back*(1-mask)).astype('uint8')
        cv.circle(im,(u,v),r,(51,45,38),5,cv.LINE_AA)
        cv.circle(im,(u,v),r-1,(225,248,255),4,cv.LINE_AA)
        angle=math.atan2(y-v,x-u)
        theta=np.linspace(angle-.52,angle+.52,35)
        stroke(np.column_stack((u+(r+8)*np.cos(theta),v+(r+8)*np.sin(theta))),4)
    # Gesture marks point away from the hand, do not erase skin detail.
    side=-1 if x<540 else 1
    if fx['near']:
        if not fx.get('spot'):
            theta=np.linspace(-.85,.85*a,26)
            stroke(np.column_stack((x+side*64*np.cos(theta),y+72*np.sin(theta))),6)
            for angle in (-.45,.11):
                stroke([(x+side*math.cos(angle)*q,y+math.sin(angle)*q) for q in (81,81+21*a)],5)
    else:
        for ang,sz in ((-.92,19),(-.38,31),(.2,16)):
            stroke([(x+side*math.cos(ang)*z,y+math.sin(ang)*z) for z in (37,37+sz*a)],4)
    return cv.addWeighted(im,a,before,1-a,0) if a<1 else im

