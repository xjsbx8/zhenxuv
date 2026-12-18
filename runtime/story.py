"""Narration-first storyboard, local evidence matching and checked draft handoff."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import math
import re
import unicodedata
import uuid

import catalog
import director_access as access
import library_memory as memory
import live_media as lm
import screen_index


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def frame(sec):
    return (round(sec*10000)*30+5000)//10000


def cues(path, duration):
    rows=lm.srt(path)
    raw=path.read_text('utf-8-sig')
    if len(rows)!=raw.count('-->') or len(rows)>500:
        raise ValueError('字幕有未解析时间码或超过 500 条，请检查分段')
    stamps=re.findall(r'(?m)^([^\n]*?-->[^\n]*)',raw)
    stamp=r'(?:\d+:)?[0-5]?\d:[0-5]\d[.,]\d{1,3}'
    if any(not re.fullmatch(r'\s*'+stamp+r'\s*-->\s*'+stamp+r'(?:\s+.*)?',s) for s in stamps):
        raise ValueError('请检查字幕时间格式')
    previous=0
    for i,row in enumerate(rows):
        row['text']=' '.join(row['text'].split())
        start,end=row['start'],row['end']
        if not row['text'].strip() or start<previous or end<=start or end>duration+.04:
            raise ValueError(f'第 {i+1} 条字幕为空、重叠、倒序或超出配音')
        previous=end
        # Extend picture, never the spoken caption, over head/tail and pauses.
        left=start if i else 0
        right=rows[i+1]['start'] if i+1<len(rows) else duration
        frames=frame(right)-frame(left)
        window=[frame(start)-frame(left),min(frame(end),frame(right))-frame(left)]
        if right-left<.08 or frames<3 or window[1]<=window[0] or not left<=start<right:
            raise ValueError(f'第 {i+1} 条时间不足，请合并短句')
        row.update(cue=i+1,left=left,right=right,frames=frames,window=window)
    return rows


def compact(text):
    text=unicodedata.normalize('NFKC',text).casefold()
    return ''.join(ch for ch in text if ch.isalnum())


def terms(text):
    text=unicodedata.normalize('NFKC',text).casefold()
    text=re.sub(r'\bs\s+r\s+t\b','srt',text)
    words=set(re.findall('[a-z0-9]{2,}',text))-set('this that into it is then here the for my with and to we in file your of on you click select open how get'.split())
    if re.search(r'\bsubtitle file\b|字幕文件|\.(?:srt|vtt)\b',text):words.add('字幕文件')
    if re.search(r'\b(?:srt|vtt)\b|subtit[li]es?',text):words.add('字幕')
    for span in re.findall('[一-鿿]+',text):
        words.update(span[i:i+2] for i in range(len(span)-1))
    return words-set('我们 大家 这个 这里 那个 看到 点击 然后 进入 一下 就是 接着 可以 现在 一个 打开 界面 选择'.split())


def screen_ranges(p,key):
    m=p.pool[key]
    if not m['w']:raise ValueError('选择的录屏没有画面')
    hits=defaultdict(list)
    for start in range(0,math.ceil(m['duration']),300):
        if m['duration']-start<.05:break
        scan=screen_index.scan(p,key,dict(start=start,end=min(start+300,m['duration']),interval=.5))
        for item in scan['hits']:hits[item['time']].append(item['text'])
    ranges=[]
    for at,texts in sorted(hits.items()):
        text=' '.join(texts)
        if not compact(text) or re.search(r'加载中|请稍候|请稍等|\bloading\b|please wait',text,re.I):continue
        end=min(at+.5,m['duration'])
        if ranges and at<=ranges[-1]['end']+.01 and compact(text)==compact(ranges[-1]['text']):
            ranges[-1]['end']=end
        else:
            ranges.append(dict(start=at,end=end,text=text))
    for i,x in enumerate(ranges):
        x.update(id=f'{key}.{i+1}',source=key,sha=m['sha256'],kind='screen',quality=65)
    return ranges


def library(p,a):
    with catalog.database(a['library']) as (db,_):
        memory.ensure(db)
        rows=catalog.rows(db)
        catalog.speech(db,rows)
        # Only use already authorized evidence. Never trigger ASR or model downloads.
        import types
        catalog.auxiliary(types.SimpleNamespace(STORE=p),db,rows,{}, {})
        memory.attach(db,rows,exclude_project=p.key)
    out=[]
    for row in rows:
        tag=row['labels']
        if row['protection'] in ('original','check_mask') or row.get('duplicate'):continue
        if not memory.filter_clip(row,a):continue
        if a.get('product') or a.get('variant'):
            if not tag.get('verified'):continue
            if any(catalog.norm(tag.get(k,''))!=catalog.norm(a[k]) for k in ('product','variant') if a.get(k)):continue
        if row['sha']==p.pool[a['source']]['sha256']:continue
        if any(m.get('masked',{}).get('original',{}).get('sha256')==row['sha'] for m in p.pool.values() if m.get('masked')):continue
        catalog.enrich(row)
        start=tag.get('start',row['start'])
        end=tag.get('end',row['end'])
        if not row['start']<=start<end<=row['end']:continue
        out.append(dict(id=row['id'],sha=row['sha'],path=row['path'],kind='library',
                        start=start,end=end,text=row['text'],quality=row['quality'],
                        verified=bool(tag.get('verified')),version=row['version'],
                        used=row['memory']['projects'],favorite=row['memory']['mark']=='favorite'))
    return out


def collect(p,a):
    items=library(p,a) if a.get('library') else []
    for key in dict.fromkeys(a.get('screens',[])):
        if key==a['source']:raise ValueError('配音和候选录屏不能是同一个素材')
        m=p.pool[key]
        if a.get('masked_only'):
            coverage=(m.get('masked') or {}).get('coverage',{})
            if not coverage.get('protected_frames') or coverage.get('uncertain'):continue
        items.extend(screen_ranges(p,key))
    for i,photo in enumerate(a.get('photos',[])):
        if a.get('masked_only'):raise ValueError('图片没有打码记录，不能用于 masked_only')
        path=lm.media(photo['file'],{'.png','.jpg','.jpeg','.webp'})
        items.append(dict(id=f'P{i+1}',kind='photo',path=str(path),sha=catalog.hashfile(path),
                          text=photo['description'],start=0,end=14400,quality=60))
    excluded=set(a.get('exclude',[]))
    return [x for x in items if x['id'] not in excluded]


def choose(rows,items,hints):
    # Inverse frequency favors the specific operation over common app chrome.
    frequencies=Counter()
    index=defaultdict(list)
    for item in items:
        for word in terms(item['text']):
            frequencies[word]+=1
            index[word].append(item)
    for cue in rows:
        query=hints.get(cue['cue'],cue['text'])
        words=terms(query)
        scores=[]
        pool={v['id']:v for word in words for v in index[word]}
        for x in pool.values():
            if frame(x['end'])-frame(x['start'])<cue['frames']:continue
            if re.search('失败|未成功|未完成|failed|error',x['text'],re.I) and not re.search('失败|未成功|未完成|failed|error',query,re.I):continue
            match=words.intersection(terms(x['text']))
            if not match:continue
            score=sum(1+math.log((len(items)+1)/(frequencies[t]+1)) for t in match)
            score+=.25*x['quality']/100+.2*x.get('favorite',False)-min(.3,.04*x.get('used',0))
            scores.append((round(score,4),x,sorted(match)))
        cue['options']=sorted(scores,key=lambda v:(-v[0],v[1]['id']))[:16]
    # Retain alternatives so an early broad match cannot starve a later exact match.
    states=[(0,{},[])]
    for cue in rows:
        nxt=[]
        for score,last,path in states:
            nxt.append((score-100,last,path+[None]))
            for gain,x,match in cue['options']:
                if x['sha'] in last and last[x['sha']]>frame(x['start']):continue
                if frame(x['start'])+cue['frames']>frame(x['end']):continue
                used=last.copy()
                used[x['sha']]=frame(x['end'])
                nxt.append((score+gain,used,path+[(x,match)]))
        states=sorted(nxt,key=lambda v:-v[0])[:48]
    best=states[0][2]
    for cue,pick in zip(rows,best):
        options=cue.pop('options')
        cue['query']=hints.get(cue['cue'],cue['text'])
        cue['review_at']=round((frame(cue['left'])+sum(cue['window'])/2)/30,4)
        if not pick:
            cue['missing']='无可用匹配，检查时长、重复、顺序及关键词'
            continue
        x,match=pick
        cue.update(clip=x['id'],kind=x['kind'],at=x['start'],match=match,
                   review_required=True,alternatives=[y['id'] for _,y,_ in options if y!=x][:3])
    return rows


def validate_assets(p,story,env):
    a=story['options']
    narration=p.pool[a['source']]
    if catalog.hashfile(lm.verified(narration))!=story['voice_hash'] or narration['sha256']!=story['voice_hash']:
        raise ValueError('配音已改变，请重新规划')
    sub=lm.media(story['srt'],{'.srt','.vtt'})
    if catalog.hashfile(sub)!=story['sub_hash']:raise ValueError('字幕已改变，请重新规划')
    selected=story['selected']
    if 'fusion' in story:
        import rhythm
        data=story['fusion']
        if data['profile'] and rhythm.brief(env,data['profile']['profile'])!=data['profile']:
            raise ValueError('参考片档案变化，请重新规划')
        if (getattr(p,'_fast',None) or {}).get('plan')!=data['plan']:raise ValueError('需重新准备素材')
        current={k:dict(kind='screen',source=v['source'],sha=p.pool[v['source']]['sha256']) for k,v in selected.items()}
    else:current={x['id']:x for x in collect(p,a)}
    checked=set()
    for ident,x in selected.items():
        if current.get(ident)!=x:raise ValueError('候选被排除、更新或离线，请重新规划 '+ident)
        path=x.get('path') or str(lm.verified(p.pool[x['source']]))
        if path not in checked:
            if catalog.hashfile(Path(path))!=x['sha']:raise ValueError('画面源文件已改变 '+ident)
            checked.add(path)


def plan(p,a):
    base=fingerprint([p.key,p.version,p.ratio,p.seq])
    if p.seq:
        token,old=getattr(p,'_story_plan',(None,None))
        if not old or token!=a.get('plan') or old['session']!=access.require(p)['session'] or base!=old.get('timeline',old.get('base')):
            raise ValueError('请在空时间轴工程规划，修订当前预览需传入原 plan')
    if a['source'] not in p.pool or any(k not in p.pool for k in a.get('screens',[])):
        raise ValueError('素材编号不存在，先核对 frame_open 返回的素材')
    m=p.pool[a['source']]
    if not m['audio']:raise ValueError('指定的素材没有配音')
    if a.get('library') and getattr(p,'library_link',None) and p.library_link['name']!=a['library']:
        raise ValueError('工程已绑定其他素材库，请先核对工程和素材库名称')
    sub=lm.media(a.get('srt') or m.get('srt') or '',{'.srt','.vtt'})
    if (a.get('product') or a.get('variant')) and (not a.get('library') or a.get('photos') or a.get('screens')):
        raise ValueError('指定商品时仅使用已核对商品信息的素材库')
    if a.get('unused') and (a.get('screens') or a.get('photos')):raise ValueError('未用筛选仅适用于素材库')
    sub_hash=catalog.hashfile(sub)
    rows=cues(sub,m['duration'])
    hints={}
    for entry in a.get('hints',[]):
        i=entry['cue']
        if not 1<=i<=len(rows) or i in hints or not entry['query'].strip():raise ValueError('画面提示需对应唯一的有效字幕序号')
        hints[i]=entry['query'][:180]
    items=collect(p,a)
    if not any(a.get(k) for k in ('library','screens','photos')):raise ValueError('请提供素材库、录屏或图片')
    choose(rows,items,hints)
    chosen={v['clip'] for v in rows if 'clip' in v}
    missing=[v['cue'] for v in rows if 'missing' in v]
    story=dict(base=base,options=a,project=p.key,revision=p.version,ratio=p.ratio,session=access.require(p)['session'],
               voice_hash=m['sha256'],srt=str(sub),sub_hash=sub_hash,rows=rows,
               selected={x['id']:x for x in items if x['id'] in chosen})
    token=fingerprint(story)
    p._story_plan=(token,story)
    return dict(project=p.key,revision=p.version,plan=token,seconds=m['duration'],frames=frame(m['duration']),
                rows=rows,missing=missing,selected={k:dict(file=Path(v.get('path','')).name or v.get('source'),start=v['start'],
                    verified=v.get('verified',False)) for k,v in story['selected'].items()},
                next='补齐素材或用 hints 指定画面含义后重新 plan' if missing else 'preview 后查看实际画面和字幕再决定是否生成草稿')


def photo_clip(p,x,frames):
    # A generated silent plate never replaces or modifies the supplied image.
    path=p.folder/('photo-'+uuid.uuid4().hex+'.mp4')
    lm.ff('-protocol_whitelist','file','-format_whitelist','image2','-f','image2','-pattern_type','none','-loop',1,'-framerate',30,'-i',x['path'],'-an','-frames:v',frames,
          '-vf','scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv,format=yuv420p',
          '-color_primaries','bt709','-colorspace','bt709','-color_trc','bt709','-color_range','tv',
          '-c:v','libx264','-preset','veryfast','-crf',15,path)
    return str(path)


def assemble(p,story):
    seq=[]
    a=story['options']
    sources={}
    for cue in story['rows']:
        x=story['selected'][cue['clip']]
        if x['kind']=='screen':key=x['source']
        else:
            path=x['path'] if x['kind']=='library' else photo_clip(p,x,cue['frames'])
            if path not in sources:sources[path]=p.add([path])[0]
            key=sources[path]
            if x['kind']=='library' and p.pool[key]['sha256']!=x['sha']:raise ValueError('导入的素材版本不符')
        offset=cue['at']
        if cue.get('rate',1)<1:
            from fusion import conform
            key=conform(p,key,cue)
            offset=0
        c=dict(source=a['source'],start=cue['left'],end=cue['right'],overlay=key,overlay_start=offset,
               layout='cover',fit='auto',volume=1,motion=dict(enabled=False))
        if a.get('captions',True):c.update(story_line=True,caption=cue['text'],caption_window=cue['window'])
        seq.append(c)
    p.commit(seq,'按原始配音与字幕编排画面')


def check(p,story):
    seq=p.seq
    if len(seq)!=len(story['rows']):raise ValueError('镜头数发生变化')
    for c,row,(lo,hi) in zip(seq,story['rows'],lm.frames_at(seq)):
        if (lo,hi)!=(frame(row['left']),frame(row['right'])) or c['source']!=story['options']['source']:
            raise ValueError('声音或切点已偏离原始时间轴')
        if story['options'].get('captions',True) and list(lm.cues(c,hi-lo))!=[(*row['window'],row['text'])]:
            raise ValueError('字幕内容或时间偏移')
    return fingerprint([p.key,p.version,p.ratio,seq])


def command(env,a):
    p=env.STORE
    access.require(p)
    action=a['action']
    if action not in ('plan','preview','draft'):raise ValueError('无效分镜操作')
    if action=='plan':
        if not a.get('source'):raise ValueError('请提供配音素材编号 source')
        return plan(p,a)
    token,story=getattr(p,'_story_plan',(None,None))
    if not story or token!=a.get('plan') or story['session']!=access.require(p)['session'] or p.ratio!=story['ratio']:
        raise ValueError('分镜或授权已改变，请重新规划')
    if any('missing' in row for row in story['rows']):raise ValueError('仍有缺镜，不能交付')
    validate_assets(p,story,env)
    if action=='preview':
        if 'timeline' not in story:
            if fingerprint([p.key,p.version,p.ratio,p.seq])!=story['base']:raise ValueError('工程已变化，请重新规划')
            assemble(p,story)
            story['timeline']=check(p,story)
        if check(p,story)!=story['timeline']:raise ValueError('时间轴已改变')
        result=p.preview(width=1080 if 'fusion' in story and a.get('quality')=='master' else 540)
        story['blocked']=bool(result['continuity']['blocked'] or result['editorial']['blocked'])
        story['preview']=catalog.hashfile(Path(result['file']))
        return dict(project=p.key,plan=token,revision=p.version,preview=result['file'],seconds=result['seconds'],
                    blocked=result['continuity']['blocked'] or result['editorial']['blocked'],
                    review=story['preview'],next='用 frame_review 核对全部镜头。确认画面与口播一致后提交 review 和 seen。')
    if story.get('fusion') and story.get('blocked'):raise ValueError('预览存在阻断问题，请重新规划')
    if not story.get('preview') or a.get('review')!=story['preview'] or a.get('revision')!=p.version or check(p,story)!=story['timeline']:
        raise ValueError('需要核对当前分镜预览与版本')
    if sorted(a.get('seen',[]))!=list(range(1,len(story['rows'])+1)):
        raise ValueError('须逐镜核对口播和画面并列出已审的字幕序号')
    if not p.video or catalog.hashfile(p.folder/p.video)!=story['preview']:raise ValueError('审片文件已更新')
    for m in {x['overlay'] for x in p.seq}:
        if catalog.hashfile(lm.verified(p.pool[m]))!=p.pool[m]['sha256']:raise ValueError('工程画面文件变化')
    result=env.execute('frame_draft',dict(mode='editable',engine='compat'))
    manifest=dict(project=p.key,plan=token,voice=story['voice_hash'],subtitles=story['sub_hash'],
                  timeline=story['timeline'],review=story['preview'],shots=[
                      dict(row,sha256=story['selected'][row['clip']]['sha']) for row in story['rows']])
    if 'fusion' in story:manifest['fusion']=story['fusion']
    dest=Path(result['path'])/'zhenxuv-story.json'
    dest.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf8')
    return dict(result,manifest=str(dest))


def install(env):
    s,b,i=env.S,env.B,env.I
    env.tool('story','User Skill required. In a new project import narration and optional screen videos. plan with source, absolute srt (or source transcription), library and/or screens IDs (local OCR) and/or photos with descriptions. Optional hints override visual search only. exclude rejects candidate IDs. Inspect gaps. preview with plan. To revise preview repeat plan with previous plan ID and new inputs. Inspect rendered shots via frame_review. draft with plan, revision, review digest and seen cue numbers after semantic review only. No client install.',
        dict(action=env.enum('plan','preview','draft'),source=s,srt=s,library=s,screens=env.array_of(s),exclude=env.array_of(s),
             photos=env.array_of(env.obj(dict(file=s,description=s),['file','description'])),
             hints=env.array_of(env.obj(dict(cue=i,query=s),['cue','query'])),
             product=s,variant=s,masked_only=b,unused=b,captions=b,plan=s,revision=i,review=s,seen=env.array_of(i)),['action'])
