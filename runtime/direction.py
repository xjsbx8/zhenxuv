"""Evidence-driven cut suggestions. The host supplies visible meaning, never inferred from filenames."""
import base64,math,re,statistics
from collections import Counter
import meaning
import screen_clean as clean
import media_color
from live_media import RESTRICT,ff,label,frames_at

GUIDE="""For speech with recordings or product inserts, use smart=true on frame_direct. Split timed narration into one action per cue. Supported screen steps omit detected blank or loading ranges automatically. Never force a match on uncertain or negative speech. Pass screens for UI and broll for other visual evidence, never put one asset in both. Apply requested masks first. The host inspects the actual strips left to right. Each strip is one candidate, not proof of product claims. For each relevant shot offer up to six takes=[{moment:'K01',phase:'middle',word:'查询',visible:'搜索框出现查询词',confidence:3}]. For unmatched screen demonstrations, inspect clean screen strips. Choose phase=throughout ONLY for a sustained result clearly visible across all three frames, confidence=3, never for a click. For other shots phase is before/middle/after, word is an exact spoken phrase; confidence 3 clear, 2 plausible, 1 uncertain. Do not invent observations or match by filename. If none fit, keep speech. Optional mood=calm|tense|lift|neutral. Smart cuts keep a video presenter visible alongside the demo. For presenter with a horizontal screen, use pip and motion.speaker_top=true. Reserve cover for deliberate full-screen detail or audio-only sources. Spoken captions use one timed line at a time. Manual overlay+at, use_step or a fixed layout overrides smart framing. Set use_direction=false to opt out per shot. Only if the user requested music and supplied a soundtrack, pass music=<audio-only asset ID> on frame_apply. Never choose narration as music."""

GUIDE=meaning.GUIDE+' '+GUIDE

def windows(frames,diff,fps,length):
    """Rank distinct readable intervals from the same grayscale pass used for scene changes."""
    if len(frames)<3:return []
    mid=statistics.median(diff)
    cuts=[0]+[i+1 for i,x in enumerate(diff) if x>max(28,mid*5)]+[len(frames)]
    out=[]
    for lo,hi in zip(cuts,cuts[1:]):
        if hi-lo<3:continue
        for i in range(lo+1,hi-1,max(1,round(fps*.55))):
            f=frames[i]
            light=sum(f)/len(f)
            if light<12 or light>248 or max(f)-min(f)<22:continue
            detail=sum(abs(x-y) for j,(x,y) in enumerate(zip(f,f[1:])) if j%32!=31)/558
            activity=(diff[i-1]+diff[i])*.5
            room=min(i-lo,hi-1-i)/fps
            score=.36*min(1,detail/10)+.23*min(1,room/1.4)+.21*(1-min(1,activity/35))+.2*(1-abs(light-126)/130)
            out.append((score,i,f,lo,hi,activity))
    picked=[]
    for score,i,f,lo,hi,activity in sorted(out,reverse=True):
        if any(abs(i-j)/fps<1.6 or sum(abs(a-b) for a,b in zip(f,g))/576<4 for j,g,_ in picked):continue
        start=lo/fps;end=min(length,hi/fps)
        t=i/fps;span=min(.55,t-start-.04,end-t-.08)
        if span<.12:continue
        picked.append((i,f,dict(start=round(start,4),end=round(end,4),quality=round(score,3),
                               change=round(activity,2),times=[round(x*30)/30 for x in (t-span,t,t+span)])))
        if len(picked)>=8:break
    return [v for _,_,v in picked]

def strip(p,card):
    m=p.pool[card['source']]
    src=media_color.preview_file(m,p.folder)
    ns=[round(t*30) for t in card['times']]
    if ns[-1]>=m['proxy']['frames']:raise ValueError('画面证据超出源片')
    vf="select='"+'+'.join(f'eq(n,{n-ns[0]})' for n in ns)+"',scale=320:288:force_original_aspect_ratio=decrease,pad=320:288:(ow-iw)/2:(oh-ih)/2:black,tile=3x1"
    buf=ff(*RESTRICT,'-threads',2,'-ss',ns[0]/30,'-i',src,'-frames:v',1,'-vf',vf,'-threads',1,
           '-q:v',3,'-c:v','mjpeg','-f','image2pipe','pipe:1')
    if not buf:raise ValueError('连续画面提取失败')
    return dict(type='image',mimeType='image/jpeg',data=base64.b64encode(buf).decode('ascii'))

