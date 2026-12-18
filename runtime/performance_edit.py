"""M10.6: plan performance cues on the edited audio clock, independent of caption pagination."""
import math,statistics,re,subprocess,sys,json,tempfile,colorsys
from pathlib import Path
import live_media as lm, director_access, media_color
from portrait_direct import title_for
import spatial
REV='performance-2'
MODES=('natural','lively','restrained')
def clamp(x,low=0,high=1):return max(low,min(high,x))
def prep(p,a,m,shots,words,pages):
    auth=director_access.require(p)
    if not a.get('reference') or a.get('headlines') or a.get('alt_crop') or a.get('theme') or a.get('omit_pages'):
        raise ValueError('表演编导需要参考片，自动确定颜色、标题和镜头，请勿传手工样式或切点')
    if not words or not pages:raise ValueError('需要转写词时间与口播原文')
    video={'.mp4','.mov','.m4v','.mkv'}
    ref=lm.media(a['reference'],video)
    raw=lm.verified(m)
    screens=[lm.media(k['file'],video) for k in a.get('candidates',[]) if k['kind']=='screen']
    if ref in screens or ref==raw:raise ValueError('请分开参考片和正片素材')
    if len(screens)!=len(a.get('candidates',[])):raise ValueError('表演模式当前只接收录屏候选，实物照片请用普通参考模式')
    if m['duration']>180:raise ValueError('表演分析当前支持三分钟内的口播')
    creative=a['performance']=='creative'
    if creative and any(k in a for k in ('theme','headlines','alt_crop','caption_y','omit_pages','bottom_fade')):raise ValueError('创意模式自动排版，不接受手工镜头和样式')
    key=lm.digest([REV,creative,auth['session'],m['sha256'],[(str(f),lm.fingerprint(f))for f in (ref,*screens)]])
    if getattr(p,'_perf',None) and p._perf[0]==key and not a.get('refresh'):
        result=p._perf[1]
    else:
        with tempfile.TemporaryDirectory(dir=p.folder) as tmp:
            inp=Path(tmp)/'input.json';out=Path(tmp)/'out.json'
            inp.write_text(json.dumps(dict(creative=creative,raw=str(raw),ref=str(ref),screens=list(map(str,screens)),chain=media_color.video_chain(m))),'utf8')
            cp=subprocess.run([str(lm.ai_python()),'-B',str(Path(__file__).with_name('performance_probe.py')),str(inp),str(out)],stdin=subprocess.DEVNULL,capture_output=True,timeout=480)
            if cp.returncode:raise ValueError('表演分析失败，请确认已安装 OpenCV 4.x。'+cp.stderr.decode('utf8','replace')[-350:])
            result=json.loads(out.read_text('utf8'))
            p._perf=(key,result)
    if creative:
        import creative as script,shot_intent
        result['model']['intent_profile']=shot_intent.resolve(ref)
        base=plan(result,shots,words,pages,'lively')
        return script.direct(base,result,shots,pages,auth,a.get('semantics',[]),words,a.get('actor_mode','auto'))
    return plan(result,shots,words,pages,a['performance'])
def camera_allowed(focus_source):
    # Speech, hand motion and fingertip tracking still guide emphasis and text
    # placement. Only a tracked product warrants an automatic change of scale.
    return focus_source == 'product'

