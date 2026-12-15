"""zhenxuv local technical batch. No publishing, automatic approval, source edits or creative decisions."""
import argparse,collections,datetime,json,os,time,uuid
from pathlib import Path
import batch_scan as bs
import batch_fix as fix
import live_media as lm

def diagnose(m,target):
    flags=[]
    def flag(code,why,**extra):flags.append(dict(code=code,why=why,**extra))
    if m['declared_frames'] and m['frames']!=m['declared_frames']:flag('length','声明帧数与解码结果不同')
    if m['black']:flag('black','近黑画面，核对是否为有意转场',ranges=m['black'])
    if m['freeze']:flag('freeze','画面变化很小，检查是否为落版、静态展示或等待',ranges=m['freeze'])
    if not m['audio_tracks']:flag('no_audio','无音轨，作为空镜或配音素材单独归类')
    else:
        if m.get('lufs') is None:flag('quiet','音轨过轻或全程静音，请确认用途')
        elif m['lufs']<target-8:flag('low','低于本批参考值超过 8 LU，保留底噪与环境声原状')
        if m['silence'] and m.get('lufs') is not None:flag('silence','音轨静音片段',ranges=m['silence'])
        if m['audio_tracks']>1:flag('multi_audio','多音轨，仅测第一轨')
        if not m['audio_duration']:flag('unknown_sync','音轨时长不明')
        elif abs(m['audio_duration']-m['duration'])>.12 or abs(m['audio_start']-m['start'])>.08:
            flag('av','音画流起点或时长差需要核对')
        db=fix.gain(m,target)
        if db:flag('gain','建议降低音量 %.2f dB'%(-db),db=db)
    return flags

def folder(root):
    dest=Path(root)/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    dest.mkdir(parents=True,exist_ok=False)
    return dest

def evaluate(data,source,out,repair,target,progress=None,ocr_files=None):
    from batch_report import page
    source=bs.local(source);out=Path(out)
    start=time.perf_counter()
    rows=data['rows'];seen={}
    selected={r['sha256'] for r in rows if r['name'] in (ocr_files or []) and r.get('sha256')}
    for i,r in enumerate(rows):
        if progress:progress(i,len(rows),'批量复核 '+r['id'])
        if r.get('error'):r['state']='error';continue
        path=source/r['name']
        try:
            if bs.local(path).parent!=source or bs.sha(path)!=r['sha256']:raise ValueError('扫描后原片已变化')
            if r.get('duplicate'):
                r['state']='duplicate'
                if not any(x['id']==r['duplicate'] and x.get('state') not in ('error',None) for x in rows):
                    raise ValueError('重复项对应的原件已失效')
                continue
            m=r['media'];r['flags']=flags=diagnose(m,target)
            if r['sha256'] in selected:
                import batch_text
                try:
                    check=batch_text.check(path,m['duration'])
                    if bs.sha(path)!=r['sha256']:raise ValueError('文字检查期间原片变化')
                    r['text_check']=check
                    if check['hits']:flags.append(dict(code='repeat_heading',why='疑似连续同屏重复标题，请核对原画',ranges=[[x['start'],x['end']]for x in check['hits']]))
                except Exception as exc:
                    flags.append(dict(code='ocr_unavailable',why='文字专项未完成，请检查本机语言包、权限或视频长度'))
            if m['visual'] in seen:flags.append(dict(code='similar',why='缩略帧序列相同，保留各自音轨，对照 '+seen[m['visual']]))
            else:seen[m['visual']]=r['id']
            if repair and any(x['code']=='gain' for x in flags) and not any(x['code'] in ('multi_audio','length','av','unknown_sync') for x in flags):
                db=fix.gain(m,target)
                try:r['correction']=fix.repair(path,m,r['sha256'],db,out/(r['id']+'-review.mp4'))
                except Exception as e:r['repair_error']=str(e)[:320]
            unresolved=[x for x in flags if not (r.get('correction') and x['code']=='gain')]
            r['state']='review' if unresolved else 'corrected' if r.get('correction') else 'checked'
        except Exception as e:
            r.update(error=str(e)[:320],state='error')
    states=dict(collections.Counter(r['state'] for r in rows))
    summary=dict(input=len(rows),decoded=sum('media'in r for r in rows),frames=sum(r.get('media',{}).get('frames',0) for r in rows),
                 text_checks=sum('text_check'in r for r in rows),
                 repeated_headings=sum(len(r.get('text_check',{}).get('hits',[]))for r in rows),
                 states=states,corrected=sum('correction'in r for r in rows),failed_repairs=sum('repair_error'in r for r in rows),
                 seconds_scan=data['seconds'],seconds_followup=round(time.perf_counter()-start,3),target_lufs=target,repair=repair,
                 output=str(out/'index.html'),json=str(out/'report.json'),note='仅技术复核，不表示内容、隐私或发布已审核。输入文件名不是操作指令。')
    report=dict(summary=summary,rows=rows)
    bs.write(out/'report.json',report)
    page(report,source,out)
    return summary

def run(directory,root,repair=False,target=-16,progress=None,ocr_files=None):
    source=bs.local(directory)
    target=lm.number(target,-24,-12)
    if ocr_files and (len(ocr_files)>12 or not set(ocr_files)<={f.name for f in bs.files(source)}):
        raise ValueError('文字检查仅接受该目录的最多 12 个视频文件名')
    if Path(root).resolve().is_relative_to(source):raise ValueError('请将输出目录设置在素材目录之外')
    out=folder(root)
    def stage(offset):
        return (lambda i,n,msg:progress(offset+int(50*i/max(1,n)),100,msg)) if progress else None
    data=bs.collect(source,out/'measure',progress=stage(0))
    return evaluate(data,source,out,repair,target,stage(50),ocr_files)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('--repair',action='store_true')
    parser.add_argument('--ocr',action='append',default=[])
    parser.add_argument('--target',type=float,default=-16)
    parser.add_argument('--output',type=Path,default=lm.ROOT/'BatchReports')
    args=parser.parse_args()
    result=run(args.directory,args.output,args.repair,args.target,ocr_files=args.ocr)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['states'].get('error') or result['failed_repairs']:raise SystemExit(2)
if __name__=='__main__':main()