def cues(p,b,a):
    refs=list(a.get('broll',[]))
    windows={}
    if any(u.get('step',{}).get('status')!='supported' or u.get('meaning',{}).get('phase')=='result' for u in b['cues']):
        for row in b.get('step_scans',[]):
            windows[row['source']]=row['scan'].get('windows',[])
            if windows[row['source']]:refs.append(row['source'])
    cards=[]
    budget=b['frames']
    preserve=min(budget,sum('event' in u.get('step',{}) and u.get('meaning',{}).get('phase')!='result' for u in b['cues']))
    for i in range(8):
        for ref in refs:
            choices=windows.get(ref) or b['assets'][ref].get('visual',{}).get('windows',[])
            if i<len(choices) and len(cards)<max(0,budget-max(preserve,1)):
                cards.append(dict(choices[i],source=ref,id=f'K{len(cards)+1:02}'))
    if cards:
        samples=b.get('samples',[])[:budget-len(cards)]
        b['samples']=samples
    for v in b['assets'].values():v.get('visual',{}).pop('windows',None)
    b['direction']=dict(moments=cards,keys={k:m['media_key'] for k,m in p.pool.items()},
                        missing=[k for k in refs if not any(r['source']==k for r in cards)],
                        policy='No matching evidence means presenter. Review uncertain steps and unmatched visuals.')
    m=p.pool[b['main']]
    levels=m.get('voice_levels',[])
    rates=[]
    for u in b['cues']:
        d=u['end']-u['start']
        pace=len(re.findall(r'[一-鿿]|[A-Za-z0-9]+',u['text']))/d
        db=[r[0] for r in levels[int(u['start']*10):math.ceil(u['end']*10)] if r[0]>-52]
        u['delivery_hint']=dict(units_per_second=round(pace,2),active_db=round(statistics.median(db),1) if db else None)
        if pace:rates.append(pace)
    typical=statistics.median(rates) if rates else 0
    for u in b['cues']:
        hint=u['delivery_hint'];flags=u.get('signals',[])
        hint['mood']='tense' if 'pain' in flags else 'lift' if 'result' in flags else 'calm' if 'condition' in flags else 'neutral'
        hint['fast']=hint['units_per_second']>max(3,typical*1.22)
        hint['picture']='step' if u.get('step',{}).get('status')=='supported' else 'check_inserts' if cards else 'presenter'

def norm(s):return ''.join(x for x in s.casefold() if x.isalnum())
def point(u,word):
    w=norm(word);line=norm(u['text'])
    if not w or w not in line:raise ValueError(u['id']+' 画面锚点必须来自原口播')
    chars='';times=[]
    for a,b,t,*_ in u.get('words',[]):
        chars+=norm(t);times+=[(a+b)/2]*len(norm(t))
    if line.count(w)!=1:return None,'ambiguous'
    if chars.count(w)==1:
        i=chars.index(w)
        return (times[i]+times[i+len(w)-1])/2,'word'
    return u['start']+(u['end']-u['start'])*(line.index(w)+len(w)/2)/len(line),'estimated'

