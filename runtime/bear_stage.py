"""Original illustrated bear. Articulated shoulders, gaze, brow, jaw and prop grips.
Coordinates in the 1080 x 1920 master. Never edit the speaker's face or voice.
"""
import math
from functools import lru_cache
from math import sin,cos,pi
import numpy as np
import cv2 as cv
AA=cv.LINE_AA

def lim(t):return min(1.,max(0.,t))
def smooth(t):
    k=lim(t)
    return k*k*(3-2*k)
def pulse(t,c,s):return math.exp(-((t-c)/s)**2)
def col(s):return tuple(bytes.fromhex(s.lstrip('#'))[::-1])
def point(x,y):return (round(x),round(y))
def disk(im,x,y,w,h,c):
    cv.ellipse(im,point(x,y),(max(1,round(w)),max(1,round(h))),0,0,360,col(c)+(255,),-1,AA)
def line(im,x,y,u,v,c,k=4):
    cv.line(im,point(x,y),point(u,v),col(c)+(255,),k,AA)
def bezier(im,x,y,mx,my,u,v,c,k=6):
    t=np.linspace(0,1,22)
    pts=np.array([(1-t)**2*a+2*t*(1-t)*b+t**2*d for a,b,d in [(x,mx,u),(y,my,v)]]).T
    cv.polylines(im,[np.rint(pts).astype('int32')],False,col(c)+(255,),k,AA)
def rect(im,x,y,w,h,r,c):
    x,y,w,h,r=map(round,(x,y,w,h,r))
    cv.rectangle(im,(x+r,y),(x+w-r,y+h),col(c)+(255,),-1)
    cv.rectangle(im,(x,y+r),(x+w,y+h-r),col(c)+(255,),-1)
    for a in [x+r,x+w-r]:
        for b in [y+r,y+h-r]:disk(im,a,b,r,r,c)

def stamp(im,a,x,y):
    h,w=a.shape[:2];x,y=point(x-w*.5,y-h*.5)
    x0,y0=max(0,x),max(0,y)
    x1,y1=min(im.shape[1],x+w),min(im.shape[0],y+h)
    if x1<=x0 or y1<=y0:return
    roi=im[y0:y1,x0:x1];obj=a[y0-y:y1-y,x0-x:x1-x]
    alpha=obj[:,:,3]
    if im.shape[2]==4:
        fg=obj.copy()
        cv.copyTo(fg,(alpha>115).astype('uint8'),roi)
    else:
        m=cv.cvtColor(alpha,cv.COLOR_GRAY2BGR)
        roi[:]=cv.add(cv.multiply(roi,cv.bitwise_not(m),scale=1/255),cv.multiply(obj[:,:,:3],m,scale=1/255))
def place(im,a,x,y,angle=0,scale=1):
    if scale<=.015:return
    if abs(angle)<.03 and abs(scale-1)<.001:return stamp(im,a,x,y)
    h,w=a.shape[:2]
    M=cv.getRotationMatrix2D((w*.5,h*.5),angle,scale)
    dims=np.ceil(np.abs(M[:,:2])@np.array([w,h])+2).astype(int)
    M[:,2]+=(dims-[w,h])*.5
    stamp(im,cv.warpAffine(a,M,tuple(dims),flags=cv.INTER_LINEAR),x,y)

@lru_cache(75)
def oval(w,h,color,material):
    y,x=np.ogrid[-h-3:h+4,-w-3:w+4]
    x=x.astype('float32')/w;y=y.astype('float32')/h
    r=np.sqrt(x*x+y*y);z=np.sqrt(np.maximum(0,1-r*r))
    lamp=np.maximum(0,-.35*x-.66*y+.68*z)
    gloss=np.maximum(0,-.31*x-.41*y+.85*z)**18
    grain=np.random.default_rng(w*31+h).standard_normal(r.shape,dtype='float32')
    edge=(1-r)*min(w,h)
    if material=='fur':
        f=grain*.65+np.roll(grain,1,axis=0)*.32+np.roll(grain,2,axis=0)*.15
        light=.78+.30*lamp-.105*y+.072*f
        edge+=1.05*f
        glow=12*gloss
    elif material=='glass':
        light=.70+.38*lamp-.14*y
        glow=69*gloss
    elif material=='shade':
        light=1;glow=0
        edge=np.maximum(0,1-r**2)**2*.70-.5
    else:
        light=.70+.40*lamp-.105*y+.016*grain;glow=12*gloss
    rim=48*(1-z)**3*np.maximum(0,.25+x*.72-y*.42)
    channels=[np.clip(v*light+glow+rim,0,255) for v in col(color)]
    return np.dstack([*channels,np.clip(edge+.5,0,1)*255]).astype('uint8')
