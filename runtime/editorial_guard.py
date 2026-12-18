"""Local preflight before MCP contact sheets, overlays or opening teasers."""
import json, re
from collections import defaultdict
import live_media as lm
import auto_privacy as ap
import media_color as mc
import screen_index as idx
import contact_list,render_book

HOP=12
def observe(p,m):
    d=p.folder/'Screen'
    d.mkdir(exist_ok=True)
    path=d/('local-guard-'+lm.digest(['observe-1',m['media_key'],HOP])+'.json')
    last=round(m['duration']*30)
    if not render_book.valid(path):
        boxes,cuts,ns=ap.motion(p,m,0,last,HOP)
        if not ns:raise ValueError('无法定位录屏画面')
        observed=dict(ap.observations(p,m,ns))
        render_book.store(path,dict(boxes=boxes,cuts=sorted(cuts),samples=observed))
    obj=json.loads(path.read_text('utf8'))
    return ({int(i):r for i,r in obj['boxes'].items()},set(obj['cuts']),
            {int(i):r for i,r in obj['samples'].items()},last)


import unicodedata
import screen_privacy as sp
def compact(t):return ''.join(unicodedata.normalize('NFKC',t).lower().split())
AUTHOR=re.compile(r'^(?:@[\w.\-·]|(?:抖音号|小红书号|快手号|作者id|uid|账号id|视频号id)[:：]?[\w.-]|(?:作者|视频号|昵称|发布者)[:：][\w.-])')
PRIVATE=re.compile(r'微信|weixin|wechat')
def player(p,m,n,r):
    # Search for a distinct player boundary around the byline, never blur a full desktop.
    px=lm.ff(*lm.RESTRICT,'-ss',n/30,'-i',mc.preview_file(m,p.folder),'-vf','scale=160:90:flags=area',
             '-frames:v',1,'-pix_fmt','gray','-f','rawvideo','pipe:1')
    if len(px)!=14400:return
    x=min(158,int(r['x']*160)+2);y=min(88,int(r['y']*90))
    def span(flags,k):
        a=b=k
        while a>0 and any(flags[max(0,a-2):a]):a-=1
        while b<len(flags)-1 and any(flags[b+1:b+3]):b+=1
        return a,b+1
    a,b=span([sum(v<165 for v in px[i*160+x:i*160+min(x+40,160)])>.29*min(40,160-x) for i in range(90)],y)
    l,h=span([sum(v<165 for v in px[a*160+i:b*160+i:160])>(b-a)*.29 for i in range(160)],x)
    if h-l>22 and b-a>19 and (h-l)*(b-a)<14400*.81 and x-l<(h-l)*.45 and y-a>(b-a)*.48:
        return (l/160,a/90,h/160,b/90)

