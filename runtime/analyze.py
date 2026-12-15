"""Local speech and screen text indexing. No external project upload."""
from pathlib import Path
import argparse, re, sys, json, time, math, uuid

def meta(p):
    return {'name':p.name,'bytes':p.stat().st_size}
def stamp(x):
    s,ms=divmod(round(1000*x),1000)
    m,s=divmod(s,60);h,m=divmod(m,60)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'
def captions(rows):
    return '\n\n'.join(f"{i+1}\n{stamp(v['start'])} --> {stamp(v['end'])}\n{v['text']}" for i,v in enumerate(rows))
def assemble(words):
    result=[];chunk=[]
    def flush():
        if not chunk:return
        text=''.join(w['word'] for w in chunk).strip()
        if text:
            a=max(result[-1]['end'] if result else 0,chunk[0]['start'])
            b=chunk[-1]['end']
            if b>a:result.append(dict(start=a,end=b,text=text))
        chunk.clear()
    for word in words:
        if word['end']<=word['start']:continue
        if chunk and (word['start']-chunk[-1]['end']>=.38 or word['end']-chunk[0]['start']>5.5 or len(''.join(x['word'] for x in chunk))>25):flush()
        chunk.append(word)
        if re.search(r'[。！？!?；;]$',word['word'].strip()):flush()
    flush()
    return result
def speech(path,model,language):
    from faster_whisper import WhisperModel
    print('加载转写模型',model,'，首次使用可能需要联网下载。',flush=True)
    w=WhisperModel(model,device='cpu',compute_type='int8')
    segments,info=w.transcribe(str(path),language=None if language=='auto' else language,beam_size=5,word_timestamps=True,vad_filter=True,condition_on_previous_text=False)
    words=[]
    for s in segments:
        print(f'转写 {s.end:.1f} / {info.duration:.1f} s',flush=True)
        if s.words:
            words.extend(dict(start=round(x.start,3),end=round(x.end,3),word=x.word,probability=round(float(x.probability),4)) for x in s.words)
        else:words.append(dict(start=round(s.start,3),end=round(s.end,3),word=s.text,estimated=True))
    rows=assemble(words)
    if not rows:raise ValueError('没有识别到有效语音。请检查输入，或改用原片 SRT。')
    return rows,words

def boxes(results,t,w,h):
    out=[]
    for box,txt,score in results or []:
        if float(score)<.68 or not str(txt).strip():continue
        x=sum(float(point[0]) for point in box)/len(box)/w
        y=sum(float(point[1]) for point in box)/len(box)/h
        out.append(dict(text=str(txt)[:90],time=round(t,3),x=round(min(1,max(0,x)),4),y=round(min(1,max(0,y)),4)))
    return out

def screens(paths,interval):
    if not paths:return []
    import cv2
    from rapidocr_onnxruntime import RapidOCR
    ocr=RapidOCR()
    data=[]
    for p in paths:
        v=cv2.VideoCapture(str(p))
        try:
            fps=v.get(cv2.CAP_PROP_FPS)
            count=v.get(cv2.CAP_PROP_FRAME_COUNT)
            if not v.isOpened() or fps<=0 or not math.isfinite(fps) or count<=0:raise ValueError('无法读取演示视频 '+p.name)
            d=count/fps;step=max(interval,d/180);hits=[];seen=set()
            for i in range(min(180,math.ceil(d/step))):
                t=min(d*.95,step*(i+.25))
                v.set(cv2.CAP_PROP_POS_MSEC,t*1000);ok,frame=v.read()
                if not ok:continue
                h,w=frame.shape[:2]
                if w>1440:frame=cv2.resize(frame,(1440,int(h*1440/w)),interpolation=cv2.INTER_AREA)
                h,w=frame.shape[:2]
                results,_=ocr(frame)
                for item in boxes(results,t,w,h):
                    key=(item['text'],round(item['x'],1),round(item['y'],1))
                    if key not in seen:
                        hits.append(item);seen.add(key)
                print(f'录屏文字 {p.name} {t:.1f}/{d:.1f}s',flush=True)
                if len(hits)>=1500:break
            data.append(dict(**meta(p),hits=hits[:1500]))
        finally:v.release()
    return data

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--source',type=Path);ap.add_argument('--screen',action='append',type=Path)
    ap.add_argument('--model',default='small');ap.add_argument('--language',default='zh')
    ap.add_argument('--interval',type=float,default=1.5);ap.add_argument('--out',type=Path)
    ap.add_argument('--skip-asr',action='store_true')
    a=ap.parse_args();gui=not a.source
    if gui:
        import tkinter as tk
        from tkinter import filedialog as fd,messagebox as msg
        root=tk.Tk();root.withdraw();root.attributes('-topmost',True)
        file=fd.askopenfilename(title='选择完整主口播或音频')
        if not file:return
        a.source=Path(file)
        a.skip_asr=not msg.askyesno('本地语音识别','转写所选口播？首次使用需下载模型。已有 SRT 时可选否，仅分析录屏。')
        if msg.askyesno('录屏文字定位','另选演示视频分析画面文字？这一步需要额外时间。'):
            a.screen=[Path(f) for f in fd.askopenfilenames(title='选择录屏素材，可多选')]
        folder=fd.askdirectory(title='选择输出目录')
        if not folder:return
        a.out=Path(folder)
    if a.skip_asr and not a.screen:raise ValueError('请指定转写任务或录屏素材')
    out=a.out or a.source.parent
    out.mkdir(parents=True,exist_ok=True)
    dest=out/('zhenxuv-analysis-'+time.strftime('%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:5]+'.json')
    data=dict(format='frame.analysis/1',source=meta(a.source),segments=[],screens=[])
    def save():
        dest.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
        print(dest,flush=True)
    if not a.skip_asr:
        data['segments'],data['words']=speech(a.source,a.model,a.language)
        data['estimated_segments']=any(x.get('estimated',False) for x in data['words'])
        dest.with_suffix('.srt').write_text(captions(data['segments']),encoding='utf8');save()
    if a.screen:
        data['screens']=screens(a.screen,max(.4,a.interval));save()
    if gui:msg.showinfo('分析完成','在智能初剪中选择同一主口播，添加演示素材，导入此文件\n'+str(dest))
if __name__=='__main__':main()