def ball(im,x,y,w,h,c,mat='fur',angle=0):
    place(im,oval(round(w),round(h),c,mat),x,y,angle)
def sparkle(im,x,y,r,color='fff9da'):
    t=np.linspace(0,2*pi,68)
    pts=np.array([x+r*np.cos(t)**3,y+1.25*r*np.sin(t)**3]).T
    cv.fillPoly(im,[np.rint(pts).astype('int32')],col(color)+(255,),AA)

FUR='dd924d';BLUE='3166ec';INK='2a1920';EYE='151729'
@lru_cache(1)
def face_base():
    a=np.zeros((702,832,4),np.uint8)
    for k in [-1,1]:
        x=416+k*258
        ball(a,x,153,124,124,FUR)
        ball(a,x,157,85,85,'99492c')
        ball(a,x,165,69,69,'faab76')
    ball(a,416,361,347,298,FUR)
    # Soft local cheek bloom in the nap.
    for k in [-1,1]:
        x=416+k*226
        y,u=np.ogrid[-58:59,-78:79]
        g=np.clip(1-(y/58)**2-(u/78)**2,0,1)**2
        p=a[427-58:427+59,x-78:x+79,:3]
        p[:]=p*(1-g[:,:,None]*.53)+np.array(col('ff7852'))*g[:,:,None]*.53
    ball(a,390,72,24,57,FUR,'fur',29)
    ball(a,427,71,23,56,FUR,'fur',-14)
    return a

def face(gx,gy,open_eye,brow,mood,jaw,wide,roundness,teeth=0,tongue=0):
    a=face_base().copy()
    dx=round(26*gx);dy=round(20*gy)
    for k in [-1,1]:
        x=416+k*153+dx
        y=349+dy
        ink=col('24212b')+(255,)
        line(a,x+k*105,y-12,x+k*181,y-35,'3e2731',12)
        disk(a,x,y,106,101,'bb774b')
        disk(a,x,y-3,104,97,'e5a768')
        # Warm translucent lenses.
        roi=a[y-100:y+101,x-106:x+107,:3]
        roi[:]=cv.addWeighted(roi,.63,face_base()[y-100:y+101,x-106:x+107,:3],.37,0)
        cv.ellipse(a,(x,y),(107,101),0,0,360,ink,11,AA)
        cv.ellipse(a,(x,y),(108,102),0,187,331,col('94664d')+(255,),3,AA)
        cv.ellipse(a,(x,y),(91,85),0,207,239,col('fff0d6')+(255,),6,AA)
        line(a,x-49,y-66,x-42,y-72,'fff7dd',4)
        px=x+gx*35;py=y+gy*29
        high=44*open_eye
        if high>7:
            ball(a,px,py,34,45,EYE,'glass') if high>=43 else stamp(a,cv.resize(oval(34,45,EYE,'glass'),(74,round(high*2+4))),px,py)
            disk(a,px-9,py-high*.39,8,min(8,high*.22),'fffdf7')
            disk(a,px+12,py+high*.32,3,3,'ffd290')
        else:bezier(a,px-32,py,px,py+11,px+32,py,EYE,7)
        h=y-143-brow*21+k*9*gx
        slope=k*mood*23
        bezier(a,x-41,h-slope,x,h-18,x+41,h+slope,'663720',15)
    bezier(a,416+dx-44,346+dy,416+dx,325+dy,416+dx+44,346+dy,EYE,10)
    x=416+round(dx*1.3);y=470+dy
    ball(a,x,y,144,111,'ffdfb1')
    ball(a,x,y-59,61,40,'351e25','glass')
    disk(a,x-18,y-74,15,5,'c69884')
    line(a,x,y-24,x,y+11,INK,6)
    # A deformable lip contour, with the tongue and incisors clipped to its interior.
    w=round(39+23*wide-16*roundness)
    h=round(4+jaw*35)
    tx=np.linspace(-1,1,49)
    profile=np.maximum(0,1-tx*tx)**(.8-.34*roundness)
    cy=y+18+max(0,h-6)*.68+tx**2*(mood*7-4+roundness*3)
    upper=cy-h*profile
    lower=cy+h*profile
    xx=x+w*tx
    pts=np.vstack([np.column_stack((xx,upper)),np.column_stack((xx,lower))[::-1]])
    cv.fillPoly(a,[np.rint(pts).astype(np.int32)],col('321625')+(255,),AA)
    if jaw>.08:
        for sign,amt,clr in [(1,tongue,'ee797f'),(-1,teeth,'fff8e9')]:
            if amt<.08:continue
            rim=lower if sign==1 else upper
            shape=np.clip(1-(tx/.76)**4,0,1)
            inner=rim-sign*np.minimum(h*1.05,(5+h*.78)*amt)*shape
            use=np.abs(tx)<.76
            pts=np.vstack([np.column_stack((xx[use],rim[use]-sign*1.4)),
                           np.column_stack((xx[use],inner[use]))[::-1]])
            cv.fillPoly(a,[np.rint(pts).astype(np.int32)],col(clr)+(255,),AA)
    return a

