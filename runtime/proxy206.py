"""One 6 Hz decode for the action detector, subject scan and contact sheet."""
import math,subprocess as sp,json,sys,time,os,hashlib
from pathlib import Path
import numpy as np
import cv2

def decode(path,filters,w,h,duration,fps,meta):
    probe=json.loads(sp.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries',
        'stream=width,height,codec_name,pix_fmt:stream_side_data=rotation','-of','json',str(path)]))['streams'][0]
    meta.update(width=probe['width'],height=probe['height'])
    rotation=next((int(v['rotation'])%360 for v in probe.get('side_data_list',[]) if 'rotation' in v),0)
    meta.update(rotation=rotation)
    modes=[]
    if os.getenv('ZX_ANALYSIS_CPU')!='1' and probe['width']*probe['height']>=3840*2000 and probe['codec_name'] in ('hevc','h264'):
        if sys.platform=='win32' and probe['pix_fmt'] in ('yuv420p','yuv420p10le'):
            fmt='nv12' if probe['pix_fmt']=='yuv420p' else 'p010le'
            transpose={0:'',90:',transpose=cclock',180:',hflip,vflip',270:',transpose=clock'}
            if rotation in transpose:
                modes.append((['-hwaccel','d3d11va','-hwaccel_output_format','d3d11','-noautorotate'],filters.replace(',scale=',',hwdownload,format='+fmt+transpose[rotation]+',scale=',1)))
        if sys.platform=='darwin':modes.append((['-hwaccel','videotoolbox'],filters))
    for opts,vf in modes+[(['-threads','6'],filters)]:
        t=time.perf_counter()
        cmd=['ffmpeg','-v','error','-nostdin','-xerror',*opts,'-i',str(path),'-an','-filter_threads','3','-vf',vf,'-pix_fmt','bgr24','-f','rawvideo','-']
        # For long takes, avoid simultaneous PCM-sized buffers and a second full copy.
        import tempfile
        with tempfile.TemporaryFile() as fd:
            proc=sp.run(cmd,stdout=fd,stderr=sp.PIPE)
            size=fd.tell()
            n=size//(w*h*3)
            if n and not proc.returncode:
                view=np.memmap(fd,mode='r',dtype='uint8',shape=(n,h,w,3)) if duration>90 else None
                if view is None:
                    fd.seek(0);view=np.fromfile(fd,dtype='uint8',count=n*h*w*3).reshape(-1,h,w,3)
        if proc.returncode or not n or size%(w*h*3) or (opts[0]=='-hwaccel' and abs(n-fps*duration)>max(3,.03*fps*duration)):
            if opts[0]=='-hwaccel':
                meta['fallback']=proc.stderr.decode('utf8','replace')[-240:] or 'incomplete frame count'
                continue
            raise ValueError('分析解码失败 '+proc.stderr.decode('utf8','replace')[-200:])
        meta.update(decoder=opts[1] if opts[0]=='-hwaccel' else 'cpu',frames=n,seconds=round(time.perf_counter()-t,3))
        return view