def pick(u,c,takes,cards,last,has_host=True):
    d=c['end']-c['start'];choices=[];issues=[]
    if len(takes)>6:raise ValueError('每句最多提供六组候选画面')
    for take in takes:
        k=take['moment']
        if k not in cards or not 1<=take['confidence']<=3 or not label(take['visible'],90):
            raise ValueError('画面证据编号、可信度或可见内容无效')
        card=cards[k];ref=card['source']
        stamp,basis=point(u,take['word'])
        if stamp is None or not c['start']<=stamp<c['end'] or take['confidence']<2:
            issues.append('关键词不唯一、已裁掉或画面不确定');continue
        if take['phase']=='throughout':
            if not card.get('screen') or take['confidence']!=3:
                issues.append('仅允许确认持续可见的录屏结果');continue
            lo=round(max(card['start'],last.get(ref,0))*30)
            hi=round(card['end']*30);frames=round(d*30)
            start=max(lo,min(hi-frames,round(card['times'][1]*30)-round((stamp-c['start'])*30)))
            stop=min(hi,start+frames)
            gap=frames-(stop-start)
            # For a short sustained result, stay on the presenter until the
            # spoken anchor approaches, instead of looping or revealing a wait.
            intro=min(gap,max(0,round((stamp-c['start']-.55)*30)),round(frames*.55),225) if has_host else 0
            if gap-intro>min(24,.25*frames) or stop-start<18:
                issues.append('画面不足，保留口播');continue
            anchor=round((stamp-c['start'])*30)
            if anchor-intro>=stop-start or anchor<intro:
                issues.append('关键词落在停帧区间');continue
            choices.append(dict(source=ref,at=start/30,event=(start+anchor-intro)/30,word=take['word'],
                timing=basis,error=round(anchor/30-(stamp-c['start']),4),moment=k,
                visible=label(take['visible'],90),score=1.14+card['quality']*.32,runs=[[start,stop]],sustained=True,intro=intro))
            continue
        moment=card['times'][('before','middle','after').index(take['phase'])]
        offset=stamp-c['start']
        lo=max(card['start'],last.get(ref,0));hi=card['end']-d
        if lo>hi:issues.append('可用画面不足或会重复已用片段');continue
        at=round(max(lo,min(hi,moment-offset)),4)
        err=moment-at-offset
        if abs(err)>.32 or moment<at or moment>=at+d-.06:
            issues.append('关键词与画面无法对齐');continue
        score=take['confidence']*.38+card['quality']*.32-abs(err)*.65
        choices.append(dict(source=ref,at=at,event=moment,word=take['word'],timing=basis,
            error=round(err,4),moment=k,visible=label(take['visible'],90),score=round(score,4)))
    choices.sort(key=lambda v:-v['score'])
    if len(choices)>1 and choices[0].get('sustained') and choices[0]['score']-choices[1]['score']<.035:
        return None,['多个持续结果无法区分，保留口播']
    return next(iter(choices),None),issues

