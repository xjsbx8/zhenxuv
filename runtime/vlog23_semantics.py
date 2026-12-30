"""Local visual ranking over sampled evidence. Semantic similarity cannot establish facts."""
import cv2 as cv,numpy as np
from landmark import Vision

def obstruction(frames):
    # Estimate abrupt large low-texture intrusions, not permanently dark scenes.
    ratios=[]
    for frame in frames:
        gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
        tiles=gray.reshape(14,16,9,14)
        smooth=(tiles.std((1,3))<8)
        ratios.append(float(smooth.mean()))
    return min(1.,max(0.,(max(ratios)-min(ratios)-.16)*3.5))

def rank(root,cards,brief,context=None):
    notes=sorted(brief['observations'],key=lambda v:v['id'])
    keys=[v['id'] for v in notes]
    queries=[brief[k] for k in ('topic','tension','turn','ending')]+[v['seen'] for v in notes]
    if context:
        angle=context['angle']
        queries[0]=angle['detail']+' '+brief['topic']
        queries[1]=angle['viewer']+' '+brief['tension']
        queries[2]=brief.get('anchor') or brief['turn']
        queries[3]=angle['ending']+' '+brief['ending']
    if brief.get('decision263'):queries[0]=brief['decision263']['selected']['topic']
    try:vision=Vision([(s,)for s in queries])
    except (ImportError,ValueError,FileNotFoundError) as exc:
        return dict(mode='agent_only',reason=str(exc)[:180])
    imgs=[];boards={}
    for k in keys:
        i=list(cards).index(k)
        b=i//15
        if b not in boards:
            boards[b]=cv.imdecode(np.frombuffer((root/f'board{b}.jpg').read_bytes(),np.uint8),1)
        y,x=divmod(i%15,3)
        tile=boards[b][250*y+26:250*(y+1),378*x:378*(x+1)]
        samples=np.hsplit(tile,3)
        cards[k]['intrusion']=obstruction(samples)
        imgs.extend(samples)
    logits=np.vstack([vision.read(imgs[j:j+6])[1] for j in range(0,len(imgs),6)])
    values=logits.reshape(len(keys),3,-1)
    # Use the middle response across three samples to limit one-frame bias.
    med=np.median(values,axis=1)
    normalized=np.clip((med-med.mean(0))/np.maximum(.012,med.std(0)),-2,2)
    for i,v in enumerate(notes):
        role={'hook':1,'build':1,'pivot':2,'rest':3,'close':3}[v['role']]
        weight=.19*normalized[i,0]+.13*normalized[i,role]+.07*normalized[i,i+4]
        if context and context['mode']=='personal' and v['role']=='pivot':
            weight+=.54*np.clip((med[i,role]-med[:,role].mean())/max(.012,med[:,role].std()),-3,3)
        weight-=1.4*cards[keys[i]]['intrusion']
        cards[keys[i]]['fit']=round(float(weight),4)
        cards[keys[i]]['topic_score']=round(float(med[i,0]),5)
    return dict(mode='uform3',candidates=len(keys),note='图文相关性只用于候选排序，三帧不能证明动作、人物关系或作者感受。')