def board(frames,step,fps,path):
    # These tiles show exactly the same timestamps and color pipeline as analysis.
    ids=np.minimum(len(frames)-1,np.rint(np.arange(step*.5,len(frames)/fps,step)*fps).astype(int))
    if not len(ids):ids=[len(frames)//2]
    out=np.zeros((math.ceil(len(ids)/10)*176,1080,3),np.uint8)
    for j,idx in enumerate(ids):
        v=cv2.resize(frames[idx],(99,176),interpolation=cv2.INTER_AREA)
        x=j%10*108+4;y=j//10*176
        out[y:y+176,x:x+99]=v
        cv2.putText(out,str(j),(x+1,y+14),0,.4,(100,250,255),1,cv2.LINE_AA)
    path.write_bytes(cv2.imencode('.jpg',out,[cv2.IMWRITE_JPEG_QUALITY,93])[1])

def features(frames,rows,lines,silent,fps,duration,digest):
    # Only measure picture content; portrait proxy padding is excluded.
    gs=np.array([cv2.resize(cv2.cvtColor(f,cv2.COLOR_BGR2GRAY),(144,256),interpolation=cv2.INTER_AREA) for f in frames])
    extent=np.max(gs[::max(1,len(gs)//30)],axis=0)>8
    y,x=np.where(extent)
    if len(x):gs=gs[:,y.min():y.max()+1,x.min():x.max()+1]
    if min(gs.shape[1:])<8:return dict(quality=[],beats=[])
    sharp=np.array([cv2.Laplacian(g,cv2.CV_32F).var() for g in gs])
    exposures=np.mean((gs>12)&(gs<245),axis=(1,2))
    change=np.array([0.]+[cv2.absdiff(a,b).mean() for a,b in zip(gs,gs[1:])])
    quality=[]
    for i,(a,b,_) in enumerate(lines):
        sel=slice(min(len(gs)-1,int(a*fps)),max(int(a*fps)+1,math.ceil(b*fps)))
        pts=[r for r in rows if r['sentence_index']==i]
        faces=[r['face'] for r in pts if r['face']]
        visible=len(faces)/max(1,len(pts))
        gaze=sum((f.get('gaze') or {}).get('zone')=='direct_camera' for f in faces)/max(len(faces),1)
        centers=np.array([[u+ww/2,v+hh/2] for u,v,ww,hh in (f['box'] for f in faces)])
        drift=float(np.linalg.norm(np.diff(centers,axis=0),axis=1).mean()) if len(centers)>1 else 0
        quality.append(dict(visibility=round(visible,3),sampled=bool(pts),gaze=round(gaze,3),drift=round(drift,4),
            detail=round(float(np.median(sharp[sel])),2),exposure=round(float(exposures[sel].mean()),3),
            motion=round(float(np.median(change[sel])),3)))
    if lines:return dict(quality=quality,beats=[])
    # Cluster sustained changes and cut only after a state has had time to settle.
    med=float(np.median(change))
    cutoff=max(.65,min(10.,med*1.4))
    anchors={c['frame']:c['id'] for c in silent}
    active=sorted(set(anchors)|{i for i,v in enumerate(change) if v>cutoff})
    groups=[]
    for j in active:
        if not groups or j-groups[-1][-1]>fps*1.1:groups.append([])
        groups[-1].append(j)
    beats=[]
    for group in groups:
        if len(group)<2 and group[0] not in anchors and change[group[0]]<3:continue
        lo=max(0,group[0]-round(fps*1.05))
        hi=min(len(gs),group[-1]+round(fps*1.55))
        if hi-lo<fps*1.35:continue
        # A return to the same frame is not a demonstrated result.
        before=gs[lo];after=gs[hi-1]
        peak=max(group,key=lambda i:change[i])
        diff=float(cv2.absdiff(before,after).mean())
        readable=float(np.median(sharp[lo:hi]))>1.5 and float(np.median(exposures[lo:hi]))>.04
        if not readable:continue
        start=round(lo*30/fps);end=min(int(duration*30),round(hi*30/fps))
        event=dict(id=hashlib.sha256(f'{digest}:{lo}:{hi}'.encode()).hexdigest()[:16],start=start,end=end,
            peak=round(peak*30/fps),before=round(group[0]*30/fps),after=round(group[-1]*30/fps),
            cues=[anchors[j] for j in group if j in anchors],delta=round(diff,2),
            settled=bool(hi-group[-1]>=fps*.7 and np.percentile(change[hi-3:hi],75)<cutoff),
            score=round(float(np.log1p(change[peak])+np.log1p(diff)+.6*sum(j in anchors for j in group)),3))
        beats.append(event)
    import anchor223
    anchor223.edges(beats,gs,fps)
    return dict(quality=[],beats=beats)

