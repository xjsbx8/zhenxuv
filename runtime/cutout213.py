"""Promote a verified handheld detail to a transparent hero view only with a good mask."""
import hashlib
import re
import cv2 as cv
import numpy as np

def acceptable(tile):
    if tile.ndim!=3 or tile.shape[2]!=4 or min(tile.shape[:2])<52:return False
    alpha=tile[...,3]>140
    h,w=alpha.shape
    if not .16<alpha.mean()<.78:return False
    if np.mean(alpha[h*2//5:h*3//5,w*2//5:w*3//5])<.36:return False
    if np.mean(np.r_[alpha[0],alpha[-1],alpha[:,0],alpha[:,-1]])>.036:return False
    parts=cv.connectedComponentsWithStats(alpha.astype('uint8'),8)[2][1:]
    if not len(parts):return False
    x,y,a,b,n=max(parts,key=lambda x:x[4])
    if n<alpha.sum()*.955 or not .22<n/(a*b)<.973 or min(a/w,b/h)<.36:return False
    return True

def consider(e,stack,cfg,index):
    # A material/texture claim benefits from moving evidence, not a frozen cutout.
    if stack['mode']!='object' or stack['end']-stack['start']<30:return
    take=e['take']
    moments=index['takes'][take]['creative_moments']
    hits=[(m,o) for m in moments if e['first']<=m['sentence_index']<=e['last']
          for o in m.get('active_objects',[]) if o.get('track_id')==stack['object_id']
          and o.get('verified206') and not o.get('ocr_labels')]
    if len(hits)!=1:return
    m,o=hits[0]
    text=m['text']
    if (not re.search('这款|这瓶|包装|外形|造型|设计|展示|这支|这盒',text)
            or re.search('材质|纹理|细节|不是|不能|如果|失败',text)):return
    t=o['showcase_t']
    if not stack['start']<=round(t*30)-e['start']<stack['end']:return
    import scene18
    try:
        tile=scene18.extract_object_rgba(cfg['files'][take],t,o['box'],chain=cfg['chains'][take],
                                        rim_color=None,strict=True)
    except (ValueError,cv.error):
        stack['declined'].append('unreliable_mask')
        return
    if not acceptable(tile):
        stack['declined'].append('unreliable_mask')
        return
    side=stack['box'][2]
    k=(side-32)/max(tile.shape[:2])
    if k>3.5:return
    tile=cv.resize(tile,None,fx=k,fy=k,interpolation=cv.INTER_LINEAR)
    stack.update(mode='extracted',source_time=t,mask_digest=hashlib.sha256(tile).hexdigest())
    for l in stack['layers']:
        if l['op']=='live_detail':l['op']='isolated_subject'
    e['_cutout213']=tile

def compose(e,im,i,mark,sink):
    from panel212 import _smooth,_over
    p=e['stack212']
    x,y,side,_=p['box']
    src=e['_cutout213']
    h,w=src.shape[:2]
    a=_smooth((i-p['start']+1)/9)*_smooth((p['end']-i)/8)
    mat=cv.getRotationMatrix2D((w/2,h/2),-4*(1-a),.87+.13*a)
    mat[:,2]+=[(side-w)/2,(side-h)/2+8*(1-a)]
    tile=cv.warpAffine(src,mat,(side,side))
    mask=tile[:,:,3]
    shade=cv.GaussianBlur(mask,(27,27),6)
    tile[:,:,3]=np.uint8(mask*a)
    shade=np.roll(shade,5,axis=0)
    shade[:5]=0
    outside=mask<5
    tile[outside,:3]=[16,14,11]
    tile[outside,3]=(shade[outside]*(a*.40)).astype('uint8')
    if sink:
        sink(im,None)
        e['_accent212']=tile
    out=im.copy()
    out[y:y+side,x:x+side]=_over(im[y:y+side,x:x+side],tile)
    mark('isolated_subject212')
    return out

