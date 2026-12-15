"""zhenxuv. New drafts only. All timeline units are microseconds."""
from __future__ import annotations
import json, os, sys, shutil, uuid, time, math, argparse, re, importlib.util, hashlib
from pathlib import Path
from collections import defaultdict
from datetime import datetime

def uid():
    return str(uuid.uuid4()).upper()
def write(p, o):
    p.write_text(json.dumps(o, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def tr(s, d):
    return dict(start=s, duration=d)
def resolve_media(folder, key):
    if not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9]{1,10}', key):
        raise ValueError('素材名无效')
    p=(folder/key).resolve()
    if p.parent != folder.resolve() or not p.is_file():
        raise ValueError('找不到工程内素材 '+key)
    return p
def check(job, folder):
    if job.get('format')!='frame.jy/1':raise ValueError('请选择 zhenxuv 导出的 job.json')
    D=job['duration']
    if type(D)!=int or not 0<D<=86400000000:raise ValueError('无效总时长')
    if not 0<len(job['clips'])<=50000:raise ValueError('片段数量不正确')
    last={};types={};verified=set()
    for c in sorted(job['clips'],key=lambda c:c['start']):
        name=c['track'];typ=c['kind'];s=c['start'];d=c['duration']
        if typ not in ['text','video','audio','photo'] or not isinstance(name,str) or not name:raise ValueError('无效轨道')
        t='video' if typ=='photo' else typ
        if types.setdefault(name,t)!=t:raise ValueError('混合轨道类型 '+name)
        if type(s)!=int or type(d)!=int or d<=0 or s<last.get(name,0) or s+d>D:raise ValueError('片段重叠或超出时间轴 '+name)
        last[name]=s+d
        if typ=='text':
            if not isinstance(c['text'],str) or not c['text'].strip():raise ValueError('空文字')
        else:
            m=job['assets'][c['file']]
            path=resolve_media(folder,c['file'])
            if path.stat().st_size!=m['bytes']:raise ValueError('素材大小变化 '+path.name)
            if job.get('mode')=='editable' and path not in verified:
                with path.open('rb') as f:
                    if hashlib.file_digest(f,'sha256').hexdigest()!=m.get('sha256'):
                        raise ValueError('分轨素材内容已变化 '+path.name)
                verified.add(path)
            if typ!='photo' and (c['in']<0 or c['length']<=0 or c['in']+c['length']>m['duration']+1):raise ValueError('素材时间越界 '+path.name)
        for k in ['x','y','sx','sy','volume','zoom','dx','dy']:
            if not math.isfinite(c[k]) or abs(c[k])>100:raise ValueError('变换参数越界')
    if max(last.values())!=D:raise ValueError('末帧缺失')
    return types
def frames(c):
    if c.get('native_curves'):return c['native_curves']
    # Timeline-relative clip animation, constrained to the current piece.
    if c['kind'] not in ('video','photo') or c['duration']<50000:return {}
    out={};d=c['duration']
    if c.get('fade',0):
        out['alpha']=[(0,0.),(min(c['fade'],d-1),1.)]
    if abs(c['zoom']-1)>.001 and c['sx']==c['sy']:
        until=min(900000,d-1)
        out['uniform_scale']=[(0,c['sx']),(until,c['sx']*c['zoom'])]
        for field,delta in [('x','dx'),('y','dy')]:
            if c[delta]:
                out['position_'+field]=[(0,c[field]),(until,c[field]+c[delta])]
    return out
def build_sdk(job,root,name,types,folder,warnings):
    import pyJianYingDraft as jy
    script=jy.DraftFolder(str(root)).create_draft(name,*job.get('canvas',[1080,1920]),allow_replace=False)
    dest=root/name
    copy_assets(job,folder,dest)
    for key in job['tracks']:
        if key in types:script.append_track(jy.TrackSpec(getattr(jy.TrackType,types[key]),key))
    cache={}
    for c in job['clips']:
        typ=c['kind'];target=jy.Timerange(c['start'],c['duration'])
        settings=jy.ClipSettings(alpha=0. if c.get('hidden') else 1.,transform_x=c['x'],transform_y=c['y'],scale_x=c['sx'],scale_y=c['sy'])
        if typ=='text':
            seg=jy.TextSegment(c['text'],target,style=jy.TextStyle(size=c.get('size',7.0),color=(1.,1.,1.)),clip_settings=settings)
        else:
            k=c['file'];p=str((dest/'media'/k).resolve())
            if k not in cache:cache[k]=jy.AudioMaterial(p) if typ=='audio' else jy.VideoMaterial(p)
            mat=cache[k];opts=dict(volume=c['volume'])
            if typ!='photo':
                length=min(c['length'],mat.duration-c['in'])
                if length<=0:raise ValueError('剪映读取的素材时长不足 '+k)
                opts['source_timerange']=jy.Timerange(c['in'],length)
            if typ=='audio':seg=jy.AudioSegment(mat,target,**opts)
            else:
                seg=jy.VideoSegment(mat,target,clip_settings=settings,**opts)
                for prop,keys in frames(c).items():
                    flag=getattr(jy.KeyframeProperty,prop,None)
                    if flag is None:
                        warnings.append('当前 SDK 跳过关键帧 '+prop);continue
                    for t,v in keys:seg.add_keyframe(flag,t,v)
        script.add_segment(seg,c['track'])
    script.save()
    return dest
def copy_assets(job,folder,dest):
    (dest/'media').mkdir(exist_ok=True)
    for k in {c['file'] for c in job['clips'] if c['kind']!='text'}:
        shutil.copyfile(resolve_media(folder,k),dest/'media'/k)

def compatibility(job,root,name,types,folder,warnings):
    """Experimental independent plaintext writer, no dependency on installed SDK."""
    dest=root/name;dest.mkdir()
    copy_assets(job,folder,dest)
    warnings.append('兼容模式生成独立明文草稿。剪映 11.9.3 已验证简单三轨样例，请在目标客户端另行核对本工程。')
    mats={k:[] for k in ('videos audios texts speeds transitions masks material_animations stickers canvases effects beats sound_channel_mappings vocal_separations audio_fades video_effects chromas placeholders audio_effects filters image_materials video_trackings plugin_effects').split()}
    tracks={key:dict(id=uid(),type=types[key],name=key,is_default_name=False,attribute=0,flag=0,segments=[]) for key in job['tracks'] if key in types}
    cache={}
    for c in job['clips']:
        kind=c['kind'];typ=types[c['track']];ref=[];mid=uid();duration=c['duration']
        if kind=='text':
            txt=c['text'];n=len(txt.encode('utf-16-le'))//2
            style={'range':[0,n],'size':c.get('size',7.),'fill':{'content':{'render_type':'solid','solid':{'alpha':1.0,'color':[1.,1.,1.]}}}}
            mats['texts'].append(dict(id=mid,type='text',content=json.dumps({'text':txt,'styles':[style]},ensure_ascii=False),text_color='#FFFFFF',alignment=1,font_size=15.,text_alpha=1.0,typesetting=0,is_rich_text=True))
        else:
            key=c['file'];m=job['assets'][key]
            if key not in cache:
                cache[key]=mid
                obj=dict(id=mid,type='extract_music' if typ=='audio' else kind,path=(dest/'media'/key).as_posix(),name=key,material_name=key,duration=m['duration'] if kind!='photo' else max(10800000000,job['duration']),local_material_id='',category_name='local',check_flag=63487)
                if typ=='video':
                    obj.update(width=m['w'],height=m['h'],has_audio=m.get('has_audio',kind!='photo'),crop_ratio='free',crop_scale=1.,crop=dict(upper_left_x=0.,upper_left_y=0.,upper_right_x=1.,upper_right_y=0.,lower_left_x=0.,lower_left_y=1.,lower_right_x=1.,lower_right_y=1.))
                mats[typ+'s'].append(obj)
            mid=cache[key]
            sid=uid();ref.append(sid);mats['speeds'].append(dict(id=sid,type='speed',speed=c['length']/duration,mode=0,curve_speed=None))
        keys=[]
        for k,pairs in frames(c).items():
            prop={'alpha':'KFTypeAlpha','position_x':'KFTypePositionX','position_y':'KFTypePositionY','uniform_scale':'KFTypeScaleX'}[k]
            keys.append(dict(id=uid(),property_type=prop,material_id='',keyframe_list=[dict(id=uid(),curveType='Line',time_offset=t,values=[v],left_control={'x':0.,'y':0.},right_control={'x':0.,'y':0.},string_value='',graphID='') for t,v in pairs]))
        geo=dict(alpha=0. if c.get('hidden') else 1.,rotation=0.,scale={'x':c['sx'],'y':c['sy']},transform={'x':c['x'],'y':c['y']},flip={'horizontal':False,'vertical':False})
        tracks[c['track']]['segments'].append(dict(id=uid(),material_id=mid,extra_material_refs=ref,clip=geo if typ!='audio' else None,common_keyframes=keys,keyframe_refs=[],source_timerange=None if kind=='text' else tr(c['in'],c['length']),target_timerange=tr(c['start'],duration),speed=c['length']/duration,volume=c['volume'],visible=True,reverse=False,render_index=list(tracks).index(c['track'])*100,uniform_scale={'on':c['sx']==c['sy'],'value':1.0}))
    ident=uid();now=int(time.time()*1e6)
    data=dict(id=ident,name=name,duration=job['duration'],fps=30.,version=360000,new_version='110.0.0',canvas_config={'width':job.get('canvas',[1080,1920])[0],'height':job.get('canvas',[1080,1920])[1],'ratio':'original'},materials=mats,tracks=list(tracks.values()),keyframes={k:[] for k in ['videos','audios','texts','stickers','filters','adjusts','handwrites']},config={'maintrack_adsorb':False},platform={'os':'windows','app_id':3704,'app_source':'lv'},render_index_track_mode_on=True,create_time=0,update_time=0)
    write(dest/'draft_content.json',data)
    write(dest/'draft_meta_info.json',dict(draft_id=ident,draft_name=name,draft_fold_path=dest.as_posix(),draft_root_path=root.as_posix(),tm_duration=job['duration'],tm_draft_create=now,tm_draft_modified=now,draft_materials=[],draft_is_invisible=False,draft_type=''))
    return dest

def verify(job,dest):
    data=read(dest/'draft_content.json')
    if not (dest/'draft_meta_info.json').is_file():raise ValueError('缺少草稿元数据')
    tracks=data['tracks'];segments=[seg for t in tracks for seg in t['segments']]
    if len(segments)!=len(job['clips']):raise ValueError('生成片段数与计划不一致')
    expected=sorted((c['start'],c['duration']) for c in job['clips'])
    actual=sorted((s['target_timerange']['start'],s['target_timerange']['duration']) for s in segments)
    if any(abs(x-a)>1000 or abs(y-b)>1000 for (x,y),(a,b) in zip(expected,actual)):raise ValueError('剪映时间轴偏移超过 1 毫秒')
    if abs(data['duration']-job['duration'])>1000:raise ValueError('草稿总时长异常')
    for group in ['videos','audios']:
        for mat in data['materials'].get(group,[]):
            if not Path(mat['path']).is_file():raise ValueError('缺少素材 '+mat['path'])
    return dict(tracks=len(tracks),segments=len(segments),duration=data['duration'],keyframe_groups=sum(len(s.get('common_keyframes',[])) for s in segments))


def prepare(job,folder,warnings,temp):
    """Prepare only shots whose aspect ratio or framing requires a crop."""
    import subprocess
    ff=shutil.which('ffmpeg');made={}
    for c in job['clips']:
        if c['kind']!='video' or c.get('hidden'):continue
        w,h=map(int,c['rect'][2:4]);m=job['assets'][c['file']]
        if not (0<w<=3840 and 0<h<=3840 and 0<m['w']<=32768 and 0<m['h']<=32768):raise ValueError('尺寸超出范围')
        factor=min(4,max(1,float(c.get('factor',1))))
        if abs(c['sx']-c['sy'])<.004 and factor==1:continue
        if not ff:
            c['sx']=c['sy']=min(c['sx'],c['sy'])
            warnings.append('未找到 FFmpeg，采用等比适配，部分画面会留边。')
            continue
        px=max(0,min(1,float(c.get('panX',.5))))
        py=max(0,min(1,float(c.get('panY',.5))))
        key=(c['file'],w,h,px,py,factor)
        if key not in made:
            src=resolve_media(folder,c['file'])
            out='framecrop_'+uid()[:12]+'.mp4'
            scale=max(w/m['w'],h/m['h'])*factor
            cw=max(2,int(w/scale)//2*2);ch=max(2,int(h/scale)//2*2)
            x=int(max(0,min(m['w']-cw,m['w']*px-cw*.5)))
            y=int(max(0,min(m['h']-ch,m['h']*py-ch*(py if h==1920 else .42))))
            filt=f'crop={cw}:{ch}:{x}:{y},scale={w//2*2}:{h//2*2},setsar=1'
            print('构图裁切',c['file'],w,h,flush=True)
            subprocess.run([ff,'-v','error','-nostdin','-n','-protocol_whitelist','file','-format_whitelist','mov,matroska,webm,avi,flv,mpegts,mpeg,asf,ogg','-i',str(src),'-map','0:v:0','-map','0:a:0?','-vf',filt,'-c:v','libx264','-preset','veryfast','-crf','17','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k',str(temp/out)],check=True)
            made[key]=out
            job['assets'][out]=dict(m,w=w,h=h,bytes=(temp/out).stat().st_size)
        c['file']=made[key];c['sx']=c['sy']=max(w/job.get('canvas',[1080,1920])[0],h/job.get('canvas',[1080,1920])[1])
    for k in {c['file'] for c in job['clips'] if c['kind']!='text'}:
        if not (temp/k).exists():
            src=resolve_media(folder,k)
            try:os.link(src,temp/k)
            except OSError:shutil.copyfile(src,temp/k)

def run(jobfile,root,engine):
    jobfile=Path(jobfile).resolve();folder=jobfile.parent/'media';job=read(jobfile)
    types=check(job,folder);root=Path(root).resolve();root.mkdir(parents=True,exist_ok=True)
    if engine=='auto':engine='sdk' if importlib.util.find_spec('pyJianYingDraft') else 'compat'
    name='zhenxuv-'+re.sub(r'[^\w -]','_',str(job['name']))[:28].strip()+'-'+datetime.now().strftime('%m%d-%H%M%S')+'-'+uid()[:5]
    if (root/name).exists():raise FileExistsError(name)
    warnings=list(job.get('warnings',[]))
    import tempfile
    with tempfile.TemporaryDirectory(prefix='frame-crop-') as scratch:
        prepare(job,folder,warnings,Path(scratch))
        dest=(build_sdk if engine=='sdk' else compatibility)(job,root,name,types,Path(scratch),warnings)
    report=verify(job,dest);report.update(engine=engine,warnings=list(dict.fromkeys(warnings)),path=str(dest))
    write(dest/'zhenxuv-report.json',report)
    shutil.copyfile(jobfile,dest/'zhenxuv-plan.json')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return report

def main():
    ap=argparse.ArgumentParser(description='zhenxuv · 生成新剪映工程')
    ap.add_argument('job',nargs='?');ap.add_argument('--out');ap.add_argument('--engine',choices=['auto','sdk','compat'],default='auto')
    a=ap.parse_args()
    if a.job and a.out:run(a.job,a.out,a.engine);return
    import tkinter as tk
    from tkinter import filedialog as fd,messagebox as msg
    win=tk.Tk();win.withdraw();win.attributes('-topmost',True)
    job=a.job or fd.askopenfilename(title='选择草稿的 zhenxuv-plan.json 或原有 job.json',filetypes=[('zhenxuv','zhenxuv-plan.json FRAME-plan.json job.json'),('JSON','*.json')])
    if not job:return
    user=Path.home()
    paths=[Path('D:/APP/JianyingPro Drafts'),user/'Videos/JianyingPro Drafts',user/'AppData/Local/JianyingPro/User Data/Projects/com.lveditor.draft']
    preferred=next((p for p in paths if (p/'root_meta_info.json').exists()),user)
    root=a.out or fd.askdirectory(title='选择剪映设置中的草稿保存根目录（只会新建项目）',initialdir=str(preferred))
    if not root:return
    if a.engine=='auto' and not importlib.util.find_spec('pyJianYingDraft'):
        if not msg.askyesno('未安装 pyJianYingDraft','建议先运行 Install-SDK.cmd。现在生成实验性离线兼容草稿？\n不同客户端可能无法识别。'):return
    try:
        report=run(job,root,a.engine)
        msg.showinfo('已生成 · '+report['engine'],report['path']+'\n轨道 %d，片段 %d。重新打开剪映查看。'% (report['tracks'],report['segments'])+'\n'+'\n'.join(report['warnings'][:4]))
    except Exception as exc:
        msg.showerror('生成失败',str(exc)+'\n请查看终端。不会覆盖已有草稿。');raise
if __name__=='__main__':main()

