"""Local reference library. Store measurements only, never copy imagery or ASR."""
from pathlib import Path
import hashlib, json, os, tempfile
import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT/'MediaIntelligence'/'design19'
REV = '19.2.1'

def fingerprint(im):
    # Ignore frame index on contact sheets and black pillarbox.
    crop = im[15:165,5:103]
    active=np.where(crop.max(axis=(1,2))>16)[0]
    if len(active)>15 and active[0]>10 and active[-1]<140:
        crop=crop[active[0]:active[-1]+1]
    gray = cv.cvtColor(crop, cv.COLOR_BGR2GRAY)
    edges = cv.Canny(gray,60,135)
    b,g,r = cv.split(crop.astype('int16'))
    marks = (r>145)&(r-g>65)&(r-b>55)
    light = (gray>135)&(np.maximum(abs(r-g),abs(r-b))<36)
    # Contiguous light regions distinguish a document from isolated white text.
    paper = cv.morphologyEx(light.astype('uint8'),cv.MORPH_CLOSE,np.ones((2,2),'uint8'))
    stats = cv.connectedComponentsWithStats(paper)[2][1:]
    panels = sum(1 for x,y,w,h,area in stats if gray.size*.035<area<gray.size*.86
                 and area/(w*h)>.75 and w>6 and h>10)
    # Separate fully lit cards from adjacent, deliberately dimmed context.
    lit=cv.morphologyEx(((gray>205)&(light>0)).astype('uint8'),cv.MORPH_CLOSE,np.ones((3,3),'uint8'))
    stats=cv.connectedComponentsWithStats(lit)[2][1:]
    panels=max(panels,sum(1 for x,y,w,h,area in stats if gray.size*.04<area<gray.size*.86
                          and area/(w*h)>.80 and w>6 and h>10))
    region=cv.resize(edges,(98,150))
    zones = [region[y:y+26,x:x+44] for y in (1,41,83) for x in (1,53)]
    return dict(panels=panels, paper=float(light.mean()), dark=float((gray<66).mean()),
                red=float(marks.mean()), noise=float(edges.mean()/255),
                zones=[float(z.mean()/255) for z in zones])

def profile(frames, ident, origin):
    if not frames:
        return None
    rows=[fingerprint(im) for im in frames]
    avg=lambda key:round(float(np.mean([r[key] for r in rows])),4)
    zones=np.mean([r['zones'] for r in rows],axis=0)
    return dict(id=ident, origin=origin, samples=len(rows),
                paper=avg('paper'), dark=avg('dark'), red=avg('red'), noise=avg('noise'),
                panel_share=round(sum(r['panels']>0 for r in rows)/len(rows),3),
                multi_share=round(sum(r['panels']>1 for r in rows)/len(rows),3),
                space=np.round(zones,4).tolist())

def store(item,folder=LIB):
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder,delete=False,mode='w',encoding='utf8') as f:
        json.dump(item,f,ensure_ascii=False,indent=2)
    os.replace(f.name,folder/(item['id']+'.json'))

def learn(teacher,examples,measured,folder=LIB):
    allowed={m['id'] for m in measured if not m.get('pedagogical_only') and m.get('replay_of') is None}
    pages={}
    result=[]
    for example in examples:
        if example['id'] not in allowed: continue
        frames=[]
        for i in example['frames']:
            page=i//100
            if page not in pages:
                path=teacher/f'ref{page}.jpg'
                if not path.is_file():continue
                pages[page]=cv.imdecode(np.frombuffer(path.read_bytes(),np.uint8),1)
            im=pages[page]
            if im is None:continue
            x,y=i%10*108,i%100//10*176
            frame=im[y:y+176,x:x+108]
            if frame.shape==(176,108,3):frames.append(frame)
        if not frames:continue
        ident=hashlib.sha256(REV.encode()+b''.join(im.tobytes() for im in frames)).hexdigest()[:24]
        row=profile(frames,ident,'reference')
        store(row,folder)
        result.append(dict(row,demo=example['id']))
    return result

def candidates(current,folder=LIB):
    # Freeze a bounded snapshot in index.json so new projects cannot change approved edits.
    seeds=json.loads((ROOT/'presets/design19.json').read_text('utf8'))
    rows=list(current)+seeds
    seen={r['id'] for r in rows}
    for path in sorted(folder.glob('*.json'),key=lambda p:(-p.stat().st_mtime_ns,p.name)) if folder else []:
        if len(seen)>=len(current)+len(seeds)+48:break
        if path.stem in seen:continue
        try:
            row=json.loads(path.read_text('utf8'))
            if not isinstance(row,dict) or row.get('id')!=path.stem or len(row['space'])!=6:continue
            if not all(isinstance(x,(int,float)) and 0<=x<=1 for x in
                       [row[k] for k in ('paper','noise','red','dark','panel_share','multi_share')]+row['space']):continue
            rows.append(dict(row,origin='library'))
            seen.add(path.stem)
        except (OSError,ValueError,KeyError,TypeError):continue
    return rows

def select(rows, intent, demo, target):
    def cost(r):
        # Match the actual target, not a theme attached to a filename.
        paper={'evidence':.42,'compare':.24,'quiet':0,'lead':.03}[intent]
        error=abs(r['panel_share']-min(1,paper*2))*.65+abs(r['paper']-paper)*.55
        if intent=='compare':error-=.53*r['multi_share']
        if intent=='evidence':error+=.6*r['multi_share']
        error+=.36*abs(r['dark']-target['dark'])+.7*abs(r['noise']-target['noise'])
        if r.get('demo')==demo and demo is not None:error-=.26
        if r['origin']=='reference':error-=.09
        return round(error,5),r['id']
    return min(rows,key=cost)