@lru_cache(1)
def torso():
    a=np.zeros((780,820,4),np.uint8)
    ball(a,410,425,342,406,BLUE,'cloth')
    for k in [-1,1]:ball(a,410+k*86,141,71,112,'fff3da','cloth',-k*42)
    ball(a,410,255,38,115,'ff9c35','cloth',4)
    ball(a,410,154,46,44,'f47f27','glass')
    return a

@lru_cache(1)
def phone():
    a=np.zeros((353,208,4),np.uint8)
    rect(a,5,5,196,341,37,'1b2135')
    rect(a,9,8,187,329,32,'9baac8')
    rect(a,13,11,180,322,30,'3f4d72')
    rect(a,21,21,93,93,22,'5d6c91')
    for x,y in [(47,48),(47,89),(89,68)]:
        ball(a,x,y,19,19,'111625','glass')
        disk(a,x-6,y-5,4,4,'8fafff')
    disk(a,89,37,8,8,'fff1c4')
    sparkle(a,103,192,24,'c0d3ff')
    return a

@lru_cache(4)
def card(index):
    a=np.zeros((296,240,4),np.uint8)
    rect(a,2,3,236,290,35,'d2cbe2')
    rect(a,3,1,234,282,34,'fffdf3')
    rect(a,15,15,210,199,24,['ffbb44','82d5cb','ff998a'][index])
    if index==0:
        # Film frame with a sculpted play key and a coral bookmark.
        ball(a,120,112,68,68,'fff9da','glass')
        cv.fillConvexPoly(a,np.int32([[104,79],[104,145],[153,112]]),col('ff6a48')+(255,),AA)
        cv.fillPoly(a,[np.int32([[171,1],[204,1],[204,65],[187,52],[171,65]])],col('ef4653')+(255,),AA)
    else:
        disk(a,145,70,29,29,'fff6cb')
        cv.fillPoly(a,[np.int32([[16,171],[88,84],[154,179],[184,132],[224,177],[224,194],[215,208],[25,208],[16,197]])],col('346bac')+(255,),AA)
    rect(a,24,233,122,10,4,'334567')
    rect(a,24,253,77,7,3,'9ea6ba')
    return a

@lru_cache(2)
def studio(warm):
    y,x=np.ogrid[0:1920,0:1080]
    k=np.clip(1-((x-478)/1050)**2-((y-770)/1280)**2,0,1).astype('float32')
    c,d=('4759bc','bbbaff') if not warm else ('337bb9','a0e9ee')
    a=np.dstack([u+(v-u)*k for u,v in zip(col(c),col(d))]).astype('uint8')
    # Soft spot on the cyc, recessed elliptical arcs.
    b=a.copy()
    for r in (778,955,1140):
        cv.ellipse(b,(540,1100),(r,r),0,0,360,col('f3ffff'),4,AA)
    for xx,yy,rad in [(124,688,24),(872,319,19),(969,912,30),(117,369,8),(812,560,9),(907,1146,8)]:
        sparkle(b,xx,yy,rad)
    return cv.addWeighted(a,.66,b,.34,0)