def plan(data,shots,words,pages,mode):
    ref=data['model'];s=data['source'];rec=s['frames']
    trace=spatial.map_frames(s,shots)
    fs=[];tokens=[];offset=0
    for shot in shots:
        left,right=(round(shot[k]*30)for k in ('src_start','src_end'))
        for f in rec:
            if left<=f[0]*30<right:fs.append([round(f[0]*30)-left+offset,*f[1:]])
        for w in words:
            if left<=round(w['start']*30)<right:tokens.append((round(w['start']*30)-left+offset,w['word']))
        offset+=right-left
    db=[x[7] for x in fs if x[7]>-55];base=statistics.median(db or [-40])
    pitch=statistics.median([x[8] for x in fs if 70<x[8]<320] or [150])
    face=statistics.median(x[3]for x in fs)
    valid=s['face_hits']>=max(2,len(rec)//14)
    vigor=clamp(.45*ref['voice_gesture_overlap']+ref['gesture_ratio']+.5*ref['scale_spread'],.25,1)
    # Reference colours are tempered for contrast on a real foreground.
    hue=ref.get('highlight_hue')
    rgb=colorsys.hsv_to_rgb(((hue if hue is not None else 45)%360)/360,.66 if mode=='lively' else .22,1)
    ink='0x'+''.join('%02x'%round(255*z) for z in rgb)
    def signals(x):
        hand=clamp(x[4]*22) if abs(x[5]-x[1])>.17 else 0
        anchor=spatial.anchor(trace,x[0])
        if anchor:hand=max(hand,anchor[3]*.78)
        emphasis=clamp((x[7]-base+6)/14)
        tone=clamp(abs(x[8]/pitch-1)*2.4) if pitch*.6<x[8]<pitch*1.7 else 0
        return hand,emphasis,tone,clamp((x[9]-3)/13)
    acts=[];events=[]
    for i,(t,u,text) in enumerate(pages):
        l,r=round(t*30),round(u*30)
        window=[x for x in fs if l<=x[0]<r]
        if not window:continue
        # Find speech acts with nearby words as context. The accent is located inside each act.
        neg=re.search('没(?:有)?|不可能|从来不|并非|不是|别再|无法|失败|千万别',text)
        query=re.search('什么时候|多少|几[点个次]|怎么|哪[里个]|为什么|多久',text)
        reveal=re.search('找到|查到|显示|看到|出现|结果|成功|解决|揭晓|证据|对比|记录',text)
        label='反驳' if neg else '提问' if query else '揭示' if reveal else '开场' if i==0 else '叙述'
        marker=neg or query or reveal
        local=[(t0,w) for t0,w in tokens if l<=t0<r]
        word_at=next((t0 for t0,w in local if marker and w.strip() and (w in marker[0] or marker[0] in w)),None)
        if word_at is None and i==0 and local:word_at=local[len(local)//2][0]
        def salience(x):
            hand,em,tn,exp=signals(x)
            return (.34+.10*vigor)*hand+.34*em+.12*tn+.11*exp+(.5*math.exp(-abs(x[0]-word_at)/6) if word_at!=None else 0)
        peak=max(window,key=salience);k=peak[0]
        hand,em,tn,exp=signals(peak)
        score=salience(peak)
        role=label if label!='叙述' else ('动作强调' if hand>.66 and score>.71 else '叙述')
        info=dict(text=text,intent=role,peak=k,focus_word=word_at,gesture=round(hand,3),energy_db=peak[7],pitch_hz=peak[8],face_delta=peak[9],score=round(score,3))
        acts.append(info)
        if not valid or score<.48 or (role=='叙述' and mode!='lively'):continue
        if label=='叙述' and (mode!='lively' or hand<.53 or em<.70):continue
        if mode=='restrained' and label not in ('揭示','提问','反驳','开场'):continue
        if mode=='natural' and (hand<.32 or score<1.1):continue
        if mode=='restrained' and label=='反驳' and em<.55:continue
        xf=statistics.median(x[1]for x in window);yf=statistics.median(x[2]for x in window)
        influence=hand*(.4+.25*vigor)
        point=spatial.anchor(trace,k)
        px,py=point[:2] if point else peak[5:7]
        focus=clamp(xf+(px-xf)*influence,.2,.8)
        y=clamp(yf+(py-yf)*influence*.35,.24,.59)
        # Subtract approach already supplied by the subject. Avoid pushing a wrist out of frame.
        approach=max(0,peak[3]-face)
        amount={'natural':.048,'lively':.132,'restrained':.070}[mode]
        amount*=clamp((.46+vigor*.68)*(.75+score*.26)-approach*3,.24,1.1)
        if peak[3]>.84:amount*=.55
        span=round({'natural':20,'lively':9,'restrained':24}[mode]*(1.12-.24*em))
        events.append(dict(peak=k,gain=round(amount,4),x=round(focus,3),y=round(y,3),span=span,
                       score=round(score+(.4 if marker else 0),3),reason=role,word=word_at,
                       title=title_for(text) if role not in ('动作强调','叙述') else '',hand=round(hand,3),focus_source=point[2] if point else 'motion',side='left' if px>.5 else 'right'))
    selected=[]
    separation={'natural':130,'lively':max(51,round(76-22*vigor)),'restrained':114}[mode]
    for e in sorted(events,key=lambda a:-a['score']):
        if e['reason']=='动作强调' and any(x['reason']=='动作强调' for x in selected):continue
        if len(selected)>=min(18,max(1,round(offset/separation*.74))):break
        if not any(abs(e['peak']-k['peak'])<separation for k in selected):selected.append(e)
    moves=[];titles=[]
    for e in sorted(selected,key=lambda a:a['peak']):
        k=e['peak'];span=e['span']
        e['begin']=max(0,k-span);e['end']=min(offset-1,k+round(span*1.68))
        if k<=e['begin'] or k>=e['end']:continue
        if mode=='restrained':
            e['end']=min(offset-1,k+span*3)
        moves.append(e)
        if mode=='lively' and e['title'] and len(e['title'])<=6 and e['reason']!='提问':
            a=e['word'] if e['word']!=None else k
            titles.append(dict(text=e['title'],start=max(0,a-2),end=min(offset,a+round(25+vigor*9)),side=e['side'],color=ink))
    insert=None
    if mode!='natural':
        for i,act in enumerate(acts):
            ctx=''.join(x['text'] for x in acts[max(0,i-2):i+1])
            if not re.search('搜|查|找|检索|回看',ctx) or not re.search('时间|几点|什么时候|日期',act['text']):continue
            source=next(((f,x)for f,x in data['screens'].items()if x and {'search','time'}<=set(x['features'])),None)
            if source:
                path,item=source
                mark=act['focus_word'] or act['peak']
                before=next((x['focus_word']for x in reversed(acts[:i]) if x['intent']=='揭示' and x['focus_word']),None)
                end=min(offset,mark+65)
                start=max(0,end-round(item['seconds']*30)+2,(before or mark)-(5 if mode=='lively' else 11))
                if end-start>=32:
                    insert=dict(file=path,**item,begin=start,end=end,emphasis=mark,reason='检索语义及时间列均已验证，录屏只作示例')
                break
    if insert:
        titles=[x for x in titles if x['end']<insert['begin']]
        moves=[x for x in moves if x['peak']<insert['begin'] or x['begin']>=insert['end']]
    moves=[m for m in moves if camera_allowed(m['focus_source'])]
    titles=spatial.place(trace,moves,titles)
    return dict(revision=REV,tracking=s.get("tracking",{}),performance=mode,source_frames=len(rec),face_hits=s['face_hits'],frames=offset,
      reference=ref,voice_baseline_db=round(base,2),acts=acts,moves=moves,titles=titles,screen=insert,accent=ink)

def composite(parts,td,plan,W,H,font):
    """Resample the original only once. Frame numbers are on the conformed shot clock."""
    mode=plan['performance']
    moves=plan['moves']
    z=[];x=[];y=[]
    for e in moves:
        a,b,c=e['begin'],e['peak'],e['end']
        # eased in and out. The motion centre interpolates subject and gesture.
        shape=f"if(lt(on,{b}),0.5-0.5*cos(PI*(on-{a})/{b-a}),0.5+0.5*cos(PI*(on-{b})/{c-b}))"
        val=f"if(between(on,{a},{c}),{e['gain']}*{shape},0)"
        z.append(val)
        x.append(f"if(between(on,{a},{c}),{e['x']},0)")
        y.append(f"if(between(on,{a},{c}),{e['y']},0)")
    prev='raw'
    if z:
        color={'natural':'','lively':',eq=saturation=1.04:contrast=1.018','restrained':',eq=saturation=0.88:contrast=1.025'}[mode]
        parts.append(f"[raw]format=yuv444p,zoompan=z='1+{'+'.join(z)}':x='(iw-iw/zoom)*({'+'.join(x)})':y='(ih-ih/zoom)*({'+'.join(y)})':d=1:fps=30:s={W}x{H},setsar=1,format=yuv420p{color}[framed]")
        prev='framed'
    def caption(text,x,y,size,color,start,end,name,outline=0):
        nonlocal prev
        (td/(name+'.txt')).write_text(text,'utf8')
        parts.append(f"[{prev}]drawtext=fontfile='{font}':textfile={name}.txt:expansion=none:fontsize={size}:fontcolor={color}:x={x}:y={y}:borderw={outline}:bordercolor=0x140f10@0.72:shadowx=1:shadowy=2:shadowcolor=black@0.6:enable='between(n,{start},{end-1})'[{name}]")
        prev=name
    for i,e in enumerate(plan['titles']):
        size=round(W*e['size'])
        x,y=(spatial.expression(e['keys'],axis)for axis in (1,2))
        caption(e['text'],x,y,size,e['color'],e['start'],e['end'],f'em{i}',round(W*.003))
    args=[]
    item=plan['screen']
    if item:
        a,b=item['begin'],item['end']
        args=['-ss',str(item['start']),'-t',str(item['seconds']),'-i',item['file']]
        x,y,cw,ch=item['crop'];bw=2*round(item['thumb_end']*cw/2)
        sw=2*round(W*(.437 if mode=='lively' else .414))
        sh=2*round(H*.062)
        sy=2*round(H*.288)
        # Pan down the real evidence panel from its playback control to the time rows.
        focus=int(clamp(item['emphasis']-a,7,b-a-3))
        ramp=min(focus,9 if mode=='lively' else 16)
        window=2*round(sh*cw/sw/2)
        if window>=ch:raise ValueError('录屏结果区过窄，无法安全构图')

        travel=f"clip((n-{focus-ramp})/{ramp},0,1)"
        move=f"0.5-0.5*cos(PI*{travel})"
        parts.append(f"[1:v]fps=30,trim=end_frame={b-a},setpts=PTS-STARTPTS,crop={cw}:{ch}:{x}:{y},split[panel][mini]")
        parts.append(f"[mini]crop={bw}:{2*round(ch/4)}:0:ih-oh,gblur=sigma=19[obscured]")
        parts.append(f"[panel][obscured]overlay=y=H-h,crop={cw}:{window}:0:'(ih-oh)*({move})',scale={sw}:{sh}:flags=lanczos,setsar=1[proof]")
        accent=plan['accent'] if mode=='lively' else '0x364b62'
        parts.append(f"[proof]drawbox=x={round(sw*item['thumb_end'])}:y=ih*.35:w={max(3,round(W*.006))}:h=ih*.60:color={accent}:t=fill:enable='gte(n,{focus})',format=yuva420p,fade=t=in:s=0:n=4:alpha=1,settb=1/30,setpts=N+{a}[evidence]")
        parts.append(f"[{prev}][evidence]overlay=x=(W-w)/2:y={sy}:repeatlast=0:eof_action=pass[withproof]")
        prev='withproof'
        caption('录屏示例',str(round((W-sw)/2)),str(sy-round(W*.047)),round(W*.034),'white',a+2,b,'proofnote',1)
    parts.append(f'[{prev}]null[vg]')
    return args
