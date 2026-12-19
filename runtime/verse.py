"""Phrase-based titles for silent travel films and supplied lyric cues."""
import re,math

def split(text):
    chunks=[p for p in re.split(r'[，。！？、；…\s|]+',text) if p]
    if len(chunks)>1:return chunks
    if not chunks:return []
    text=chunks[0]
    # Prefer natural phrase boundaries over equal character counts.
    for token in ('以后','之前','之后','又','才','已经','还是','变成','慢慢','悄悄','落在','藏在','吹过'):
        n=text.find(token,2)
        if n>=2 and len(text)-n>=2:return [text[:n],text[n:]]
    return [text] if len(text)<=4 else [text[:len(text)//2],text[len(text)//2:]]

def schedule(layer,shot,bpm):
    text=layer['text']
    parts=layer.get('phrases') or split(text)
    if not 1<=len(parts)<=4 or any(not x.strip() for x in parts) or ''.join(parts)!=''.join(re.split(r'[，。！？、；…\s|]+',text)):raise ValueError('按原文切分一至四组短语')
    style=layer['layout']
    if style not in ('spread','vertical','steps','river'):raise ValueError('未知排版')
    if style=='spread' and len(text)>4:raise ValueError('跨主体片名最多四字')
    length=layer['end']-layer['begin']
    times=layer.get('cues')
    if times is None:
        step=1800/bpm
        origin=shot['at']+layer['begin']
        offsets=[0]
        for j in range(1,len(parts)):
            q=round((round(origin/step)+j)*step)-origin
            offsets.append(q)
        times=offsets if offsets[-1]<=length-16 else [round(i*(length-16)/max(1,len(parts)-1)) for i in range(len(parts))]
    if len(times)!=len(parts) or min(times)<0 or any(b-a<4 for a,b in zip(times,times[1:])) or times[-1]>length-14:raise ValueError('短语必须按顺序入场，并留足阅读时间')
    return list(zip(parts,times))

def ease(x):
    return 1-(1-max(0,min(1,x)))**3

class Verse:
    def __init__(self,l,shot,bpm,font):
        from PIL import Image,ImageDraw,ImageFont
        import cv2 as cv,numpy as np
        groups=schedule(l,shot,bpm)
        style=l['layout'];count=len(groups);total=sum(len(t) for t,_ in groups)
        cx=round(l.get('x',.5)*1080);cy=round(l.get('y',.35)*1920)
        self.style=style;self.items=[]
        self.bottom=0
        self.length=l['end']-l['begin']
        self.reflection=l.get('reflect',False)
        self.opacity=l.get('opacity',1.)
        l['starts']=[shot['at']+l['begin']+t for _,t in groups]
        widths=[len(t) for t,_ in groups]
        if style=='spread':
            size=min(385,round(980/(total+.35)))
            widths=[n*size for n in widths]
            gap=round(size*.26)
        elif style=='river':
            size=min(140,round(930/(total+.5)))
            widths=[n*size for n in widths];gap=14
        else:
            size=min(185,int(835/max(widths)));gap=0
        x=cx-(sum(widths)+gap*(count-1))//2
        for i,(words,t) in enumerate(groups):
            vertical=style=='vertical'
            fs=size if not i or style in ('spread','river') else round(size*.67)
            if vertical:fs=min(fs,int(710/len(words)))
            f=ImageFont.truetype(font,fs)
            try:f.set_variation_by_axes([690 if not i else 580])
            except (ValueError,OSError,AttributeError):pass
            width=fs if vertical else len(words)*fs
            height=fs*len(words) if vertical else fs
            if vertical:
                left=cx+round(((count-1)*.5-i)*size*1.02)-width//2
                top=cy-height//2+round((i-(count-1)/2)*size*.75)
            elif style=='steps':
                left=cx-width//2+round((i-(count-1)/2)*size*.96)
                top=cy-height//2+round((i-(count-1)/2)*size*.97)
            else:
                left=x;top=cy-height//2
                if style=='spread':top+=round((i-(count-1)/2)*size*.24)
                x+=widths[i]+gap
            left=max(42,min(1038-width,left));top=max(55,min(1770-height,top))
            im=Image.new('L',(width+64,height+64))
            draw=ImageDraw.Draw(im)
            for j,ch in enumerate(words):
                draw.text((32+fs//2+(0 if vertical else j*fs),32+fs//2+(j*fs if vertical else 0)),ch,font=f,anchor='mm',fill=255)
            glyph=np.asarray(im,dtype='f')/255
            halo=cv.GaussianBlur(glyph,(0,0),max(3,fs*.041))
            self.items.append((glyph,halo,left-32,top-32,t))
            self.bottom=max(self.bottom,top+height)
        if self.reflection:
            self.ry,self.rx=np.mgrid[0:220,0:1080].astype('f')
    def draw(self,im,frame,mask):
        import cv2 as cv,numpy as np
        end=ease((self.length-1-frame)/10)
        if self.reflection:src=np.zeros((1920,1080),'f')
        for j,(a,shadow,x,y,t) in enumerate(self.items):
            if frame<t:continue
            p=ease((frame-t)/10)
            if self.style=='spread':x+=round((1-p)*(1 if j==0 else -1)*114)
            else:y+=round((1-p)*23)
            h,w=a.shape
            x=min(max(0,x),1080-w);y=min(max(0,y),1920-h)
            roi=im[y:y+h,x:x+w]
            alpha=self.opacity*p*end
            if self.reflection:np.maximum(src[y:y+h,x:x+w],alpha*a,out=src[y:y+h,x:x+w])
            if mask is not None:
                cover=mask[y:y+h,x:x+w]
                alpha=alpha*(1-cover*(.24 if self.style=='vertical' else 1.))
            k=alpha*a
            dark=np.minimum(1,alpha*shadow*1.15)
            base=cv.blendLinear(roi,np.zeros_like(roi),1-dark,dark)
            roi[:]=cv.blendLinear(base,np.full_like(roi,(221,247,255)),1-k,k)
        if self.reflection:
            y,x=self.ry,self.rx
            dx=np.sin(y*.18+frame*.14+np.sin(x*.017+y*.04))*(1+y*.071)
            dy=4*np.sin(y*.28-frame*.22+x*.007)+2*np.sin(y*1.22+frame*.19)
            k=cv.remap(src,x+dx,self.bottom-y*.86+dy,cv.INTER_LINEAR)
            k*=np.clip(1-y/220,0,1)*(.55+.23*np.sin(y*.92+frame*.08))
            region=im[self.bottom+6:self.bottom+226]
            k=k[:len(region)]
            region[:]=cv.blendLinear(region,np.full_like(region,(202,235,255)),1-k,k)