class Planner:
    def __init__(self,p,b,observations=()):
        self.states,self.blocked=meaning.catalog(b,observations)
        self.b=b;self.p=p;self.last={};self.prev=None
        cfg=b.get('direction',{})
        self.cards={v['id']:v for v in cfg.get('moments',[])}
        if any(ref not in p.pool or p.pool[ref]['media_key']!=key for ref,key in cfg.get('keys',{}).items()):
            raise ValueError('取证后素材或遮挡状态已改变，请重新编导')
    def resolve(self,u,c,s):
        if 'direction' not in self.b:
            if s.get('takes') or s.get('use_direction'):raise ValueError('请用 smart=true 重新取证')
            return s,None
        active=s.get('use_direction',True)
        manual=any(k in s for k in ('layout','overlay','at','attention','use_step'))
        if s.get('takes') and (manual or not active):raise ValueError('候选画面不能与手工构图同时使用')
        hint=u['delivery_hint'];mood=s.get('mood',hint['mood'])
        if not active or manual:return s,dict(kind='manual',mood=mood)
        d=c['end']-c['start'];step=u.get('step',{})
        has_host=bool(self.p.pool[self.b['main']]['w'])
        result=dict(s);decision=dict(kind='presenter',mood=mood)
        reason='保留讲述者，缺少可核对的画面'
        chosen=None;guard=''
        if u.get('meaning') and (not s.get('takes') or u['meaning']['phase']=='negative'):
            chosen,guard=meaning.recommend(u,c,self.states,self.blocked,self.last,has_host)
        if step.get('status') in ('review','conflict'):reason='录屏匹配不唯一或证据不足，保留口播复核'
        if step.get('conflict')=='negative_or_failed_action':reason='口播包含否定或操作失败，避免展示成功结果'
        elif d<.72:reason='语句过短，避免闪切'
        elif s.get('role') in ('reaction','interaction') and self.p.pool[self.b['main']]['w']:
            reason='保留现场反应或提问'
        elif guard:reason=guard
        elif chosen:
            result.update(overlay=chosen['source'],at=chosen['at'],layout='pip' if has_host else 'cover')
            decision.update(kind='insert',**chosen);reason=chosen['visible']
        elif step.get('status')=='supported' and not s.get('takes'):
            at=step['at']+c['start']-u['start']
            if step.get('runs'):
                runs=clean.trim(step,u,c)
                at=runs[0][0]/30 if runs else -1
            if (at+.001>=self.last.get(step['source'],0) and 0<=clean.offset(step,u,c)<d-.08
                    and abs(step['error'])<=.32):
                result.update(use_step=True,layout='pip' if has_host else 'cover')
                decision.update(kind='step',source=step['source'],event=step['event'],timing=step['timing'],error=step['error'])
                reason='录屏中的界面变化与讲解对齐'
            else:reason='录屏会回放、操作被裁掉或偏差较大，保留口播复核'
        elif s.get('takes'):
            chosen,issues=pick(u,c,s['takes'],self.cards,self.last,has_host)
            if chosen:
                result.update(overlay=chosen['source'],at=chosen['at'],layout='pip' if has_host else 'cover')
                decision.update(kind='insert',**chosen);reason=chosen['visible']
            else:reason=issues[0]
        if decision['kind']=='presenter' and not self.p.pool[self.b['main']]['w']:
            raise ValueError(u['id']+' 主轨只有音频，缺少可用画面，请指定已核对的配图或信息卡')
        if decision['kind']=='presenter':result['layout']='solo'
        ref=decision.get('source')
        entering=ref!=self.prev
        # Keep the camera still through continuous exposition. Never crop a UI button for effect.
        span={'calm':.46,'neutral':.32,'lift':.24,'tense':.18}[mood]
        if hint['fast']:span*=.75
        transition=round(min(span,d*.25),3) if entering and d>=.72 else 0
        style=dict(transition=transition,scale=1,curve='smooth')
        if ref:
            if has_host:
                media=self.p.pool[ref]
                style['speaker_top']=True
                if self.b['ratio']=='9:16' and media['w']/media['h']>=1.45:
                    result['corner']='tl'
                elif decision['kind']=='step':
                    result['corner']=('b' if step.get('y',.5)<.5 else 't')+('r' if step.get('x',.5)<.5 else 'l')
            at=step['at']+c['start']-u['start'] if decision['kind']=='step' else result['at']
            offset=clean.offset(step,u,c) if decision['kind']=='step' else decision['event']-at+decision.get('intro',0)/30
            style.update(screen_lead=0,transition=round(min(transition,max(0,offset-.12)),3))
            if (not self.prev and self.p.pool[self.b['main']]['w'] and offset>=1.35):
                style['stage_delay']=round(min(8,d*.68,offset-.72),3)
        else:style['screen_tail']=.10 if self.prev else 0
        result['motion']={**style,**s.get('motion',{})}
        if decision.get('runs'):
            if result['motion'].get('enabled') is False:raise ValueError('自动避开加载需要保留运镜渲染')
            result['motion']['_screen_runs']=decision['runs']
            if decision.get('intro'):
                result['motion'].update(_screen_intro=decision['intro'],stage_delay=decision['intro']/30)
        decision.update(reason=reason,fast=hint['fast'])
        return result,decision
    def record(self,c):
        self.prev=c.get('overlay')
        if self.prev:
            runs=c.get('motion',{}).get('_screen_runs')
            stop=runs[-1][1]/30 if runs else c['overlay_start']+c['end']-c['start']
            self.last[self.prev]=max(self.last.get(self.prev,0),stop)

def verify(board,seq):
    for row,c,(a,b) in zip(board['shots'],seq,frames_at(seq)):
        info=row.get('direction',{})
        if info.get('kind') not in ('step','insert'):continue
        offset=info['event']-c['overlay_start']
        runs=c.get('motion',{}).get('_screen_runs')
        if runs:
            n=round(info['event']*30);elapsed=c['motion'].get('_screen_intro',0)
            for first,last in runs:
                if first<=n<last:break
                elapsed+=last-first
            else:raise ValueError('录屏跳剪移除了步骤')
            offset=(elapsed+n-first)/30
            info.update(source_ranges=runs,held_frames=max(0,b-a-sum(y-x for x,y in runs)-info.get('intro',0)))
        if info['source']!=c['overlay'] or not 0<=offset<(b-a)/30:raise ValueError('构图或裁切丢失了画面证据')
        if c.get('motion',{}).get('stage_delay',0)>offset:raise ValueError('延迟入场遮住了画面证据')
        info['output_time']=round(a/30+offset,4)
    if any('direction' in row for row in board['shots']):
        board['story']['direction']=dict(counts=dict(Counter(row['direction']['kind'] for row in board['shots'])),
            shots=[dict(cue=row['cue'],**row['direction']) for row in board['shots']])

