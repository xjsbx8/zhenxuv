"""Whole-timeline arbitration of optional presentation layers, in output frames."""
from collections import Counter
from statistics import median
import math,re

def inspect(e):
    s=e.get('stack212') or {}
    mode=s.get('mode','native')
    m=e.get('layout19') or {}
    ctx=e.get('_narrative20') or {}
    role=(e.get('performance215') or {}).get('beat') or ctx.get('intent',e.get('intent'))
    title=(m.get('presenter11') or {}).get('title')
    hold=bool(ctx.get('hold') or role in ('reaction','response','hold','pause') or e.get('arc')=='payoff')
    protected=bool(e.get('focus')!='compose' or not m or m.get('presentation')!='auto'
        or e.get('auto_direct') is False or m.get('manual') or e.get('_manual19')
        or e.get('_proof19') is not None or any(e.get(k) for k in ('actions','choices212','picture_take','screen212','motion20','space20',
            'document_context','proof19','evidence19','evidence_take','visual_span','declined20'))
        or mode not in ('performance','object','extracted','contact','native')
        or any(l['op'] not in ('type','ring','zoom','depth','focus') for l in e.get('layers',[]))
        or (m.get('acting209') or {}).get('mode')=='contain')
    n=e['end']-e['start']
    if mode=='performance':kind=s['kind']
    elif mode!='native':kind=mode
    elif title:kind='title'
    elif m.get('acting209'):kind='detail'
    elif m.get('interaction208',{}).get('track'):kind='motion'
    elif m.get('direction207',{}).get('camera'):kind='camera'
    elif e.get('layers') or s.get('layers') or m.get('interaction208') or m.get('direction207',{}).get('mode','原景')!='原景' or any(c.get('runs207') for c in m.get('captions',[])):kind='text'
    else:kind='quiet'
    layers=s.get('layers',[])
    start=max(0,s.get('start',min((l['start'] for l in layers),default=0)))
    stop=min(n,s.get('end',max((l['end'] for l in layers),default=n)))
    if title:start,stop=title['start'],title['end']
    cue=e['at']+int(s.get('anchor',(start+stop)//2))
    density=max([len(t)/max(.5,b-a) for a,b,t in e.get('lines',[])]+[0])
    subject=kind in ('shape','object','extracted','tool','hand','contact')
    score=dict(shape=5.5,tool=4.1,hand=3.1,object=4,extracted=5,contact=3.5,
               title=2.4,detail=3,motion=2.7,camera=1.35,text=1.45).get(kind,0)
    if ctx.get('emphasis') or role in ('show','use','result','contrast','product'):score+=.9
    if ctx.get('repeated'):score-=2.4
    if s.get('partial'):score-=.65
    if n<21 or stop-start<8:score-=2
    if density>7:score-=min(4,(density-7)*.65)
    if (e.get('pulse') or {}).get('response_peak215') is not None and not subject:score-=1.5
    if (e.get('analysis206') or {}).get('check_words'):score-=2
    ref=(e.get('performance215') or {}).get('support') or {}
    pace=ref.get('duration') or e.get('reference_frames')
    if not isinstance(pace,(float,int)) or not 12<=pace<=240:pace=None
    return dict(role=role,pace=pace,kind=kind,locked=protected,hold=hold,cue=cue,start=e['at']+start,end=e['at']+stop,
        value=round(score,3),link=bool(s.get('carry')),dense=density>7,
        key=s.get('word') or e.get('keyword') or '',soft=kind=='shape' and
        (s.get('impact216') or {}).get('style')=='settle')

def arc(rows):
    """Find focus within a thought, without assigning opening or closing privileges."""
    refs=[r['pace'] for r in rows if r['pace']]
    pace=max(.76,min(1.32,median(refs)/42)) if refs else 1.
    groups=[]
    for i,row in enumerate(rows):
        previous=rows[i-1] if i else None
        if (not previous or previous['hold'] or row['start']-previous['end']>60*pace
            or (row['role'] in ('show','introduce','product') and previous['role'] in
                ('result','use','contrast','demonstrate') and not row['link'])):
            groups.append([])
        groups[-1].append(i)
    for j,group in enumerate(groups):
        eligible=[i for i in group if not rows[i]['locked'] and not rows[i]['hold']
                  and rows[i]['kind']!='quiet' and rows[i]['value']>1.8]
        def merit(i):
            r=rows[i]
            return r['value']+.85*(i+1<len(rows) and rows[i+1]['link'])+.4*(r['role']=='result')
        peak=max(eligible,key=merit,default=None)
        for i in group:
            r=rows[i]
            r.update(section=j+1,peak=peak,pace_scale=pace)
            if peak is None:continue
            if i==peak:r['value']+=.65
            elif not r['link'] and abs(r['cue']-rows[peak]['cue'])<60*pace:
                r['value']-=.85

def choose(rows):
    """Bounded search. Preserve linked phrases as units, not a periodic quota."""
    # score, choices, last emphasis, pressure in the recent phrase
    states=[(0.,(),None,0.)]
    for i,r in enumerate(rows):
        kind=r['kind']
        pace=r.get('pace_scale',1.)
        if r['locked']:options=('keep',)
        elif r['hold'] or kind=='quiet':options=('rest',)
        else:options=('rest','accent','trace') if r['soft'] else ('rest','accent')
        pool={}
        for total,path,last,load in states:
            for op in options:
                active=op!='rest' and kind!='quiet'
                linked=r['link'] and i>0 and path[-1] in ('accent','trace')
                if active and r['link'] and not linked and not r['locked']:continue
                if linked and rows[i-1]['kind']!='shape' and active:continue
                prev=rows[last] if last is not None else None
                gap=max(0,r['start']-prev['end']) if prev else 1000
                strength=.52 if op=='trace' or kind=='text' else 1.
                gain=0.
                pressure=load
                if active:
                    pressure=load*math.exp(-max(0,r['cue']-prev['cue'])/(88*pace)) if prev else 0
                    if op!='keep':
                        gain=r['value']-strength*(.8+pressure*2.1)
                        if op=='trace':gain-=1.9
                        if linked:gain+=1.55
                        elif prev:
                            gain-=max(0,1-gap/(34*pace))*2.7*strength
                            if kind==prev['kind']:gain-=max(0,1-gap/140)*3.8
                            if r['key'] and r['key']==prev['key']:gain-=max(0,1-gap/180)*3.5
                        if i+1<len(rows) and rows[i+1]['hold'] and not linked:
                            gain-=max(0,1-(rows[i+1]['start']-r['end'])/19)*strength*1.2
                    pressure+=strength
                pos=i if active else last
                state=(total+gain,path+(op,),pos,pressure)
                key=(pos,round(pressure*10),op)
                if key not in pool or pool[key][0]<state[0]:pool[key]=state
        states=sorted(pool.values(),key=lambda x:-x[0])[:48]
    return states[0][1]

def rest(e):
    import layout19
    m=e['layout19']
    e.pop('stack212',None)
    e.update(layers=[],layers_json='[]')
    for k in ('interaction208','direction207','acting209'):m.pop(k,None)
    m['presenter11']=dict(kind='speaker')
    for c in m['captions']:
        for k in ('headline_only','runs207','emphasis207','accent207','serif11'):c.pop(k,None)
        size,weight,w,h=layout19.measure(c['text'],'caption',920)
        x=max(72+w//2,min(1008-w//2,c['cx']))
        y=c['cy']
        c.update(cx=x,size=size,weight=weight,box=[x-w//2,y-h//2,w,h],color=layout19.WHITE,smoke11=False)
    if e.get('pulse'):e['pulse'].update(design='natural',beat_count=0,choreography_beats=[],window=[])

def arrange(events):
    rows=[inspect(e) for e in events]
    arc(rows)
    ops=choose(rows)
    colors=[(e.get('stack212') or {}).get('ink') or e.get('_tint207') for e,r,op in zip(events,rows,ops) if op in ('accent','trace')]
    colors=[bytes.fromhex(c[1:]) for c in colors if isinstance(c,str) and re.fullmatch('#[0-9a-fA-F]{6}',c)]
    ink='#'+bytes(round(median(v)) for v in zip(*colors)).hex().upper() if colors else None
    for i,(e,r,op) in enumerate(zip(events,rows,ops)):
        if e.get('focus')!='compose':continue
        why={'keep':'保留指定构图、证据或保护层','trace':'保留主体轮廓，减少连续放大',
             'accent':'保留实拍动作衔接' if r['link'] else '保留本段优先级较高的视觉提示',
             'rest':('给表情和结论留白' if r['hold'] else '原景已足够' if r['kind']=='quiet'
                     else '优先读清原话' if r['dense'] else '避免相邻镜头重复强调或抢占后续动作')}[op]
        if op=='rest' and r['kind']!='quiet':rest(e)
        if op in ('accent','trace'):
            s=e.get('stack212') or {}
            if op=='trace':
                s['impact216'].update(style='trace',gain=0.,reserve=14,reason=why)
            if ink:
                if s.get('mode')=='performance':s['ink']=ink
                for c in e['layout19']['captions']:
                    if c.get('runs207'):c['accent207']=ink
        e['rhythm217']=dict(choice=op,candidate=r['kind'],reason=why,linked=r['link'] and op=='accent',
                            cue=r['cue'],value=round(r['value'],2),dense=r['dense'],section=r['section'],
                            focus_shot=None if r['peak'] is None else r['peak']+1,pace_scale=round(r['pace_scale'],3))

def summary(events):
    counts=Counter(e['rhythm217']['choice'] for e in events if 'rhythm217' in e)
    return dict(counts)