@lru_cache(1)
def message():
    a=np.zeros((194,300,4),np.uint8)
    rect(a,7,10,284,148,52,'249c79')
    rect(a,7,3,284,145,52,'51e3ae')
    cv.fillConvexPoly(a,np.int32([[200,143],[253,182],[246,132]]),col('51e3ae')+(255,),AA)
    for x in (85,150,215):ball(a,x,76,17,17,'fff9de','glass')
    return a

def stroke(t):
    # Quintic ease has continuous velocity and acceleration at both ends.
    t=lim(t)
    return t*t*t*(10+t*(-15+6*t))

def response(t,center,span):
    u=(t-center)/span
    return math.exp(-u*u*.55)*math.sin(u*2.55)

def paw(im,x,y,side,pads=False):
    ball(im,x,y,76,82,FUR,'fur',-side*22)
    if pads:
        ball(im,x,y+10,39,33,'914b35')
        for j in [-1,0,1]:ball(im,x+32*j,y-39+abs(j)*10,12,14,'8e4932')
def arm(im,side,x,y,torso_x,dy):
    # Solve the elbow on the outside of the shoulder-wrist triangle.
    sx=torso_x+212*side;sy=1150+dy
    dx=x-sx;dy0=y-sy;d=max(1,math.hypot(dx,dy0))
    bend=min(162,math.sqrt(max(0,203**2-(d*.5)**2)))
    ex=(sx+x)/2+side*bend*(-dy0)/d
    ey=(sy+y)/2+side*bend*dx/d
    if ey<sy:ey=sy+max(36,bend*.46)
    ex=torso_x+side*min(382,max(273,abs(ex-torso_x)))
    for ax,ay,bx,by in [(sx,sy,ex,ey),(ex,ey,x,y)]:
        angle=math.degrees(math.atan2(bx-ax,by-ay))
        part=oval(89,169,BLUE,'cloth')
        height=round(math.hypot(bx-ax,by-ay))+148
        place(im,cv.resize(part,(179,height)),(ax+bx)/2,(ay+by)/2,angle)
    angle=math.degrees(math.atan2(x-ex,y-ey))
    distance=max(1,math.hypot(ex-x,ey-y))
    cuff=min(66,distance*.6)
    ball(im,x+(ex-x)*cuff/distance,y+(ey-y)*cuff/distance,82,42,'fff6dd','cloth',angle)

def lens(im,x,y,hx,hy):
    dx=hx-x;dy=hy-y;le=math.hypot(dx,dy)
    a,b=point(x+dx*128/le,y+dy*128/le)
    line(im,a,b,hx,hy,'24264b',47)
    line(im,a-5,b,hx-5,hy,'ffc560',30)
    ring=point(x,y)
    patch=cv.getRectSubPix(im,(234,234),(max(0,min(im.shape[1]-1,ring[0])),ring[1]))
    zoom=cv.resize(patch,(296,296))
    mask=np.zeros((296,296,4),np.uint8)
    mask[:,:,:3]=cv.addWeighted(zoom,.91,np.full_like(zoom,(255,255,175)),.09,0)
    circular=np.zeros((296,296),np.uint8)
    cv.circle(circular,(148,148),145,255,-1,AA)
    mask[:,:,3]=circular
    stamp(im,mask,x,y)
    cv.circle(im,ring,146,col('20264a'),22,AA)
    cv.circle(im,ring,146,col('ffbc38'),12,AA)
    cv.ellipse(im,ring,(124,124),0,207,246,col('ffffff'),9,AA)
    cv.ellipse(im,ring,(135,135),0,30,83,col('91dded'),3,AA)

