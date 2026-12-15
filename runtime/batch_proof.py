"""Render review-only copies of a saved, unchanged edit. Never issue final approvals."""
import copy,hashlib,json,os,re,shutil,tempfile,time
from pathlib import Path
import live_media as lm

def sha(f):
    with Path(f).open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()

def snapshot(folder):
    folder=Path(folder).resolve(strict=True)
    file=folder/'session.json'
    if file.resolve().parent!=folder or file.stat().st_size>64*1024*1024:raise ValueError('工程文件异常')
    raw=file.read_bytes()
    d=json.loads(raw)
    if not re.fullmatch('[0-9a-f]{12}',folder.name) or d['key']!=folder.name:raise ValueError('工程编号不一致')
    if not 1<=len(d['seq'])<=500:raise ValueError('空时间轴或过长')
    return d,hashlib.sha256(raw).hexdigest()

def used(d):
    return sorted({c[k] for c in d['seq'] for k in ('source','overlay') if c.get(k)})

def proof(d,out):
    """Offline CLI for trusted local projects. Reuse edit decisions, no source proxy or output cache."""
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    pool=copy.deepcopy(d['pool'])
    refs=used(d)
    for ref in refs:
        m=pool[ref]
        if m['color']['state']=='blocked' or sha(lm.verified(m))!=m['sha256']:raise ValueError('源文件校验失败 '+ref)
        m.pop('proxy',None)
    width=540 if any(pool[k]['color']['state']!='ready' for k in refs) else 1080
    target=(d.get('sound') or {}).get('target')
    if target is not None:target=lm.number(target,-24,-12)
    t=time.perf_counter()
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage=Path(tmp)
        for ref in refs:
            lm.media_color.setup(pool[ref],stage,refresh=True)
            if pool[ref]['sha256']!=d['pool'][ref]['sha256']:raise ValueError('刷新索引时素材变化')
        video,info=lm.render(pool,copy.deepcopy(d['seq']),stage,width,lambda *a:None,lambda *a:None,target,d['ratio'])
        dest=out/('proof-%d.mp4'%width)
        os.replace(stage/video,dest)
    return dict(file=str(dest),width=width,sha256=sha(dest),seconds=round(time.perf_counter()-t,3),speed=info['speed'])

