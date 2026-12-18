"""Map measurements to edited frames. Solve each phrase as one continuous typographic unit."""
import math,statistics
def bound(v,a,b):return min(b,max(a,v))
def map_frames(s,shots):
    out={};offset=0
    for shot in shots:
        l,r=[round(shot[k]*30)for k in ('src_start','src_end')]
        for i,row in enumerate(s['frames']):
            n=round(row[0]*30)
            if not l<=n<r:continue
            hands=s['hands'][i] if s.get('hands') else []
            tips=[hand[8] for hand in hands if all(.01<k<.99 for k in hand[8])]
            out[n-l+offset]=(row,tips,s['objects'][i] if s.get('objects') else [])
        offset+=r-l
    return out

def anchor(trace,n):
    row,tips,objects=trace.get(n,([],[],[]))
    active=next((o for o in objects if o['active']),None)
    if active:
        x,y,w,h=active['box']
        return x,y,'product',bound(active['lift']*5+.34,0,1)
    if not tips:return None
    x,y=max(tips,key=lambda p:abs(p[0]-row[1]))
    adj=[p for k in (n-2,n+2) for p in trace.get(k,([],[],[]))[1] if math.dist((x,y),p)<.19]
    if not adj:return None
    return x,y,'index',min(1,max(math.dist((x,y),a) for a in adj)*10)

def project(n,moves):
    for m in moves:
        a,b,c=m['begin'],m['peak'],m['end']
        if a<=n<=c:
            q=(n-a)/(b-a) if n<b else (c-n)/(c-b)
            g=m['gain']*(.5-.5*math.cos(math.pi*q))
            return 1+g,-g*m['x'],-g*m['y']
    return 1,0,0

def place(trace,moves,titles):
    accepted=[]
    for title in titles:
        first,last=title['start'],title['end']
        frames=[]
        for n,(row,tips,objs) in trace.items():
            if n<first or n>=last:continue
            z,dx,dy=project(n,moves)
            a=anchor(trace,n)
            target=(a[0]*z+dx,a[1]*z+dy,a[2]) if a else None
            blockers=[(x*z+dx,y*z+dy,w*z,h*z)for x,y,w,h in (o['box']for o in objs)]
            blockers.extend((x*z+dx,y*z+dy,.105,.065)for x,y in tips)
            fx,fy,fw=row[1]*z+dx,row[2]*z+dy,row[3]*z
            frames.append((n,fx,fy,fw,target,blockers))
        if not frames:continue
        evidence=[f[4]for f in frames if f[4]]
        follow=len(evidence)>=max(3,len(frames)*.31)
        size=min(.101,.43/len(title['text']))
        half=size*len(title['text'])/2
        def layout(side):
            sign=-1 if side=='left' else 1
            base=.5+sign*(.415-half)
            x=base;y=.647;cost=0;path=[]
            for n,fx,fy,fw,target,blocks in frames:
                if follow and target:
                    tx,ty,_=target
                    aim=base+bound((tx-.5+sign*.23)*.34,-.085,.085)
                    ygoal=.642+bound((ty-.59)*.15,-.023,.025)
                else:aim,ygoal=(x,y)if follow else (base,.647)
                x=bound(x+bound((aim-x)*.45,-.012,.012),half+.057,.943-half)
                y=bound(y+bound((ygoal-y)*.35,-.004,.004),.622,.665)
                # Approximate lower face ellipse and reserve the single-line subtitle band.
                u=max(0,abs(x-fx)-half)/max(.01,.48*fw)
                chin=fy+.31*fw*math.sqrt(max(0,1-u*u))
                y=max(y,min(.665,chin+.034))
                if y-.027<chin:cost+=1
                for bx,by,bw,bh in blocks:
                    if abs(x-bx)<half+bw/2+.015 and abs(y-by)<.036+bh/2:cost+=5
                path.append([n,round(x,4),round(y,4)])
            return cost+.1*(side!=title['side']),side,path
        penalty,side,path=min(layout(s)for s in ('left','right'))
        if penalty>len(path)*.5:continue
        if follow:
            path=path[::3]+([path[-1]]if (len(path)-1)%3 else [])
        else:path=[[first,path[0][1],max(v[2]for v in path)]]
        accepted.append(dict(title,side=side,size=size,keys=path,
            anchor=('product' if any(p[2]=='product' for p in evidence) else 'index') if follow else 'hold',
            observed=len(evidence),samples=len(frames)))
    return accepted

def expression(keys,axis):
    parts=[str(keys[0][axis])]
    for a,b in zip(keys,keys[1:]):
        delta=round(b[axis]-a[axis],5)
        if delta:parts.append(f"({delta})*clip((n-{a[0]})/{b[0]-a[0]},0,1)")
    return "'"+('w' if axis==1 else 'h')+'*('+'+'.join(parts)+')-'+('tw' if axis==1 else 'th')+"/2'"