def draw(dst,layer,n,phoneme,full=True):
    age=n-layer['start'];length=layer['end']-layer['start']
    t=age/length;sec=age/30
    action=layer['action']
    beat=lim((layer['beat']-layer['start'])/length)
    jaw,wide,roundness,teeth,tongue=(*phoneme,0.,0.)[:5] if layer['speaks'] else (0,.25,0,0,0)
    new_scene=layer['pose']=='story'
    if new_scene:
        if layer.get('pickup') and t<.38:
            mix=stroke(t/.38)
            cv.addWeighted(studio(False),1-mix,studio(True),mix,0,dst)
        else:dst[:]=studio(action!='lose')
    # Eye saccades precede changes of direction. Use a faster close than reopen.
    when={'scroll':.31,'find':.44,'lose':.12,'deny':.19,'send':.61}.get(action,.71)
    mid=round(length*when)
    blink=1-.98*pulse(age,mid,.99 if age<mid else 1.62)
    breath=sin(n*.098)*3.1+sin(n*.053)*1.45
    x=540;dy=breath
    gaze=0;gy=0;brow=.1;mood=0;tilt=0;eyes=1
    props=[];loupe=None;device=None;hands=False
    left=(209,1114);right=(871,1114)
    if action=='send':
        contact=max(.29,min(.60,beat))
        lift=stroke((t-.01)/.32)
        press=pulse(t,contact,.052)
        launch=stroke((t-contact)/.32)
        watch=stroke((t-contact+.05)/.24)
        rebound=response(t,contact,.12)
        gaze=.37-.80*watch;gy=.83-1.64*watch
        tilt=-5+8*stroke((t-contact-.02)/.33)-1.4*rebound
        dy+=12-17*lift+6*press-12*watch
        brow=.15+.73*watch;eyes=.86+.14*watch
        cx=554-26*lift+5*rebound;cy=1214-84*lift+13*press+18*watch
        device=(cx,cy,-11+9*lift+2*rebound)
        left=(cx-108,cy+26)
        right=(cx+107-36*press,cy+8-57*pulse(t,contact-.07,.1)+12*rebound)
        if launch:
            props=[(message(),cx-178*launch,cy-848*launch+16*response(t,contact+.31,.09),-9*launch,.2+.86*launch)]
    elif action=='deny' and layer.get('dialogue'):
        # The hand still gripping the phone trails the shoulders; the other paw turns out.
        refusal=max(.22,min(.47,beat))
        prep=stroke((t-.02)/.15)
        lift=stroke((t-refusal+.08)/.32)
        release=stroke((t-.72)/.31)
        k=lift-.68*release
        shake=response(t,refusal+.10,.205)
        gaze=.65*prep-1.30*stroke((t-refusal+.09)/.17)+.68*stroke((t-.61)/.2)
        gy=.44-.67*prep+.39*release
        tilt=-6.5*shake+6*k-3*prep
        dy+=9*prep-34*k+4*shake
        brow=.85*k+.19;eyes=1+.13*k;mood=.88*k
        cx=435-150*k;cy=1138+54*k-12*release
        device=(cx,cy,-9+22*k)
        left=(cx-96,cy+20)
        right=(694+171*k+16*shake,1175-244*k+18*response(t,refusal+.23,.12))
        hands=True
    elif action=='scroll':
        t=lim(t+.46-max(.33,min(.60,beat)))
        lift=smooth((t-.18)/.22)
        flick=stroke((t-.41)/.22)
        surprise=pulse(t,.64,.13)
        gaze=.41-.95*stroke((t-.41)/.17);gy=.96-1.95*stroke((t-.47)/.27)
        tilt=-6+10*stroke((t-.49)/.31)+1.6*response(t,.71,.14)
        dy+=22-37*lift-16*surprise
        brow=.2+.94*surprise;eyes=.83+.37*surprise
        cx=563-36*lift+23*flick;cy=1190-70*lift+15*math.sin(t*8)
        device=(cx,cy,-10+13*lift-9*flick)
        left=(cx-114,cy+19)
        right=(cx+115+30*pulse(t,.57,.09),cy+72-135*pulse(t,.535,.088))
        for j in range(3):
            v=smooth((t-.40-.075*j)/.27)
            if v>0:
                props.append((card([1,2,0][j]),cx+(j-1)*286*v,cy-(787-abs(j-1)*59)*v-30*pulse(v,.83,.17),-18+j*18,.12+.72*v))
    elif action=='lose':
        shock=pulse(t,max(.28,min(.57,beat)),.14)
        slip=smooth((t-max(.15,min(.32,beat-.11)))/.43)
        reach=pulse(t,.48,.21)
        gaze=-.52+1.32*stroke((t-.18)/.39);gy=-.93+1.35*stroke((t-.2)/.42)
        tilt=5-16*stroke((t-.29)/.48)+2*response(t,.68,.16);dy+=18-39*shock+21*slip
        eyes=.94+.36*shock;brow=.88+.57*shock;mood=.87*slip
        left=(225-45*reach,1072-85*reach)
        right=(855+56*reach,1112-296*reach)
        if layer.get('handover'):
            curl=stroke((t-.72)/.28)
            right=(right[0]+85*curl,right[1]+110*curl)
            gy+=.25*curl
            if curl>.01:
                arc=2.04*curl
                loupe=(right[0]+267*cos(arc),right[1]-267*sin(arc),*right)
        hands=True
        props=[(card(0),492+744*slip,331-81*math.sin(pi*slip)+540*slip**2,-7-44*slip,.91)]
    elif action in ('find','seek'):
        scan=stroke((t-.09)/.47)
        reveal=smooth((t-max(.36,min(.57,beat-.075)))/.23) if action=='find' else 0
        gaze=-.7+1.55*stroke(t/.41)-.7*reveal;gy=.04-.98*reveal
        tilt=8-14*scan+6*reveal;dy+=19-36*reveal
        brow=-.26+.97*reveal;eyes=.77+.38*reveal;mood=-.69+.69*reveal
        lx=357+355*scan+105*reveal;ly=692+26*sin(6*t)+190*reveal
        if layer.get('pickup'):
            # Reach from the fallen card, hold the lens over the right eye, scan back.
            rise=stroke(t/.30)
            scan=stroke((t-.22)/.35)
            gaze=.8-1.12*stroke((t-.08)/.34)+.32*reveal
            gy=.67-.72*rise-.82*reveal
            tilt=-11+14*rise-9*scan+6*reveal;dy+=20*(1-rise)
            eyes=.94-.17*rise+.38*reveal;brow=.88-1.14*rise+.97*reveal
            mood=.87-1.56*rise+.69*reveal
            lx=817-102*rise-109*scan+212*reveal
            ly=985-291*rise-22*sin(4*t)+208*reveal
            left=(225+12*rise-19*reveal,1072+68*rise-148*reveal)
        right=(lx+123,ly+237)
        if layer.get('pickup'):
            # Swing the handle under the lens as the paw lifts it.
            grip=stroke(t/.24)
            right=(940+(right[0]-940)*grip,1222+(right[1]-1222)*grip)
        loupe=(lx,ly,*right)
        if not layer.get('pickup'):left=(237-19*reveal,1140-148*reveal)
        if reveal:
            props=[(card(0),520,332+45*(1-reveal),7*(1-reveal),reveal*(1.06+.11*pulse(t,.69,.08)))]
    else:
        deny=action=='deny';hands=True
        k=smooth(t/.32)-smooth((t-.71)/.24)
        tilt=(8 if deny else -4)*k+3*sin(t*pi*4)*k
        left=(199,1122-198*k);right=(881,1122-179*k)
        mood=.80 if deny else .02;brow=.65*k;gaze=.36*sin(t*7);dy-=21*k
    # Shoulder motion follows breath, eyes anticipate the hand by a few frames.
    if new_scene:
        for pic,xp,yp,angle,scale in props:place(dst,pic,xp,yp,angle,scale)
    lean=round(13*sin(tilt*pi/42)+4*sin(n*.103))
    x+=lean
    stamp(dst,torso(),x,1345+dy*.62)
    ball(dst,x,1056+dy,273,86,'1f1738','shade')
    head=face(gaze,gy,max(.05,eyes*blink),brow,mood,jaw,wide,roundness,teeth,tongue)
    place(dst,head,x+gaze*12,763+dy+2*jaw,tilt)
    for k,(px,py) in [(-1,left),(1,right)]:arm(dst,k,px,py,x,dy)
    if device:place(dst,phone(),*device)
    if loupe:lens(dst,*loupe)
    paw(dst,*left,-1,hands and device is None)
    paw(dst,*right,1,hands)
    if new_scene:
        if action=='lose' and t>.45:
            for j in range(3):
                a=.95+j*.46
                line(dst,218+72*cos(a),404-72*sin(a),218+130*cos(a),404-130*sin(a),'fff2aa',12)
        if action=='find' and reveal>.05:
            for i in [-1,1]:
                sparkle(dst,520+i*217,350+i*66,34*pulse(t,.74,.19),'fff7a0')
        # Rounded foreground desk, separated from the caption line.
        disk(dst,540,1800,1130,251,'254284')
        disk(dst,540,1775,1100,243,'9dd5ed')
        ball(dst,540,1590,408,36,'5395ba','shade')
        disk(dst,540,2070,1560,340,'74b4d9')

