"""Oriented live pixels only. Bounded decoding and lossless timing in the edit clock."""
from __future__ import annotations

import subprocess as sp
import math
import cv2 as cv
import numpy as np


def _smooth(t):
    u=min(1.,max(0.,t))
    return u*u*u*(10.+u*(6.*u-15.))


def viewport(stack,i,w,h):
    """Continuous target-relative motion. Never crop away the operation."""
    _,_,ow,oh=stack['screen']
    x,y,a,b=stack['target']
    progress=_smooth((i-stack['settle'])/max(1,stack['land']-stack['settle']))
    origin=stack.get('entry') or {}
    previous=origin.get('zoom',1.)
    zoom=previous+(stack['zoom']-previous)*progress
    # Fit the whole initial screen. A tall clip receives matching blurred sidebars.
    k=min(ow/w,oh/h)*zoom
    def position(span,out,focus):
        if span<=out:return (out-span)/2
        return max(out-span,min(0.,out/2-focus*span))
    X,Y,A,B=origin.get('target',stack['target'])
    dx=position(w*k,ow,(X+A/2)*(1-progress)+(x+a/2)*progress)
    dy=position(h*k,oh,(Y+B/2)*(1-progress)+(y+b/2)*progress)
    target=[dx+x*w*k,dy+y*h*k,a*w*k,b*h*k]
    return k,dx,dy,target


