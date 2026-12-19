"""M12.3. Session-scoped compare/reveal, exposed through frame_variants."""
import json,secrets,time,subprocess as sp,tempfile
from pathlib import Path
import render_book as book
import director_access as access,live_media as lm,media_color as mc,tutorial

def run(cfg):
    with tempfile.TemporaryDirectory(dir=cfg['folder']) as tmp:
        a,b=Path(tmp)/'in.json',Path(tmp)/'out.json'
        mc.write(a,cfg)
        result=sp.run([lm.ai_python(),'-B',Path(__file__).with_name('reveal_pixels.py'),a,b],stdin=sp.DEVNULL,
            stdout=sp.PIPE,stderr=sp.PIPE,timeout=720,creationflags=getattr(sp,'CREATE_NO_WINDOW',0))
        if result.returncode:raise ValueError(result.stderr.decode('utf8','replace')[-420:])
        return json.loads(b.read_text('utf8'))

def verify(cfg):
    for key,sha in cfg['hashes'].items():
        if mc.sha256(Path(cfg[key]))!=sha:raise ValueError('素材或证据发生变化，重新 probe_reveal')

def command(p,a):
    now=time.perf_counter()
    auth=access.require(p)
    if a['action']=='probe_reveal':
        p._photo_reveal=None
        source=p.pool.get(a.get('source'))
        if not source:raise ValueError('请指定工程内的桌面录屏 source')
        photo={'.jpg','.jpeg','.png'}
        files=dict(recording=str(lm.verified(source)),before=str(lm.media(a.get('before_image',''),photo)),
                   after=str(lm.media(a.get('after_image',''),photo)))
        if a.get('lessons'):files['lesson_video']=str(lm.media(a.get('reference',''),{'.mp4','.mov','.mkv'}))
        if a.get('music_path'):files['music']=str(lm.media(a['music_path'],{'.wav','.mp3','.m4a','.aac','.flac'}))
        hashes={k:mc.sha256(Path(v)) for k,v in files.items()}
        if hashes['recording']!=source['sha256']:raise ValueError('录屏已变化，请重新导入')
        if hashes['before']==hashes['after']:raise ValueError('原图与成片相同')
        token=secrets.token_hex(10)
        identity=mc.key('compare-v2',hashes['before'],hashes['after'],hashes['recording'],mc.sha256(Path(__file__).with_name('reveal_pixels.py')))
        root=p.folder/'Reveals'/identity
        root.mkdir(parents=True,exist_ok=True)
        cfg=dict(folder=str(root),**files,hashes=hashes)
        manifest=root/'measurements.json'
        report=book.read(manifest) if book.valid(manifest) else {}
        hit=bool(report and book.valid(root/'evidence.jpg') and ('control' not in report or book.valid(root/'button.npy')))
        if not hit:
            report=run(dict(cfg,op='probe'))
            verify(cfg)
            book.seal(root/'evidence.jpg')
            if 'control' in report:book.seal(root/'button.npy')
            book.store(manifest,report)
        report['identity']=identity
        report['cached']=hit
        if a.get('lessons'):report['lessons']=run(dict(cfg,op='learn',lessons=a['lessons']))
        if report['plan']['frames']/60>access.active_profile(p)['profile'].get('max_seconds',14400):raise ValueError('超过 Skill 时长')
        if report.get('control'):
            cfg['icon']=str(root/'button.npy')
            hashes['icon']=mc.sha256(Path(cfg['icon']))
        cfg['sheet']=str(root/'evidence.jpg')
        hashes['sheet']=mc.sha256(Path(cfg['sheet']))
        verify(cfg)
        state=dict(cfg=cfg,report=report,director_session=auth['session'],token=token,project=p.key)
        p._photo_reveal=state
        out=dict(token=token,project=p.key,report=report,elapsed_s=round(time.perf_counter()-now,3),
                 next='核对图像配对和操作前后。仅当图中为孤立对比按钮、无隐私，才可选 show_control。用 reveal 和当前 token 输出复审片。')
        mc.write(root/'evidence.json',out)
        return tutorial.message(out,[(root/'evidence.jpg').read_bytes()])
    state=getattr(p,'_photo_reveal',None)
    if not state or a.get('token')!=state['token'] or p.key!=state['project']:raise ValueError('请在本次工程 probe_reveal 后使用当前 token')
    access.require(p,state)
    if not a.get('approved') or len(a.get('observation','').strip())<6:raise ValueError('Agent 先核对取证图，确认原图和成片对应并给出观察')
    report=state['report'];cfg=state['cfg'];root=Path(cfg['folder'])
    controls=a.get('show_control',False)
    if controls and not report.get('control'):raise ValueError('没有可核对的孤立控件')
    verify(cfg)
    decision=run(dict(cfg,op='plan',report=report,controls=controls))
    report=dict(report,**decision)
    controls=decision['plan']['show']
    model=Path(__file__).resolve().parents[1]/'models/rvm_mobilenetv3_fp32.onnx'
    signature=mc.key(cfg['hashes'],decision,mc.sha256(Path(__file__).with_name('lesson_direction.py')),mc.sha256(model) if model.exists() and report.get('lessons') else '',mc.sha256(Path(__file__).with_name('reveal_pixels.py')),lm.render_identity())
    file=root/(signature+'.mp4')
    receipt=file.with_suffix('.json')
    if book.valid(receipt) and book.valid(file) and book.valid(file.with_suffix('.jpg')):
        last=book.read(receipt)
        if last.get('sha256')==mc.sha256(file):
            return dict(last,cached=True,elapsed_s=round(time.perf_counter()-now,3))
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        path=Path(tmp)/'export.mp4'
        metrics=run(dict(cfg,op='render',file=str(path),report=report,controls=controls,font=lm.font_info()['path'] if controls else ''))
        verify(cfg)
        info=json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',path]))
        video=next(s for s in info['streams'] if s['codec_type']=='video')
        if (video['width'],video['height'],int(video['nb_frames']))!=(1080,1920,report['plan']['frames']):raise ValueError('导出帧数或比例异常')
        path.replace(file)
        path.with_suffix('.jpg').replace(file.with_suffix('.jpg'))
        book.seal(file);book.seal(file.with_suffix('.jpg'))
    receipt=dict(project=p.key,status='review',file=str(file),sha256=mc.sha256(file),metrics=metrics,
                 operation=report['edge'],plan=report['plan'],elapsed_s=round(time.perf_counter()-now,3))
    receipt.update(cached=False,review=decision['review'],sheet=str(file.with_suffix('.jpg')))
    book.store(file.with_suffix('.json'),receipt)
    return receipt
