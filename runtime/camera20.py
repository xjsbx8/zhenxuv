"""Framed pinhole camera and physical planes. All dimensions are in viewport pixels."""
from functools import lru_cache
import math
import numpy as np

UNIT=np.float64([[-1,-1],[1,-1],[1,1],[-1,1]])

def ease(v):
    u=max(0.,min(1.,v))
    return u*u*u*(10+u*(6*u-15))

def travel(t,ramps):
    # Integrate cubic speed ramps: zero velocity and acceleration at either end.
    a,b=ramps
    if not (0<a and 0<b and a+b<=1):raise ValueError('摄影机加减速区间无效')
    if t<=0:return 0.
    if t>=1:return 1.
    total=1-.5*(a+b)
    def ramp(z):return z**3*(1-.5*z)
    if t<a:return a*ramp(t/a)/total
    if t>1-b:return 1-b*ramp((1-t)/b)/total
    return (t-.5*a)/total

def phase(plan,i):
    if plan['method']=='single':return 1.
    if plan['method']!='space':return 0.
    tail=plan.get('tail20')
    if tail and i>=tail['start']:
        i=plan['shift']+tail['enter']-(i-tail['start'])
    u=travel((i-plan['shift'])/plan['enter'],plan['camera'].get('ramps',[.32,.42]))
    return 1.-u if plan['direction']=='out' else u

def framing(w,h,area):
    x,y,r,b=area
    if not (0<=x<r<=1 and 0<=y<b<=1 and min(w,h)>0):raise ValueError('摄影机安全区越界')
    return np.array([(x+r)*w/2,(y+b)*h/2]),np.array([(r-x)*w,(b-y)*h])

def fit(bounds,ratio):
    return np.array([ratio,1])*min(bounds[0]/ratio,bounds[1])

@lru_cache(maxsize=128)
def grid(ratios,w,h):
    # Search order-preserving row partitions in both orientations. Keep the same
    # slots when attention moves. Group planning is limited to eight members.
    n=len(ratios)
    if not 1<=n<=8:raise ValueError('集合超出可读数量')
    best=-1
    gutter=min(w,h)*.023
    for across in (True,False):
        width,height=(w*.965,h*.965) if across else (h*.965,w*.965)
        scale=ratios if across else tuple(1/a for a in ratios)
        for mask in range(1<<(n-1)):
            breaks=[0]+[j for j in range(1,n) if mask & (1<<(j-1))]+[n]
            rows=[scale[i:j] for i,j in zip(breaks,breaks[1:])]
            heights=[(width-gutter*(len(row)-1))/sum(row) for row in rows]
            avail=height-gutter*(len(rows)-1)
            # Redistribute unused space while keeping objects of comparable size.
            cap=avail/len(rows)*1.34
            heights=[min(cap,v) for v in heights]
            zoom=min(1.,avail/sum(heights))
            sizes=[(a*z*zoom,z*zoom) for row,z in zip(rows,heights) for a in row]
            areas=[a*b for a,b in sizes]
            score=sum(areas)+n*.35*min(areas)
            if score<=best:continue
            best=score
            slots=[]
            y=-(sum(heights)*zoom+gutter*(len(rows)-1))/2
            for row,z in zip(rows,heights):
                rh=z*zoom
                x=-(sum(row)*rh+gutter*(len(row)-1))/2
                for a in row:
                    rw=rh*a
                    pos,size=np.array([x+rw/2,y+rh/2]),np.array([rw,rh])
                    slots.append((pos,size) if across else (pos[::-1],size[::-1]))
                    x+=rw+gutter
                y+=rh+gutter
    return slots

def unit(v):return v/np.linalg.norm(v)

def look_at(eye,target):
    forward=unit(target-eye)
    right=unit(np.cross([0.,1.,0.],forward))
    return np.vstack((right,np.cross(forward,right),forward))

def project(eye,target,f,principal,center,size,yaw,pitch):
    c,s=math.cos(yaw),math.sin(yaw)
    a,b=math.cos(pitch),math.sin(pitch)
    plane=np.array([[c,0.,-s],[s*b,a,c*b]])
    world=center+(UNIT*size*.5)@plane
    rays=(world-eye)@look_at(eye,target).T
    if not np.isfinite(rays).all() or min(rays[:,2])<=.06*f:raise ValueError('平面越过摄影机近裁面')
    return principal+f*rays[:,:2]/rays[:,2:],float(np.mean(rays[:,2]))