class Pane:
    def __init__(self,event,cfg):
        self.e=event
        p=self.p=event['stack212']
        self.source=cfg['files'][p['source']]
        self.chain=cfg['chains'][p['source']]
        self.proc=None
        self.last=-1
        self.matte=None
        self.last_mask=None
        self.validated=False
        self.frameno=None
        self.target=None
        x,y,w,h=p['source_crop']
        cap=min(1.,2160/w,1920/h)
        self.w,self.h=2*round(w*cap/2),2*round(h*cap/2)
        if min(self.w,self.h)<32:raise ValueError('录屏分辨率不足')
        self.filter=','.join(v for v in ('fps=30',self.chain,
                              f'crop={w}:{h}:{x}:{y}',f'scale={self.w}:{self.h}:flags=lanczos') if v)

    def _frame(self,idx):
        if self.proc is None:
            self.proc=sp.Popen(['ffmpeg','-nostdin','-v','error','-threads','2','-ss',
                str(self.p['source_in']/30),'-i',self.source,'-an','-vf',self.filter,
                '-frames:v',str(self.p['end']-self.p['start']),'-pix_fmt','bgr24','-f','rawvideo','-'],
                stdout=sp.PIPE)
        if idx<=self.last:raise ValueError('录屏帧只能顺序读取')
        while self.last<idx:
            raw=self.proc.stdout.read(self.w*self.h*3)
            if len(raw)!=self.w*self.h*3:
                self.close()
                raise ValueError('录屏提前结束，禁止冻结、循环或代用画面')
            self.last+=1
        return np.frombuffer(raw,np.uint8).reshape(self.h,self.w,3)

    def close(self):
        if self.proc is None:return
        proc,self.proc=self.proc,None
        full=self.last+1==self.p['end']-self.p['start']
        if not full and proc.poll() is None:proc.terminate()
        proc.stdout.close()
        try:status=proc.wait(timeout=10)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise ValueError('录屏解码超时')
        if full and status:raise ValueError('录屏解码器异常')

    def _recording(self,i,mark):
        p=self.p
        _,_,ow,oh=p['screen']
        img=self._frame(i-p['start'])
        k,dx,dy,box=viewport(p,i,self.w,self.h)
        # Padding comes from this frame only. No stretch or generative fill.
        matrix=np.array([[k,0.,dx],[0.,k,dy]],np.float32)
        if dx>.5 or dy>.5:
            panel=cv.resize(cv.GaussianBlur(cv.resize(img,(30,16),interpolation=cv.INTER_AREA),(9,9),3.4),(ow,oh))
            cv.warpAffine(img,matrix,(ow,oh),dst=panel,flags=cv.INTER_LINEAR,borderMode=cv.BORDER_TRANSPARENT)
        else:
            panel=cv.warpAffine(img,matrix,(ow,oh),flags=cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        mark('recording212')
        if any(q['op']=='panel_camera' and q['start']<=i<q['end'] for q in p['layers']):mark('panel_camera212')
        if any(q['op']=='label_line' and q['start']<=i<q['end'] for q in p['layers']):
            # Narrow edge outside the glyphs, never a fabricated click.
            x,y,w,h=box
            a=max(12,round(x))
            b=min(ow-12,round(x+w))
            base=round(y+h)+6
            onset=next(q['start'] for q in p['layers'] if q['op']=='label_line')
            growth=_smooth((i-onset+1)/5)
            end=round(a+(b-a)*growth)
            if end>a+2 and 0<base<oh-5:
                band=panel[base-2:base+3,a:end]
                if band.size:
                    tone=(64,111,169) if band.mean()>140 else (178,222,251)
                    cv.line(panel,(a,base),(end,base),tone,3,cv.LINE_AA)
                    mark('label_line212')
        return panel

    def draw(self,im,i,mark,sink):
        p=self.p
        self.e.pop('_panel212',None)
        self.e.pop('_subject212',None)
        if not p['start']<=i<p['end']:
            if sink:sink(im,None)
            return im
        if self.matte is None:
            from studio import Matte
            self.matte=Matte()
        panel=self._recording(i,mark)
        # Fill the lower stage from the very same live frame.
        base=cv.resize(im,(28,46),interpolation=cv.INTER_AREA)
        base=cv.GaussianBlur(base,(13,13),3.4)
        base=cv.convertScaleAbs(base,alpha=.60,beta=4)
        bg=cv.resize(base,(1080,1920))
        mark('source_blur212')
        if sink:sink(bg,None)
        result=bg.copy()
        result[:panel.shape[0]]=panel
        sx,sy,w,h=p['subject']
        portrait=cv.resize(im,(w,h),interpolation=cv.INTER_AREA)
        mask=self.matte(im)
        mask=cv.resize(mask,(w,h),interpolation=cv.INTER_AREA)
        mask=cv.GaussianBlur(mask,(5,5),.82)
        # RVM can fail on occlusion. Do not flash a missing person in the master.
        if not np.isfinite(mask).all() or np.mean(mask) < .06:
            raise ValueError('人物抠像失效，请复核画中画')
        edge=max(12,round(w*.06))
        ramp=np.sin(np.linspace(0,math.pi/2,edge,dtype=np.float32))**2
        if sx>0:mask[:,:edge]*=ramp
        if sx+w<1080:mask[:,-edge:]*=ramp[::-1]
        if sy+h<1920:
            fade=round(h*.16)
            mask[-fade:]*=np.cos(np.linspace(0,math.pi/2,fade,dtype=np.float32)[:,None])**2
        mask[:min(edge,28)]*=np.linspace(0,1,min(edge,28),dtype=np.float32)[:,None]
        hh=min(1920-sy,h)
        alpha=(np.clip(mask[:hh],0.,1.)*255+.5).astype('uint8')
        back=result[sy:sy+hh,sx:sx+w]
        a3=cv.cvtColor(alpha,cv.COLOR_GRAY2BGR)
        back[:]=cv.add(cv.multiply(portrait[:hh],a3,scale=1/255),cv.multiply(back,255-a3,scale=1/255))
        mark('subject_matte212')
        self.e['matte_frames']+=1
        if sink:
            self.e['_panel212']=panel
            self.e['_subject212']=np.dstack([portrait[:hh],alpha])
        if i+1==p['end']:self.close()
        return result


class ProjectLayers:
    """Two aligned assets, with no unmasked screen behind the crop and no editor-only zoom."""
    def __init__(self,project,e,sid):
        p=e['stack212']
        self.e=e
        self.start=p['start']
        self.stop=p['end']
        self.count=0
        self.pipes=[]
        label=p.get('id',p.get('object_id',e['take']))
        tracks={'performance':[('L05-action','实拍动作与轮廓','box',True,'_accent212')],
                'document':[('L04-paper','文档实拍与引导','full',False,'_page213')],
                'mixed':[('L04-screen','录屏实证','screen',False,'_panel212'),
                         ('L05-host','出镜人物','subject',True,'_subject212')],
                'contact':[('L05-contact','手势与人物','full',True,'_accent212')],
                'extracted':[('L04-product','独立实物','box',True,'_accent212')],
                'object':[('L04-detail','同帧实物细节','box',True,'_accent212')]}
        for tag,title,key,alpha,buffer in tracks[p['mode']]:
            name=sid+'-'+tag
            filename=name+('.webm' if alpha else '.mp4')
            x,y,w,h=(0,0,1080,1920) if key=='full' else p[key]
            h=min(h,1920-y)
            length=self.stop-self.start
            project._register_asset(name,title+' · '+label,'video','media/'+filename,
                                   'video/webm' if alpha else 'video/mp4',length)
            project.z_layers.append(project._make_layer(name,sid+' · '+title,'video',
                e['at']+self.start,length,x=x,y=y,w=w,h=h,assetId=name,mediaStartFrame=0,objectFit='fill'))
            codec=(['-c:v','libvpx-vp9','-pix_fmt','yuva420p','-deadline','realtime','-cpu-used','6',
                    '-crf','19','-b:v','0','-auto-alt-ref','0','-threads','2'] if alpha else
                   ['-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1',
                    '-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-color_range','tv',
                    '-c:v','libx264','-threads','2','-preset','veryfast','-crf','15'])
            cmd=['ffmpeg','-v','error','-y','-nostdin','-f','rawvideo','-pix_fmt','bgra' if alpha else 'bgr24',
                 '-s',f'{w}x{h}','-r','30','-i','-',*codec,str(project.media/filename)]
            try:proc=sp.Popen(cmd,stdin=sp.PIPE)
            except BaseException:
                self.abort()
                raise
            self.pipes.append((proc,buffer,(h,w,4 if alpha else 3)))

    def abort(self):
        for proc,key,_ in self.pipes:
            self.e.pop(key,None)
            stop(proc)
        self.pipes=[]

    def write(self,i):
        if self.start<=i<self.stop:
            if i!=self.start+self.count:raise ValueError('编辑轨的时钟不连续')
            for proc,key,shape in self.pipes:
                im=self.e.pop(key,None)
                if im is None or im.shape!=shape:raise ValueError('录屏或人物图层缺帧')
                proc.stdin.write(memoryview(np.ascontiguousarray(im)))
            self.count+=1

    def close(self):
        bad=self.count!=self.stop-self.start
        for proc,key,shape in self.pipes:
            try:proc.stdin.close()
            except BrokenPipeError:bad=True
            try:
                if proc.wait(timeout=60):bad=True
            except sp.TimeoutExpired:
                stop(proc)
                bad=True
        self.pipes=[]
        if bad:raise ValueError('分层合成帧数或编码异常')


def stop(proc):
    if proc is None:return
    if proc.poll() is None:proc.terminate()
    if proc.stdin and not proc.stdin.closed:
        try:proc.stdin.close()
        except (OSError,ValueError):pass
    try:proc.wait(timeout=10)
    except sp.TimeoutExpired:
        proc.kill()
        proc.wait()


def _over(base,plane):
    a=cv.cvtColor(plane[:,:,3],cv.COLOR_GRAY2BGR)
    return cv.add(cv.multiply(plane[:,:,:3],a,scale=1/255),cv.multiply(base,255-a,scale=1/255))


class Accent:
    """Physical foreground separated from its own room, or a same-frame detail."""
    def __init__(self,e):
        self.e=e
        self.p=e['stack212']
        self.net=None

    def close(self):
        self.net=None
        self.e.pop('_accent212',None)

    def draw(self,im,i,mark,sink):
        p=self.p
        lo,hi=p['start'],p['end']
        if not lo<=i<hi:
            if sink:sink(im,None)
            return im
        t=(i-lo)/max(1,hi-lo-1)
        fade=min(_smooth((i-lo+1)/8),_smooth((hi-i)/9))
        if p['mode']=='performance':
            import stage215
            return stage215.drawing(im,self.e,i,mark,sink)
        if p['mode']=='extracted':
            import cutout213
            return cutout213.compose(self.e,im,i,mark,sink)
        if p['mode']=='object':
            x,y,side,_=p['box']
            path=np.asarray(p['path'])
            cx,cy=(np.interp(i,path[:,0],path[:,k]) for k in (1,2))
            # Interpolate only within the observed window, with a soft ease
            # on the lens itself. The caller never rescales the full portrait.
            mag=side/p['diameter']*(.94+.06*fade)
            r=(side-1)/2
            mat=np.float32([[mag,0,r-mag*cx],[0,mag,r-mag*cy]])
            lens=cv.warpAffine(im,mat,(side,side),flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
            yy,xx=np.ogrid[:side,:side]
            dist=np.hypot(yy-r,xx-r)
            edge=(r-5)*(.93+.07*fade)
            a=np.uint8(np.clip(edge+1.5-dist,0,1)*fade*255+.5)
            cv.circle(lens,(round(r),round(r)),round(edge-2),(47,40,35),6,cv.LINE_AA)
            cv.circle(lens,(round(r),round(r)),round(edge-2),(208,232,246),3,cv.LINE_AA)
            tile=np.dstack((lens,a))
            if sink:
                sink(im,None)
                self.e['_accent212']=tile
            result=im.copy()
            result[y:y+side,x:x+side]=_over(im[y:y+side,x:x+side],tile)
            mark('live_detail212')
            return result

        if self.net is None:
            from studio import Matte
            self.net=Matte()
        import director208
        mask=self.net(im)
        if not np.isfinite(mask).all() or mask.mean()<.06:
            raise ValueError('手势前景分离丢失，停止并复核')
        # Composite a faint, defocused, counter-moving plate. It uses only
        # the current image, never a frozen clean plate or a generated image.
        small=cv.resize(im,(360,640),interpolation=cv.INTER_AREA)
        small=cv.GaussianBlur(small,(17,17),3.5)
        motion=cv.getRotationMatrix2D((180,320),0,1+.052*fade)
        motion[0,2]-=p['sign']*6.5*fade*_smooth(t)
        plate=cv.warpAffine(small,motion,(360,640),borderMode=cv.BORDER_REFLECT_101)
        plate=cv.resize(plate,(1080,1920),interpolation=cv.INTER_LINEAR)
        bg=cv.addWeighted(im,1-.87*fade,plate,.61*fade,1.8*fade)
        mark('background_drift212')
        fx=self.e['layout19']['interaction208']
        fg=director208.paint(im,fx,i)
        alpha=np.uint8(np.clip(mask,0.,1.)*255+.5)
        if fg is not im:
            # Keep the moving trace, including its part outside the matte.
            b,g,r=cv.split(cv.absdiff(fg,im))
            delta=cv.max(cv.max(b,g),r)
            alpha[delta>0]=255
            if delta.any():mark('interaction208')
        tile=np.dstack((fg,alpha))
        if sink:
            sink(bg,None)
            self.e['_accent212']=tile
        self.e['matte_frames']+=1
        mark('separation212')
        return _over(bg,tile)
