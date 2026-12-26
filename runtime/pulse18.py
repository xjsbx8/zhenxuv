"""M18.3. Local evidence timing, phrase alignment and sequence-level contrast.
The host supplies semantic emphasis after observing the takes. No take IDs or
timecodes are used in the policy. Explicit legacy layers are left untouched.
"""
import difflib
import json
import re
import math
import numpy as np

def norm(s):
    return ''.join(c for c in s.lower() if c.isalnum())

def align(pages, raw_words, lo, hi):
    # Match corrected captions to ASR word offsets. Prefer a matched word just
    # after the page boundary when ASR contains extra particles.
    src, times = '', []
    for a,b,w,score in raw_words:
        part = norm(w)
        src += part
        times.extend(a+(b-a)*i/len(part) for i in range(len(part)))
    target = ''.join(map(norm,pages))
    anchors = {}
    for i,j,n in difflib.SequenceMatcher(None,src,target,autojunk=False).get_matching_blocks():
        for q in range(n):
            anchors[j+q] = times[i+q]
    reliable = len(anchors) >= .55*max(1,len(target))
    def at(i):
        if reliable and i in anchors:
            return anchors[i]
        return lo+(hi-lo)*i/max(1,len(target))
    cuts = [lo]
    margin = min(.45,(hi-lo)/len(pages)*.72)
    for j in range(1,len(pages)):
        i = sum(len(norm(x)) for x in pages[:j])
        cuts.append(min(hi-margin*(len(pages)-j),max(cuts[-1]+margin,at(i))))
    cuts.append(hi)
    return [[round(a,3),round(b,3),s] for a,b,s in zip(cuts,cuts[1:],pages)], [
        [c,round(at(i),3),bool(reliable and i in anchors)] for i,c in enumerate(target)]

def profile(sc, lo, hi):
    signals=sc.get('beat_features',{})
    fps=signals.get('fps',4)
    voice=signals.get('voice',[])
    motion=signals.get('motion',[])
    a,b=int(lo*fps),math.ceil(hi*fps)
    vs=voice[a:b]
    ms=motion[a:b]
    win=[m for m in sc.get('creative_moments',[]) if min(hi,m['span'][1])-max(lo,m['span'][0])>.01]
    expr=max([float(m['expression_arousal']) for m in win] or [0])
    hand=any(m.get('has_hand_motion') for m in win)
    energy=.45*min(1,float(np.mean(vs)) if vs else .35)+.30*min(1,expr)+.25*min(1,max(ms or [0])/16)
    return dict(energy=round(energy,3),hand=hand,motion=max(ms or [0]),expression=expr)

def beat(sc, at, lo, hi):
    sig=sc.get('beat_features',{})
    fps=sig.get('fps',4)
    motion=sig.get('motion',[])
    # Nearby local peaks only. A distant gesture must never move a spoken cue.
    candidates=[i for i in range(1,len(motion)-1) if lo<=i/fps<hi
                and abs(i/fps-at)<=.28 and motion[i]>=max(4,motion[i-1],motion[i+1])]
    if not candidates:
        return at,'speech'
    i=max(candidates,key=lambda i:motion[i]/(1+abs(i/fps-at)*3))
    return at+max(-.1,min(.1,(i/fps-at)*.6)),'motion+speech'

def refine(path, at, lo, hi):
    """Validate the coarse gesture against moving pixels in a short native window."""
    import subprocess
    t=max(lo,at-.3)
    try:
        b=subprocess.check_output(['ffmpeg','-v','error','-threads','2','-ss',str(t),'-i',str(path),'-an',
           '-t',str(min(.62,hi-t)),'-vf','fps=30,scale=90:160,format=gray','-f','rawvideo','-'],timeout=12)
        im=np.frombuffer(b,dtype=np.uint8).reshape(-1,160,90).astype(np.float32)
        signals=np.abs(np.diff(im[:,30:121,8:82],axis=0))
        delta=signals.mean(axis=(1,2))
        candidates=[j for j in range(len(delta)) if abs(t+(j+1)/30-at)<.16 and delta[j]>max(1.2,np.median(delta)*1.12)]
        if candidates:
            k=max(candidates,key=lambda j:delta[j]-.13*abs(j+1-(at-t)*30))
            return t+(k+1)/30
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    return None