def poses(plan,i,w,h):
    rig=plan['camera']
    principal,bounds=framing(w,h,rig['safe'])
    ratios=tuple(plan['ratios'])
    k=plan['selected']
    u=phase(plan,i)
    f=max(w,h)*rig['focal']
    if 'window' in plan:
        # A dolly away from an actual crop: grow the visible window inside its parent.
        # No texture samples outside the authorised parent region.
        W,H=plan['pixels']
        x,y,r,b=plan['window']
        # Move at a controlled rate of apparent magnification even when the
        # frame (portrait -> landscape) changes which dimension limits fit.
        z0=max((r-x)/bounds[0],(b-y)/bounds[1])
        z1=max(W/bounds[0],H/bounds[1])
        v=1-u
        if z1>z0+1e-9 and 0<v<1:
            v=math.expm1(v*math.log(z1/z0))/(z1/z0-1)
        uv=np.array([x,y,r,b],float)*(1-v)+np.array([0,0,W,H])*v
        size=uv[2:]-uv[:2]
        distance=float(f*((1-v)*z0+v*z1))
        center=np.r_[(uv[:2]+uv[2:])*.5,0.]
        scale=max(w,h)/min(r-x,b-y)
        pts,z=project(center*scale-[0,0,distance*scale],center*scale,f,principal,center*scale,size*scale,0.,0.)
        yield dict(index=0,depth=z,points=pts.astype('f'),size=size,angle=0.,defocus=0.,alpha=1.,uv=uv)
        return
    if plan['method']=='single':
        size=fit(bounds,ratios[k])
        yield dict(index=k,depth=f*float(size[0]/bounds[0]),points=(principal+UNIT*size/2).astype('f'),
                   size=size,angle=0.,defocus=0.,alpha=1.)
        return
    slots=grid(ratios,*bounds)
    ref,base=slots[k]
    dest=fit(bounds,ratios[k])
    # Strongly letterboxed groups need breathing room before a detail push.
    overview=min(1.,.78/max(s[0]/fit(bounds,r)[0] for (_,s),r in zip(slots,ratios))) if plan['method']=='space' else 1.
    focal=f*(1+rig['lens_delta']*u)
    offset=ref*overview
    gain=dest[0]/(base[0]*overview)
    # Solve the camera position from the desired screen-space subject centre.
    # Logarithmic zoom decouples the apparent speed from focal length.
    mag=gain**u
    distance=focal/mag
    bell=math.sin(math.pi*u)**2 if 0<u<1 else 0.
    axis=-1 if offset[0]>0 else 1
    angle=math.radians(rig['yaw'])*bell*axis
    z0=-(f-distance)*.32
    forward=unit(np.array([-.22*angle,.06*angle,1.]))
    R=look_at(np.zeros(3),forward)
    eye=np.r_[offset,z0]-R.T@np.r_[offset*(1-u)/mag,distance]
    target=eye+forward*f
    for idx,(xy,size) in enumerate(slots):
        hero=idx==k
        if not hero and u>=.88:continue
        # Static safe framing at rest. Secondary planes recede with parallax.
        depth=0. if hero else (.09+.06*math.hypot(*(xy/bounds)))*f*ease(u/.32)
        pos=xy*overview*(1+depth/f)
        extent=size*overview*(1+depth/f)
        if hero:
            z=z0
            yaw=angle
            pitch=-.16*abs(angle)
        else:
            z=depth+.18*f*u
            yaw=-1.6*xy[0]/bounds[0]*abs(angle)
            pitch=.92*xy[1]/bounds[1]*abs(angle)
        pts,zcam=project(eye,target,focal,principal,np.r_[pos,z],extent,yaw,pitch)
        yield dict(index=idx,depth=zcam,points=pts.astype('f'),size=extent,angle=yaw,
                   defocus=0. if hero else max(0.,1.-distance/zcam),
                   alpha=1. if hero else 1-ease((u-.12)/.76))

