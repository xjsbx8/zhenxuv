"""UVR MDX Inst HQ 3 inference (user-installed weights). 44.1k stereo."""
import os, json, time, subprocess as sp, hashlib, re
from pathlib import Path
import numpy as np

def modelpath():
 p=Path(os.environ.get('ZHENXUV_MDX',Path(__file__).parents[1]/'models/UVR-MDX-NET-Inst_HQ_3.onnx'))
 if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!='317554b07fe1ea5279a77f2b1520a41ea4b93432560c4ffd08792c30fddf9adc':
  raise ValueError('请安装匹配的 MDX Inst HQ 3 权重，参见 docs/M13.6.md')
 return p

def separate(a):
 import onnxruntime as ort
 op=ort.SessionOptions();op.intra_op_num_threads=4
 net=ort.InferenceSession(str(modelpath()),op,providers=['CPUExecutionProvider'])
 n=6144;hop=1024;length=255*hop;edge=24*hop;step=length-2*edge
 w=np.hanning(n+1)[:-1].astype('f')
 padded=np.pad(a,((0,0),(edge,edge+length)),mode='reflect')
 inst=np.zeros_like(a)
 for i in range(0,a.shape[1],step):
  x=padded[:,i:i+length]
  z=np.fft.rfft(np.lib.stride_tricks.sliding_window_view(np.pad(x,((0,0),(n//2,n//2)),mode='reflect'),n,axis=1)[:,::hop,:]*w)
  block=np.stack((z.real,z.imag),axis=1).reshape(1,4,256,-1).transpose(0,1,3,2)[:,:,:3072].astype('f')
  block[:,:,:3]=0
  y=net.run(None,{'input':block})[0][0]
  frames=np.fft.irfft((y[::2]+1j*y[1::2]).transpose(0,2,1),n=n)*w
  b=np.zeros((2,length+n),'f')
  for j in range(256):b[:,j*hop:j*hop+n]+=frames[:,j]
  m=min(step,a.shape[1]-i)
  inst[:,i:i+m]=b[:,n//2+edge:n//2+edge+m]*(1.022/2.25)
 return a-inst,inst

def normalize(s):
 return ''.join(re.findall('[a-z0-9一-鿿]',s.lower()))

def select(passes,duration):
 from difflib import SequenceMatcher
 def chars(words):
  return [(c,t+(u-t)*i/len(normalize(w)),p) for w,t,u,p in words for i,c in enumerate(normalize(w))]
 streams=[chars(p) for p in passes];texts=[''.join(c for c,t,p in row) for row in streams]
 def votes(j):
  row=streams[j];support=[0]*len(row)
  for k,other in enumerate(streams):
   if k==j:continue
   for a,b,size in SequenceMatcher(None,texts[j],texts[k],autojunk=False).get_matching_blocks():
    for i in range(size):
     if abs(row[a+i][1]-other[b+i][1])<.9:support[a+i]+=1
  return support
 candidates=[];output=[]
 for j,row in enumerate(streams):
  v=votes(j)
  for i in range(len(row)):
   for end in range(i+2,min(len(row),i+7)+1):
    t=row[i][1];last=row[end-1][1];letters=texts[j][i:end]
    if not all(v[i:end]) or last-t>4 or any(row[k+1][1]-row[k][1]>1.18 for k in range(i,end-1)):continue
    if len(set(letters))==1 or any(q in letters for q in ('字幕','订阅','谢谢观看','点赞')):continue
    confidence=np.mean([x[2] for x in row[i:end]])
    weight=float(np.mean(v[i:end])+.8*confidence+.24*(end-i)+.04*(j==1))
    candidates.append((weight,j,i,end))
 for weight,j,i,end in sorted(candidates,reverse=True):
  row=streams[j];t=row[i][1];u=min(duration-.06,row[end-1][1]+.86)
  if u-t<.67 or any(not (t>=l['window'][1]+.16 or u<=l['window'][0]-.16) for l in output):continue
  text=texts[j][i:end]
  if len(text)==2 and weight<2.35:continue
  cut=next((k for k in range(2,len(text)-1) if text[k] in '的和又在把与为是到'),len(text)//2)
  split=len(text)>=4 and row[i+cut][1]-t>.28 and u-row[i+cut][1]>.5
  groups=[text[:cut],text[cut:]] if split else [text]
  output.append(dict(phrases=groups,frames=[round(t*30)]+([round(row[i+cut][1]*30)] if split else []),window=[t,u],style='stack' if split else 'solo',y=.35,support_score=round(weight,2)))
  if len(output)>=max(1,round(duration/4)):break
 return sorted(output,key=lambda x:x['window'][0])

def crosscheck(path):
 # A second decoder, not another vote from a pitch-shifted input.
 root=Path(os.environ.get('ZHENXUV_SENSE',Path(__file__).parents[1]/'models/sensevoice'))
 if not (root/'model.int8.onnx').is_file():return None
 import sherpa_onnx
 recognizer=sherpa_onnx.OfflineRecognizer.from_sense_voice(model=str(root/'model.int8.onnx'),tokens=str(root/'tokens.txt'),num_threads=4,language='auto',use_itn=False)
 y=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',path,'-ac','1','-ar','16000','-f','f32le','-']),'<f4')
 stream=recognizer.create_stream()
 stream.accept_waveform(16000,y)
 recognizer.decode_stream(stream)
 result=stream.result
 return dict(text=result.text,tokens=list(result.tokens),timestamps=[float(t) for t in result.timestamps])

def verify(passes,duration,second):
 proposals=select(passes,duration)
 accepted=[]
 if second is None:return []
 sequence=[(c,t) for w,t in zip(second['tokens'],second['timestamps']) for c in normalize(w)]
 for entry in proposals:
  text=''.join(entry['phrases']);a,b=entry['window']
  # Reject loose single words and any clip missing time-local corroboration.
  if len(text)<3:continue
  heard=''.join(c for c,t in sequence if a-.65<=t<=b+.65)
  if text in heard:accepted.append(entry)
 return accepted

def identify(path,y):
 # Exact normalized excerpt match is conservative. Never guess a title from the file name.
 import hashlib
 tags=json.loads(sp.check_output(['ffprobe','-v','error','-show_entries','format_tags=artist,title','-of','json',path])).get('format',{}).get('tags',{})
 key=hashlib.sha256(np.clip(y*32767,-32768,32767).astype('<i2').tobytes()).hexdigest()
 catalog=Path(os.environ.get('ZHENXUV_TRACKS',Path(__file__).parents[1]/'models/tracks.json'))
 hit=json.loads(catalog.read_text('utf8')).get(key) if catalog.is_file() else None
 return dict(pcm_sha256=key,metadata=tags,title=hit.get('title') if hit else tags.get('title'),source='exact' if hit else 'tag' if tags.get('title') else 'unknown')

def english(passes,duration,second):
 if not second:return []
 rows=[[(w.strip(),a,b,p) for w,a,b,p in row if normalize(w)] for row in passes]
 groups=[]
 for w in rows[1]:
  if not groups or w[1]-groups[-1][-1][2]>.38 or (w[0][:1].isupper() and w[0]!='I' and w[0].lower() in {'and','but','there','when','we','if','you','so','then','now','why','let','it','they','she','he','the','my','what','how'}):
   groups.append([])
  groups[-1].append(w)
 out=[]
 for i,g in enumerate(groups):
  a=g[0][1];b=min(duration-.08,g[-1][2]+.15,groups[i+1][0][1] if i+1<len(groups) else duration)
  text=' '.join(w[0] for w in g).strip(' .,!?')
  if len(g)<2 or len(text)>42 or b-a<.85 or min(w[3] for w in g)<.32:continue
  match=normalize(text)
  # Require a complete clause. Never drop an intervening word to meet the line limit.
  other=normalize(second['text'])
  if match not in other and not (len(match)>12 and match.endswith('s') and match[:-1] in other):continue
  if not any(match in normalize(''.join(w[0] for w in rows[k] if a-.7<w[1]<b+.5)) for k in (0,2)):continue
  out.append(dict(phrases=[text],frames=[round(30*a)],window=[a,b],style='solo',y=.65))
 return out


def analyze(path,out):
 from faster_whisper import WhisperModel
 from song import pulse
 start=time.perf_counter()
 a=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',path,'-t','91','-vn','-ar','44100','-ac','2','-f','f32le','-']),'<f4').reshape(-1,2).T
 d=a.shape[1]/44100
 if not 4<=d<=90 or np.max(abs(a))<.001:raise ValueError('需要 4–90 秒有声歌曲')
 voice,inst=separate(a)
 def mono(x,af='anull'):
  return np.frombuffer(sp.check_output(['ffmpeg','-v','error','-f','f32le','-ar','44100','-ac','2','-i','-','-af',af,'-ar','16000','-ac','1','-f','f32le','-'],input=x.T.astype('<f4').tobytes()),'<f4')
 for name,x in [('voice',voice),('instrumental',inst)]:
  sp.run(['ffmpeg','-v','error','-y','-f','f32le','-ar','44100','-ac','2','-i','-','-c:a','pcm_s16le',str(out/(name+'.wav'))],input=x.T.astype('<f4').tobytes(),check=True)
 sep=time.perf_counter()
 model=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=5,local_files_only=True)
 original=mono(a)
 import tunematch
 meta=identify(path,original)
 hit=tunematch.search(original)
 if hit:meta.update(hit)
 def recognize(y,factor=1.):
  seg,info=model.transcribe(y,language=None,beam_size=5,word_timestamps=True,condition_on_previous_text=False,vad_filter=False,initial_prompt=None)
  return [[w.word,round(float(w.start*factor),3),round(float(w.end*factor),3),round(float(w.probability),3)] for l in seg for w in l.words]
 passes=[recognize(mono(a)),recognize(mono(voice,'highpass=f=80,dynaudnorm=f=150:g=5')),recognize(mono(voice,'asetrate=46305,aresample=44100'),1.05)]
 second=crosscheck(out/'voice.wav')
 data=pulse(mono(inst))
 text=(second or {}).get('text','')
 density=(len(re.findall('[一-鿿]',text))+len(re.findall('[a-zA-Z]+',text))*1.55)/d
 ratio=float(np.linalg.norm(inst)/max(.0001,np.linalg.norm(a)))
 data.update(screen=dict(syllable_rate=density,backing_ratio=ratio,reject=bool(density>4.2 or ratio<.19 or re.search('教程|点击|关注我|直播间|点赞|链接|打开软件',text))))
 data.update(duration=d,separation=sep-start,recognition=time.perf_counter()-sep,passes=passes,second=second,identity=meta,auto_lyrics=english(passes,d,second) if len(re.findall('[a-zA-Z]',''.join(w[0] for w in passes[1])))>8 else verify(passes,d,second))
 return data
if __name__=='__main__':
 import sys
 p=Path(sys.argv[2]);p.write_text(json.dumps(analyze(sys.argv[1],p.parent),ensure_ascii=False),'utf8')