def arrange(events,scenes,files):
    last=-100
    history=[]
    energies=[]
    for e in events:
        if not e.get('_phrase'):
            continue
        lo,hi=e['start']/30,e['end']/30
        sc=scenes.get(e['take'],{})
        p=profile(sc,lo,hi)
        energies.append(p['energy'])
        e['pulse']=p
    if not energies:return
    median=float(np.median(energies))
    for i,e in enumerate(events):
        if 'pulse' not in e:continue
        p=e['pulse']
        sc=scenes.get(e['take'],{})
        lo,hi=e['start']/30,e['end']/30
        start=e['at']/30
        chars=e['_phrase']
        phrase=''.join(c[0] for c in chars)
        semantic=e.get('intent') or ''
        if not semantic:
            semantic=('contrast' if re.search('但是|居然|结果|没想到|竟然|反而',phrase)
                      else 'demonstrate' if p['hand'] else 'explain')
        p['intent']=semantic
        p['level']='release' if semantic in ('reaction','pause') else ('accent' if p['energy']>median+.05 or semantic in ('contrast','result') else 'flow')
        p['bed']={'release':.24,'accent':.98,'flow':.68}[p['level']]
        p['design']='natural'
        if not isinstance(e.get('anchor',''),str):raise ValueError('anchor 需为字幕短词')
        if e.get('actions') or e.get('layers_json') not in (None,'[]') or e.get('auto_direct') is False:
            p['design']='explicit'
            continue
        anchor=norm(e.get('anchor',''))
        idx=phrase.find(anchor) if anchor else -1
        if idx<0:
            p['note']='unmatched or absent keyword, preserve performance'
            continue
        spoken=chars[idx][1]
        at,source=beat(sc,spoken,lo,hi) if p['hand'] else (spoken,'speech')
        if (p['hand'] or semantic=='product') and e['take'] in files:
            finer=refine(files[e['take']],spoken,lo,hi)
            if finer is not None:
                at,source=finer,'motion30+speech'
        rel=round((at-lo)*30)/30
        p.update(spoken_s=spoken,anchor=anchor,measured=chars[idx][2],source=source,relative_s=round(rel,3))
        if rel<-.1 or rel>hi-lo or start+rel-last<1.55:
            p['note']='outside cut or accent cooldown'
            continue
        a=max(0,round(rel-.10,3))
        b=min(round(hi-lo,3),round(a+min(1.55,.82+.12*len(anchor)),3))
        if b-a<.46:continue
        face=sc.get('person',{}).get('primary_face_box')
        face_bottom=face[1]+face[3] if face else .5
        y=max(.567,min(.635,face_bottom+.045))
        txt=str(e.get('keyword') or e['anchor'])[:10]
        if semantic=='reaction':
            p['note']='hold for original reaction'
            continue
        choices={'contrast':['question','marker','quiet'],'result':['reveal','marker','quiet'],
                 'demonstrate':['detail','marker','quiet'],'explain':['marker','quiet'],
                 'introduce':['reveal','question','quiet'],'product':['marker','question','quiet']}.get(semantic,['quiet'])
        avoid={style for t,style in history[-2:] if start+rel-t<6.0}
        design=next((d for d in choices if d not in avoid and
                     (d!='detail' or (p['hand'] and p['motion']>=4 and face)) and
                     (d!='reveal' or face) and (d=='detail' or face_bottom<.8)), 'quiet')
        if design=='quiet':continue
        layers=[]
        if design=='detail':
            x0,y0,w,h=face
            x,yf=x0+w/2,y0+h/2
            # Retain native geometry. No artificial zoom on an ordinary talking head.
            layers.append(dict(op='focus',a=a,b=b,keys=[[0,x,yf,1,0,1],[.29,x,yf,1.115,0,1],
                         [max(.3,(b-a)*.74),x,yf,1.115,0,1],[b-a,x,yf,1,0,1]]))
        else:
            if design=='reveal':
                layers.append(dict(op='depth',a=a,b=b,bg_blur=17,dim=.67,edge=False))
            size=min({'reveal':107,'question':95,'marker':74}[design],int(855/max(1,len(txt))))
            x=.5
            if face and design in ('marker','question') and len(txt)<=5:
                # Keep the centre clear when a product is held beside the mouth.
                left=(face[0]+face[2]*.5>=.5)
                if semantic=='product':
                    left=face[0]+face[2]*.5<.5
                x=.226 if left else .774
                size=min(size,int(355/max(1,len(txt))))
                y=.51 if design=='marker' else .567
                if design=='marker':
                    x=.175 if left else .825
                    size=min(size,int(265/max(1,len(txt))))
            layers.append(dict(op='type',a=a,b=b,text=txt,size=size,
                color='#FFEDAF' if design=='reveal' else '#FFFDF5',style=design,
                keys=[[0,x,y+.009,1,0,.4],[.145,x,y,1,0,1]]))
        if design=='marker':
            layers[-1]['color']='#32201D'
        if design in ('question','marker') and len(txt)<=8:
            layers[-1]['style']='note' if design=='question' else 'tag'
        if semantic=='contrast' and design=='question':
            # Let the natural hesitation play out. Keep text through the punchline.
            layers[-1]['b']=b=round(hi-lo,3)
        if semantic=='contrast':
            p['bed']=.12
        p.update(design=design,window=[a,b],global_s=round(start+rel,3))
        history.append((start+rel,design))
        last=start+rel
        e['layers']=layers
        e['layers_json']=json.dumps(layers,ensure_ascii=False)

def bed_gain(events, samples, offset):
    xs=[0]; ys=[.65]
    for e in events:
        t=e['at']*1600
        if t<=0:continue
        before=min(8640,(t-xs[-1])//2)
        after=min(9600,(e['end']-e['start'])*600)
        xs.extend([t-before,t+after])
        ys.extend([ys[-1],e.get('pulse',{}).get('bed',.7)])
    return np.interp(np.arange(samples)+offset,xs,ys).astype('float32')
