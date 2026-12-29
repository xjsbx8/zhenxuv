"""Local UForm visual ranking, no supplied labels or cut points."""
import json,os
from pathlib import Path
import numpy as np
import cv2 as cv

# General travel vocabulary, independent of the footage.
labels=[
('a mountain range in the wilderness','远山','wide'),('a scenic landscape with trees and green hills','山林','wide'),
('a lake with reflections and trees','湖畔','wide'),('beach with waves and sea','海边','wide'),
('night view of illuminated city skyline','城市夜景','wide'),('sunset over a city','傍晚','wide'),
('urban city street with people walking','街道','motion'),('a moving train or car on the road','路途','motion'),
('tourists walking on a hiking trail','旅途行人','person'),('a person sightseeing outdoors','户外旅人','person'),
('historic temple or traditional architecture','建筑','wide'),('travelers with luggage at the airport','旅客','motion'),
('aerial photo of a city skyline','城景','wide'),('a close up of flowers and leaves','花叶','detail'),
('a close up of food on a plate','食物','detail'),('an animal in nature','动物','detail'),
('a tourist taking a selfie outdoors','户外自拍','person'),('a boat on the water','船','motion'),
('a person talking to the camera indoors','室内口播','skip'),('indoor office room or apartment','室内','skip'),
('a closeup of a computer screen','屏幕','skip'),('abstract blurry image out of focus','模糊','skip'),
('a hand holding a phone','手机','skip'),('a dark blank wall','空镜','skip')]
def unit(x):return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1e-7)
class Vision:
 def __init__(self,vocabulary=None):
  import onnxruntime as ort
  from tokenizers import Tokenizer
  root=os.environ.get('ZHENXUV_UFORM')
  search=[Path(root)] if root else (Path.home()/'.cache/huggingface/hub').glob('models--unum-cloud--uform3-image-text-multilingual-base/snapshots/*')
  required=('image_encoder.onnx','text_encoder.onnx','config.json','tokenizer.json')
  d=next((d for d in search if all((d/f).is_file() for f in required)),None)
  if d is None:raise ValueError('缺少 UForm3 模型，请将 ZHENXUV_UFORM 指向包含图文编码器的完整模型目录')
  op=ort.SessionOptions();op.intra_op_num_threads=3
  self.im=ort.InferenceSession(str(d/'image_encoder.onnx'),op,providers=['CPUExecutionProvider'])
  txt=ort.InferenceSession(str(d/'text_encoder.onnx'),op,providers=['CPUExecutionProvider'])
  tok=Tokenizer.from_file(str(d/'tokenizer.json'));tok.enable_padding(length=50,pad_id=1);tok.enable_truncation(max_length=50)
  z=tok.encode_batch([s[0] for s in (vocabulary or labels)])
  self.q=unit(txt.run(['embeddings'],dict(input_ids=np.array([r.ids for r in z],'i'),attention_mask=np.array([r.attention_mask for r in z],'i')))[0])
  info=json.loads((d/'config.json').read_text())['image_encoder']
  self.mean=np.array(info['normalization_means'],'f');self.std=np.array(info['normalization_deviations'],'f')
 def read(self,frames):
  x=np.stack([cv.resize(a,(224,224),interpolation=cv.INTER_AREA)[:,:,::-1] for a in frames]).astype('f')/255
  feat=unit(self.im.run(['embeddings'],{'images':((x-self.mean)/self.std).transpose(0,3,1,2)})[0])
  return feat,feat@self.q.T
def describe(index):
 v=Vision();subjects=[];vectors=[]
 for key,item in index.items():
  frames=np.load(item.pop('vision'))
  emb,s=v.read(frames)
  avg=s.mean(0);order=avg.argsort()[::-1];idx=order[0]
  _,subject,role=labels[idx];vec=unit(emb.mean(0))
  item.update(category=subject,top=[(labels[i][1],round(float(avg[i]),3)) for i in order[:3]])
  if role=='skip' or max(item['luma'])<19 or min(item['luma'])>238:continue
  if any(float(vec@b)>.956 for b in vectors):continue
  vectors.append(vec)
  # Prefer a sharp window with stable exposure near a representative frame.
  sharp=np.array([cv.Laplacian(cv.cvtColor(f,cv.COLOR_BGR2GRAY),cv.CV_32F).var() for f in frames])
  clarity=np.clip(sharp/150,0,1)
  scores=s[:,idx]+.045*clarity-.00038*abs(np.array(item['luma'])-120)
  j=int(np.argmax(scores[1:-1]))+1
  item['peak']=item['samples'][j]
  setting=('夜色' if np.mean(item['luma'])<63 else '')+subject
  subjects.append(dict(take=key,role=role,subject=subject,setting=setting,mood='lively' if item['motion']>19 else 'quiet'))
 return subjects