def plan(p,m):
    windows,cuts,obs,last=observe(p,m)
    if not obs:raise ValueError('本机 OCR 没有返回检测帧，暂停发送录屏')
    contacts,miss=contact_list.scan(p,m,obs,windows,cuts,0,last,HOP)
    masks=defaultdict(list)
    for n,b in contacts.items():masks[n].append(b)
    kinds=set(['contacts'] if contacts else [])
    light=[];uncertain=[];hits=[]
    edges=sorted({0,last,*cuts})
    for start,end in zip(edges,edges[1:]):
        samples=[n for n in sorted(obs) if start<=n<end]
        authors=[]
        for n in samples:
            for r in obs[n]:
                t=compact(r['text'])
                auth=AUTHOR.search(t)
                if not auth and not PRIVATE.search(t):continue
                k='author' if auth else 'wechat'
                kinds.add(k)
                x,y,w,h=[r[z] for z in 'xywh']
                b=ap.fit((x-.012,y-.011,x+w+.019,y+h+.012))
                if auth:authors.append((n,r))
                for j in range(max(start,n-HOP),min(end,n+HOP+1)):masks[j].append((k,b))
        if authors:
            # Split on long absences or relocated players, cover intermittent missed reads.
            groups=[]
            for n,r in authors:
                if not groups or n-groups[-1][-1][0]>HOP*3 or abs(r['x']-groups[-1][-1][1]['x'])>.04 or abs(r['y']-groups[-1][-1][1]['y'])>.05:groups.append([])
                groups[-1].append((n,r))
            for group in groups:
                lo=max(start,group[0][0]-HOP);hi=min(end,group[-1][0]+HOP+1)
                n,r=group[len(group)//2]
                rect=player(p,m,n,r) if compact(r['text']).startswith('@') else None
                if rect:
                    l,t,u,b=rect;w=u-l;h=b-t
                    light.append(dict(x=l,y=t,w=w,h=h,start=lo/30,end=hi/30,style='soft',strength=.46))
                    kinds.add('embedded_video')
                    for j in range(lo,hi):
                        masks[j].extend([('byline',(l,max(t,r['y']-.022),min(u,l+w*.58),min(b,r['y']+.053))),
                                         ('avatar',(u-.105*w,t+.28*h,u,t+.62*h))])
                elif compact(r['text']).startswith('@'):uncertain.append([lo,hi])
                for j in range(lo,hi):
                    masks[j].append(('author',ap.fit((r['x']-.01,r['y']-.012,r['x']+r['w']+.02,r['y']+r['h']+.012))))
        elif any(re.search('抖音|快手号|小红书号|@切换|创作者主页',compact(r['text'])) for n in samples for r in obs[n]):
            uncertain.append([start,end])
    for n,rows in obs.items():
        for r in rows:
            t=compact(r['text'])
            if '@' in t or PRIVATE.search(t) or AUTHOR.search(t):continue
            if any(r['x']<x2 and r['x']+r['w']>x1 and r['y']<y2 and r['y']+r['h']>y1 for _,(x1,y1,x2,y2) in masks.get(n,[])):continue
            if any(q['start']<=n/30<q['end'] and q['x']<=r['x']<q['x']+q['w'] and q['y']<=r['y']<q['y']+q['h'] for q in light):continue
            hits.append(dict(time=n/30,text=t,x=r['x'],y=r['y'],w=r['w'],h=r['h']))
    return dict(editorial=True,dynamic=True,ranges=ap.runs(masks),zones=light,policy=dict(style='soft',strength=1.35),
                hits=hits,summary=dict(kinds=sorted(kinds),text_detected=any(obs.values()),samples=len(obs),contact_frames=len(contacts),
                cuts=sorted(cuts),review=uncertain+ap.spans(miss),player_windows=len(light)))
def inspect_source(p,ref):
    # Only write source-specific artifacts here. Publish in import order, on the owner thread.
    m=p.pool[ref]
    if m.get('guard_v1'):return m,None
    doc=plan(p,m)
    info=dict(hits=doc.pop('hits'),summary=doc.pop('summary'))
    if doc['ranges']:
        doc['source']=ref
        token=lm.digest(['editorial1',m['media_key'],doc])
        dest=sp.prepare(p,doc,token)
        new=lm.add_file(dest,p.folder,int(ref[1:]))
        new['masked']=dict(original=m.get('masked',{}).get('original',m),zones=m.get('masked',{}).get('zones',[])+doc['zones'],ranges=doc['ranges'])
        for k in ('srt','asr_signature'):
            if k in m:new[k]=m[k]
        new['guard_v1']=info
        return m,new
    return m,dict(m,guard_v1=info)

def publish(env,p,ref,pair):
    original,new=pair
    if p.pool[ref] is not original:raise ValueError('录屏已变化，请重新分析')
    if new is not None:
        if new['path']!=original['path']:sp.swap(env,p,ref,new)
        else:p.pool[ref]=new
    return p.pool[ref]['guard_v1']['summary']

def guard(env,p,ref):
    return publish(env,p,ref,inspect_source(p,ref))

