"""Local vocal transcription and beat-phase evidence for the host director."""
import json,subprocess as sp,sys,time
from pathlib import Path

def pulse(y):
 import numpy as np
 # 10ms hops. Treat kicks independently of treble.
 x=np.lib.stride_tricks.sliding_window_view(y,1024)[::160]
 m=np.abs(np.fft.rfft(x*np.hanning(1024),axis=1))
 def onset(v):
  d=np.maximum(0,np.diff(np.log1p(v),axis=0)).mean(1)
  return d/(np.percentile(d,95)+1e-8)
 w=.58*onset(m[:,2:11])+.42*onset(m[:,11:370])
 w=np.convolve(np.maximum(0,w-np.median(w)),np.hanning(9),'same')
 z=w-w.mean()
 corr=np.correlate(z,z,'full')[len(z)-1:]/max(z@z,1e-9)
 lag=max(range(36,110),key=lambda i:corr[i]+.42*corr[i*2]+.19*corr[i*3])
 period=max(np.arange(lag-1,lag+1,.05),key=lambda p:sum(np.interp(p*np.arange(1,7),np.arange(len(corr)),corr)))
 first=max(range(round(period)),key=lambda i:np.interp(np.arange(i,len(w),period),np.arange(len(w)),w).mean())
 beats=[]
 for q in np.arange(first,len(w),period):
  i=int(q);a=max(0,i-5);k=a+np.argmax(w[a:i+6])
  beats.append(dict(t=round(float((k+4)/100),2),accent=round(float(w[k]/max(w.max(),1e-8)),2)))
 sections=[]
 for i in range(0,len(m),50):
  r=m[i:i+50]
  sections.append([i/100,round(float(np.sqrt((r*r).mean())),3),round(float(r[:,130:].sum()/max(r.sum(),1e-9)),3)])
 return dict(bpm=round(6000/period,2),confidence=round(float(corr[lag]),3),beats=beats,energy_brightness=sections)

def focus(path):
 import numpy as np
 a=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',path,'-vn','-ac','2','-ar','16000','-t','91','-f','f32le','-']),'<f4').reshape(-1,2)
 # Soft centre emphasis, never used in the exported mix.
 mid=a.mean(1);side=(a[:,0]-a[:,1])*.5
 window=np.hanning(1024)
 def spec(x):return np.fft.rfft(np.lib.stride_tricks.sliding_window_view(np.pad(x,512),1024)[::256]*window)
 m=spec(mid);s=spec(side)
 freq=np.fft.rfftfreq(1024,1/16000)
 mask=(.17+.83*abs(m)**2/(abs(m)**2+4*abs(s)**2+1e-8))*np.interp(freq,[0,90,230,4200,6500],[0,.03,1,1,.1])
 z=np.fft.irfft(m*mask)*window
 y=np.zeros(len(mid)+1024)
 for i,row in enumerate(z):y[i*256:i*256+1024]+=row
 return (y[512:-512]/max(.001,abs(y).max())).astype('f')

def analyze(path):
 import numpy as np
 from faster_whisper import WhisperModel
 start=time.perf_counter()
 y=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',path,'-vn','-ac','1','-ar','16000','-t','91','-f','f32le','-']),'<f4')
 if not 64000<=len(y)<=1440000 or np.max(np.abs(y))<.001:raise ValueError('请提供4至90秒非静音音乐')
 data=pulse(y)
 model=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=6,local_files_only=True)
 def decode(signal):
  lines,_=model.transcribe(signal,language='zh',beam_size=5,word_timestamps=True,condition_on_previous_text=False,vad_filter=False)
  return [dict(text=l.text,start=l.start,end=l.end,words=[[w.word,float(w.start),float(w.end),round(float(w.probability),2)] for w in l.words]) for l in lines]
 raw=decode(y);other=decode(focus(path))
 for line in raw:
  candidates=[w for l in other for w in l['words'] if w[1]<line['end'] and w[2]>line['start']]
  line['alternative']=''.join(w[0] for w in candidates)
  line['review']=[w[0] for w in line['words'] if w[3]<.68 or not any(w[0].strip()==v[0].strip() and abs(w[1]-v[1])<.45 for v in candidates)]
 data.update(duration=len(y)/16000,lines=raw,seconds=time.perf_counter()-start)
 return data

def align(path,entries):
 import numpy as np
 from faster_whisper import WhisperModel
 from faster_whisper.tokenizer import Tokenizer
 from faster_whisper.audio import pad_or_trim
 model=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=6,local_files_only=True)
 tok=Tokenizer(model.hf_tokenizer,True,task='transcribe',language='zh')
 audio=focus(path)
 for e in entries:
  text=''.join(e['phrases'])
  a,b=e['window']
  if not(0<=a<b<=len(audio)/16000+.01 and .4<=b-a<=28 and 1<=len(text)<=16):raise ValueError('听校范围或字数异常')
  features=model.feature_extractor(audio[round(a*16000):round(b*16000)])
  words=model.find_alignment(tok,[tok.encode(text)],model.encode(pad_or_trim(features)),features.shape[-1])[0]
  if ''.join(w['word'] for w in words)!=text:raise ValueError('校词分词失败')
  times=[round(30*(a+w['start']+(w['end']-w['start'])*j/len(w['word']))) for w in words for j in range(len(w['word']))]
  e['frames']=[int(times[sum(map(len,e['phrases'][:i]))]) for i in range(len(e['phrases']))]
  e['char_frames']=list(map(int,times))
 return entries

if __name__=='__main__':
 result=analyze(sys.argv[1]) if len(sys.argv)==3 else align(sys.argv[1],json.loads(Path(sys.argv[3]).read_text('utf8')))
 Path(sys.argv[2]).write_text(json.dumps(result,ensure_ascii=False),'utf8')

