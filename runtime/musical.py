"""Joint search over source windows and musical boundaries. No project-specific IDs."""
from statistics import mean
import math

def clip(x):return max(0.,min(1.,x))
def curve(song):
    rows=song['energy_brightness']
    def scale(j):
        v=sorted(x[j] for x in rows)
        lo,hi=v[len(v)//10],v[-1-len(v)//10]
        return [clip((x[j]-lo)/(hi-lo)) if hi>lo else .5 for x in rows]
    energy,bright=scale(1),scale(2)
    return [(.55*u+.25*v+.2*max((b['accent'] for b in song['beats'] if abs(b['t']-row[0]-.25)<.42),default=0),v) for row,u,v in zip(rows,energy,bright)]

def arrange(index,song,subjects,lyrics):
    # Lock even repeated syllables only if the sung grid is close and regular.
    for line in lyrics:
        ts=line['frames']
        if len(ts)>=3 and len(set(line['phrases']))==1 and song['confidence']>.18:
            beats=[round(b['t']*30) for b in song['beats']]
            grids=[beats[k:k+len(ts)] for k in range(len(beats)-len(ts)+1)]
            if grids:
                grid=min(grids,key=lambda g:sum((t-u)**2 for t,u in zip(ts,g)))
                if max(abs(t-u) for t,u in zip(ts,grid))<=12 and grid[-1]+8<line['window'][1]*30 and grid[0]>=line['window'][0]*30:
                    line['frames']=grid
    night_at=min((t for l in lyrics for w,t in zip(l['phrases'],l['frames']) if any(c in w for c in '夜暮晚')),default=float('inf'))
    pool={s['take']:s for s in subjects}
    if not pool or len(pool)!=len(subjects) or not pool.keys()<=index.keys():raise ValueError('需提供不重复的候选素材')
    total=math.floor(song['duration']*30)
    features=curve(song)
    accents={round(b['t']*30):b['accent'] for b in song['beats'] if 10<b['t']*30<total-10}
    anchors=set()
    for line in lyrics:
        ts=line['frames']
        if len(set(line['phrases']))==1 and len(ts)>1:
            anchors.update(ts)
        else:anchors.add(ts[0])
    # Substitute the sung onset for a nearby beat instead of double-cutting.
    cuts=sorted({0,total}|anchors|{k for k in accents if all(abs(k-a)>9 for a in anchors)})
    def part(i,j):
        a=features[i//15:(j+14)//15] or features[-1:]
        power,high=map(mean,zip(*a))
        words=''.join(w for l in lyrics for w,t in zip(l['phrases'],l['frames']) if i-14<=t<j+6)
        return power,high,words
    beams={0:[(0.,(),[],None)]}
    for i in cuts[:-1]:
        if i not in beams:continue
        for j in cuts:
            n=j-i
            if not 12<=n<=115:continue
            power,high,words=part(i,j)
            repeat=any(i<=t<j for l in lyrics if len(l['phrases'])>1 and len(set(l['phrases']))==1 for t in l['frames'])
            ideal=20 if repeat else 78-43*power
            if j==total:ideal=max(ideal,65)
            if i==0:ideal=max(ideal,46)
            night=any(w in words for w in ('夜','灯','月','星'))
            options=[]
            for key,sub in pool.items():
                meta=index[key];dur=meta['duration'];margin=dur-n/30
                if margin<.02:continue
                role=sub['role']
                desc=sub['setting']+sub['subject']
                dusk=any(t in desc for t in ('夜','晚','灯','蓝调','傍晚'))
                daylight=any(t in desc for t in ('阳光','日间','白天','蓝天'))
                light=mean(meta['luma'])/255
                motion=clip(meta['motion']/32)
                strength=.6*motion+.4*clip(meta.get('saturation',90)/160)
                target=.25 if night else .33+.36*high
                cost=abs(strength-power)*1.5+abs(light-target)*1.2
                cost+=max(0,motion-.69)*2.4
                if j>night_at:
                    cost+=3.5*daylight+1.7*(not dusk)+2.8*(light>.43)
                elif i<night_at-85 and night_at!=float('inf') and dusk:cost+=1.15
                if night:cost+=max(0,light-.36)*5
                if repeat and role in ('detail','motion'):cost-=.7
                if any(t in words for t in ('走','起点','出发','路','回到')) and role=='motion':cost-=1
                if any(t in words for t in ('陪','我','你','他')) and role=='person':cost-=1.15
                if (not i or j==total) and role in ('person','wide'):cost-=1.
                if j==total and role=='wide':cost-=.8
                if j==total and light>.45 and any('夜' in ''.join(l['phrases']) for l in lyrics):cost+=1
                if words and any(w in sub['subject'] for w in words if w not in '了一的在我从'):cost-=.6
                if sub.get('mood')=='quiet':cost+=power-.48
                if sub.get('mood')=='lively':cost+=.48-power
                options.append((cost,key,light,role,margin,dusk))
            if not options:continue
            dest=beams.setdefault(j,[])
            base=.46+((n-ideal)/27)**2+.92*sum(i<a<j for a in anchors)-.42*accents.get(j,0)
            for cost,used,seq,prev in beams[i]:
                for local,key,light,role,margin,dusk in options:
                    if key in used:continue
                    if seq and seq[-1]['subject']==pool[key]['subject']:local+=.9
                    continuity=0 if not prev else abs(prev[0]-light)*2+.35*(prev[1]==role)+2.9*(light>prev[0]+.23 and prev[0]<.34)
                    if prev and prev[2] and not dusk:continuity+=2.5
                    if seq and 'related' in index[key]:
                        affinity=index[key]['related'].get(used[-1],0)
                        # Keep an establishing shot, human action and a closing panorama connected.
                        continuity+=2.4*max(0,.65-affinity)+2*max(0,affinity-.85)
                        if role=='person' and prev[1]=='wide':continuity-=.55
                        if role=='motion' and prev[1]=='detail':continuity+=.6
                        if role=='wide' and j==total:continuity-=1.4
                        if role=='detail' and index[key]['category']=='食物' and prev[1]!='person':continuity+=1.4
                    peak=index[key].get('peak')
                    start=round(margin*.45 if peak is None else min(margin-.01,max(0.,peak-n/60)),3)
                    z=pool[key]
                    row=dict(take=key,until_frame=j,start=start,layer='clean',subject=z['subject'],setting=z['setting'],beats=max(1,round(n*song['bpm']/1800)),why=f"{z['role']} · 动势 {power:.2f} / 高频 {high:.2f} · {words or '留白'}")
                    dest.append((cost+base+local+continuity,used+(key,),seq+[row],(light,role,dusk)))
            dest.sort(key=lambda x:x[0])
            beams[j]=dest[:32]
    if not beams.get(total):raise ValueError('可用镜头不足以覆盖音乐，请增加候选或缩短配乐')
    seq=beams[total][0][2]
    at=0
    for s,nxt in zip(seq,seq[1:]):
        j=s['until_frame'];n=j-at;at=j
        if j not in anchors and accents.get(j,0)<.55 and n>=36:
            bridge=min(9,int(nxt['start']*30),n//3)
            if bridge>=5:s.update(bridge=bridge,wipe='water' if any(x in s['setting'] for x in '江海湖水') else 'luma')
    return seq

def titles(entries,total):
    layers=[]
    for l in entries:
        times=l['frames'];start=times[0];end=min(total,round(l['window'][1]*30))
        if len(times)!=len(l['phrases']) or not 1<=len(times)<=4 or not (0<=start<end) or any(not 1<=len(w)<=(42 if w.isascii() else 6) for w in l['phrases']):raise ValueError('歌词分组异常')
        if any(b-a<3 for a,b in zip(times,times[1:])) or times[-1]>end-8 or (layers and start<layers[-1]['end']):raise ValueError('歌词过密或重叠，请合并意群')
        layers.append(dict(begin=start,end=end,phrases=l['phrases'],times=times,style=l['style'],y=l['y']))
    return layers

class Ink:
    def __init__(self,layers,font):
        from PIL import Image,ImageDraw,ImageFont
        import cv2 as cv,numpy as np
        self.parts=[]
        for l in layers:
            count=len(l['times']);y=round(l['y']*1920)
            if not .17<=l['y']<=.73:raise ValueError('歌词超出安全区域')
            for k,(word,t) in enumerate(zip(l['phrases'],l['times'])):
                style=l['style'];last=k==count-1
                if style=='echo':
                    fs=141;cx=540+int((k-(count-1)/2)*195);cy=y+round(60*math.cos(2*k))
                elif style=='stack':
                    fs=136 if last else 82;cx=540+int((k-(count-1)/2)*120);cy=y+int((k-(count-1)/2)*148)
                else:
                    fs=108 if last else 75;cx=540;cy=y
                fs=min(fs,int(850/(len(word)*(.59 if word.isascii() else 1))))
                f=ImageFont.truetype(font,fs)
                try:f.set_variation_by_axes([650])
                except Exception:pass
                w=min(1078,fs*len(word)+72);h=fs+72;im=Image.new('L',(w,h))
                ImageDraw.Draw(im).text((w//2,h//2),word,font=f,anchor='mm',fill=255)
                a=np.asarray(im,dtype='f')/255
                end=l['end'] if style!='solo' or last else l['times'][k+1]
                self.parts.append((t,end,a,cv.GaussianBlur(a,(0,0),6),min(1080-w,max(0,cx-w//2)),min(1920-h,max(0,cy-h//2)),last))
    def draw(self,im,i):
        import cv2 as cv,numpy as np
        for t,end,a,shadow,x,y,last in self.parts:
            if not t<=i<end:continue
            fade=min(1,(i-t+1)/4,(end-i)/5)
            h,w=a.shape;roi=im[y:y+h,x:x+w]
            ink=a*fade
            base=cv.blendLinear(roi,np.zeros_like(roi),1-shadow*fade,shadow*fade)
            roi[:]=cv.blendLinear(base,np.full_like(roi,(161,218,255) if last else (246,249,253)),1-ink,ink)

