"""Independent decoding and local acoustic evidence for speech edits."""
import re,difflib
def norm(s):
 return re.sub('[^一-鿿a-z0-9]','',s.lower())

def inspect(audio,model,convert,lines):
 import numpy as np
 # Decode with longer context and independent segmentation. Preserve raw repetitions.
 segs,_=model.transcribe(audio,language='zh',beam_size=4,word_timestamps=True,condition_on_previous_text=False,temperature=0)
 words=[[round(w.start,3),round(w.end,3),convert(w.word).strip(),round(w.probability,2)] for seg in segs for w in seg.words if norm(w.word)]
 e=np.sqrt(np.mean(audio[:len(audio)//160*160].reshape(-1,160)**2,axis=1))
 quiet=e<np.clip(np.percentile(e,90)*.115,.002,.015)
 bounds=np.where(np.diff(np.r_[False,quiet,False]))[0].tolist()
 gaps=[[i/100,j/100] for i,j in zip(bounds[::2],bounds[1::2]) if j-i>=6]
 def stream(rows):
  s='';ts=[]
  for row in rows:
   t=norm(row[2]);s+=t;ts.extend([row[0]]*len(t))
  return s,ts+[len(audio)/16000]
 base,_=stream(lines);s,ts=stream(words)
 diff=[dict(at=ts[a],primary=base[i:j],alternate=s[a:b]) for op,i,j,a,b in difflib.SequenceMatcher(None,base,s,autojunk=False).get_opcodes() if op!='equal']
 # Discover false starts independently of text by comparing adjacent acoustic attacks.
 from numpy.lib.stride_tricks import sliding_window_view
 frames=sliding_window_view(audio,400)[::160]
 spectrum=np.abs(np.fft.rfft(frames*np.hanning(400),n=512))[:,2:130].reshape(len(frames),32,4).mean(2)
 f=np.log1p(100*spectrum);f-=f.mean(0)
 f/=np.maximum(np.linalg.norm(f,axis=1,keepdims=True),1e-6)
 attacks=[(round(b*100),round((a+b)*50)) for a,b in gaps]
 echoes=[]
 for i,(start,left) in enumerate(attacks[:-1]):
  for nxt,right in attacks[i+1:i+9]:
   if nxt-start>240:break
   n=min(72,right-start,len(f)-nxt-5)
   if n<17:continue
   scores=[]
   for d in (0.83,1,1.16):
    for shift in range(-5,6):
     idx=nxt+shift+(np.arange(n)*d).astype(int)
     if idx[-1]<len(f):
      scores.append(float((f[start:start+n]*f[idx]).sum(1).mean()))
   if scores and max(scores)>.52:
    echoes.append([left/100,right/100,round(max(scores),3)])
 return dict(words=words,gaps=gaps,differences=diff,echoes=echoes,restarts=repeats(s,ts))
def repeats(s,ts):
 found=[]
 for j in range(2,len(s)):
  for n in range(min(12,j,len(s)-j),1,-1):
   if s[j:j+n] in ('非常','特别','真的','慢慢','谢谢','再见'):continue
   pos=s.rfind(s[j:j+n],max(0,j-n-6),j)
   if pos>=0 and .16<ts[j]-ts[pos]<4 and not any(x[0]<=ts[pos]<x[1] for x in found):
    found.append([ts[pos],ts[j],s[pos:j],s[j:j+n]])
    break
 return found