def review(folder,out,rerender=False):
    from types import SimpleNamespace
    import editorial,continuity
    from batch_scan import scan,write
    folder=Path(folder).resolve()
    d,key=snapshot(folder)
    video=d.get('video','')
    if video and ((folder/video).resolve().parent!=folder or not re.fullmatch(r'(?:preview|master)-[\w-]+\.mp4',video)):raise ValueError('不可用的工程视频路径')
    seq=d['seq'];bounds=list(lm.frames_at(seq));frames=bounds[-1][1]
    if not 0<frames<=108000:raise ValueError('时间轴超出检查范围')
    result=dict(project=d['key'],revision=d['version'],session_sha256=key,shots=len(seq),frames=frames,
                ratio=d['ratio'],issues=[],corrections=[],sources=len(used(d)))
    issues=result['issues']
    def flag(rule,level='review',**more):issues.append(dict(rule=rule,level=level,**more))
    for a in used(d):
        m=d['pool'][a]
        try:
            if sha(lm.verified(m))!=m['sha256']:flag('hash_changed','block',source=a)
        except (OSError,ValueError):flag('offline_or_changed','block',source=a)
        if m['color']['state']!='ready':flag('color_'+m['color']['state'],'block',source=a)
    for c,(lo,hi) in zip(seq,bounds):
        if c['start']<0 or c['end']>d['pool'][c['source']]['duration']+.034 or lo>=hi:
            flag('invalid_cut','block',shot=c['id'],start=lo,end=hi)
        if c.get('overlay') and not c.get('loop') and c['overlay_start']+(hi-lo)/30>d['pool'][c['overlay']]['duration']+.034:
            flag('overlay_too_short',shot=c['id'],start=lo,end=hi)
    report=editorial.calculate(SimpleNamespace(**d,folder=folder))
    for item in report['issues']:
        if item['state']=='verified':continue
        flag(item['rule'],'block' if item['state']=='open' and item['priority']=='P0' else 'review',
             **{k:item[k] for k in ('shot','start','end','state','reason')})
    for item in d.get('host_issues',{}).values():
        if item.get('severity')=='red':flag('host_red','block')
    for item in continuity.plan(seq,d['pool'],d['ratio'])[2]:
        flag(item['rule'],start=item['start'],end=item['end'])
    candidate=folder/video
    if not video or not candidate.is_file():flag('missing_render','block')
    else:
        m=scan(candidate)
        result['existing']={k:m[k] for k in ('frames','w','h','fps','black','freeze','audio_tracks')}
        if m['fps']!=30 or m['frames']!=frames:flag('render_length','block')
        if not m['audio_tracks'] and any(d['pool'][c['source']]['audio'] for c in seq):flag('audio_missing','block')
        if m['black']:flag('near_black',seconds=m['black'])
    if rerender and not any(i['rule'] in ('hash_changed','offline_or_changed','color_blocked','invalid_cut') for i in issues):
        built=proof(d,out/'render')
        m=scan(built['file'])
        if m['fps']!=30 or m['frames']!=frames or not m['audio_tracks']:raise ValueError('新审片副本校验失败')
        result['proof']=built
    srt=lm.subtitles(seq)
    if srt and video and not candidate.with_suffix('.srt').is_file() and not any(t['rule'] in ('offline_or_changed','hash_changed','invalid_cut','render_length')for t in issues):
        # Technical sidecar only, regenerated from existing caption cues. Never copy this into a source project.
        dest=out/'review-only.srt';dest.write_text(srt,encoding='utf-8-sig')
        at=0
        for row in lm.srt(dest):
            if not at<=row['start']<row['end']<=frames/30+.001:raise ValueError('字幕时间轴错误')
            at=row['end']
        result['corrections'].append(dict(rule='subtitle_sidecar',file=str(dest),verified=True))
    if sha(folder/'session.json')!=key:raise ValueError('工程在运行中发生变化，结果无效')
    result['state']='blocked' if any(i['level']=='block' for i in issues) else 'review' if issues else 'checked'
    return result

def projects(paths,root,rerender=False):
    from batch_scan import write
    root=Path(root);root.mkdir(parents=True,exist_ok=False)
    rows=[]
    for i,path in enumerate(paths):
        out=root/('%03d'%(i+1));out.mkdir()
        start=time.perf_counter()
        try:r=review(path,out,rerender)
        except Exception as e:r=dict(project=Path(path).name,state='error',error=type(e).__name__+' '+str(e)[:420])
        r['seconds']=round(time.perf_counter()-start,3)
        write(out/'checks.json',r);rows.append(r);write(root/'projects.json',rows)
    return rows

def main():
    import argparse
    from batch_media import folder
    from batch_scan import local
    parser=argparse.ArgumentParser(description='只对可信的本机工程运行。不会修改原时间轴或替代审片确认。')
    parser.add_argument('projects',type=Path,help='包含工程编号子目录的 Projects 目录')
    parser.add_argument('--output',type=Path,default=lm.ROOT/'BatchReports')
    parser.add_argument('--rerender',action='store_true',help='从原片重建审片副本，非发布版本')
    args=parser.parse_args()
    parent=local(args.projects)
    paths=sorted(d for d in parent.iterdir() if re.fullmatch('[a-f0-9]{12}',d.name) and d.is_dir() and d.resolve().parent==parent)
    if not 1<=len(paths)<=100:parser.error('一次处理 1–100 个受信任的工程')
    out=folder(args.output)/'edits'
    result=projects(paths,out,args.rerender)
    print(out/'projects.json')
    for row in result:print(row['project'],row['state'],row.get('error',''))
    if any(r['state']=='error' for r in result):raise SystemExit(2)

if __name__=='__main__':main()
