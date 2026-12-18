"""Original editorial illustrations for vertical portrait compositions."""
import math,re

MOTIFS=('auto','shield','chat','clock','search','none')
def choose(request,words):
    if request not in MOTIFS:raise ValueError('不支持的语义图形')
    if request!='auto':return request
    for pattern,name in [('防甩锅|保护|隐私|保密|防护|守护|安全|防骗','shield'),
                          ('什么时候|时间|几点|时刻|时钟|小时|分钟|秒钟|多久|倒计时|超时','clock'),
                          ('搜索|查找|查询|检索|搜一下|找回','search'),
                          ('没.{0,3}发过|消息|聊天|对话|沟通|回复|微信|短信','chat')]:
        if re.search(pattern,words):return name
    return 'none'

def scene(layer,W,H):
    from PIL import Image,ImageDraw,ImageFilter
    from math import sin,cos,pi
    graphic=layer['graphic']
    art=Image.new('RGBA',(W,H))
    if graphic=='none':return art
    bright=layer['style'] in ('paper','amber')
    # Draw the dial / concentric ripples behind the subject, separate from the lettering.
    pen=ImageDraw.Draw(art)
    col=(101,53,23) if bright else (177,234,255)
    cx,cy=W*.5,H*.441
    def radial(a,d):
        return cx+W*d*cos(a),cy+W*d*sin(a)
    if graphic=='clock':
        for i in range(120):
            a=i*pi/60
            heavy=i%10==0
            pen.line((radial(a,.545),radial(a,.465 if heavy else .51 if i%2==0 else .53)),fill=col+(182 if heavy else 80,),width=max(1,int(W*(.006 if heavy else .002))))
        for r in (.557,.565):
            pen.ellipse((cx-W*r,cy-W*r,cx+W*r,cy+W*r),outline=col+(64,),width=max(1,W//600))
    elif graphic=='shield' or graphic=='search':
        for r in (.475,.49,.555,.640):
            pen.ellipse((cx-W*r,cy-W*r,cx+W*r,cy+W*r),outline=col+(56 if r==.49 else 29,),width=max(1,W//520))
    # Large icon canvas in design units, then downsample to the output resolution.
    size=600
    icon=Image.new('RGBA',(size,size))
    d=ImageDraw.Draw(icon)
    white='#fffdf4'
    dark='#102349'
    if graphic=='shield':
        import numpy as np
        def shield(m,top):
            return [(300,top),(560-m,119+m//2),(552-m,290),(531-m,360),(494-m,424),(436-m//2,487-m//2),(366,537-m),(300,569-m),(234,537-m),(164+m//2,487-m//2),(106+m,424),(69+m,360),(48+m,290),(40+m,119+m//2)]
        d.polygon([(x,y+14)for x,y in shield(0,24)],fill='#0b3f90')
        d.polygon(shield(0,24),fill=white)
        mask=Image.new('L',(size,size))
        ImageDraw.Draw(mask).polygon(shield(32,58),fill=255)
        y,x=np.mgrid[:600,:600]
        t=np.clip((.28*x+.91*y)/620,0,1)[:,:,None]
        grad=(1-t)*np.array([83,241,251])+t*np.array([0,63,219])
        icon.paste(Image.fromarray(grad.astype('uint8')),(0,0),mask)
        d.polygon([(300,58),(518,139),(508,284),(478,361),(417,435),(300,533)],fill='#1076ed')
        d.line([(155,270),(252,365),(435,181)],fill=white,width=62,joint='curve')
        for x,y in [(155,270),(252,365),(435,181)]:d.ellipse((x-30,y-30,x+30,y+30),fill=white)
    elif graphic=='chat':
        d.rounded_rectangle((123,148,569,454),radius=101,fill=dark)
        d.polygon([(376,449),(519,527),(496,426)],fill=dark)
        d.rounded_rectangle((24,54,499,389),radius=114,fill=white)
        d.polygon([(95,332),(66,465),(234,374)],fill=white)
        for x in (141,261,381):d.ellipse((x-35,187,x+35,257),fill=dark if bright else '#1558cf')
    elif graphic=='clock':
        d.ellipse((27,40,573,586),fill=dark)
        d.ellipse((21,18,575,572),fill=white)
        d.ellipse((45,42,551,548),outline='#bfdcf8',width=8)
        for i in range(12):
            a=i*pi/6
            d.line([(298+cos(a)*224,295+sin(a)*224),(298+cos(a)*195,295+sin(a)*195)],fill=dark,width=17)
        d.line([(194,214),(298,295),(403,172)],fill=dark,width=38,joint='curve')
        d.line([(280,256),(366,448)],fill='#f6512e',width=11)
        d.ellipse((270,267,326,323),fill=dark)
        d.ellipse((287,284,309,306),fill=white)
    elif graphic=='search':
        d.line([(345,348),(527,530)],fill=dark,width=115)
        d.line([(345,348),(527,530)],fill='#ffc636',width=86)
        d.ellipse((18,15,463,460),fill='#84dbff',outline=white,width=49)
        d.arc((115,105,357,350),188,268,fill=white,width=25)
    icon=icon.rotate(10 if graphic!='clock' else -8,resample=Image.Resampling.BICUBIC,expand=True)
    icon=icon.crop(icon.getbbox())
    iw=int(W*.20)
    ih=round(iw*icon.height/icon.width)
    icon=icon.resize((iw,ih),Image.Resampling.LANCZOS)
    x,y=round(.053*W),round(H*.113-ih/2)
    shadow=Image.new('RGBA',icon.size,(9,20,42,0))
    shadow.putalpha(icon.getchannel('A').filter(ImageFilter.GaussianBlur(iw*.044)).point(lambda p:p*.30))
    art.alpha_composite(shadow,(x+int(iw*.024),y+int(iw*.046)))
    art.alpha_composite(icon,(x,y))
    return art
