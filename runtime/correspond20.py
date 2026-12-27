"""Compare the visible crops only. Structural correspondence cannot infer chronology."""
import cv2 as cv
import numpy as np


def features(pic):
    h,w=pic.shape[:2]
    k=min(1.,640/max(h,w))
    gray=cv.cvtColor(cv.resize(pic,(round(w*k),round(h*k)),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
    detector=cv.SIFT_create(nfeatures=750,contrastThreshold=.014)
    points,desc=detector.detectAndCompute(gray,None)
    return gray,np.float32([p.pt for p in points]),desc


def correspondence(left,right):
    (a,pa,da),(b,pb,db)=left,right
    if min(len(pa),len(pb))<8:return None
    matcher=cv.BFMatcher()
    def votes(x,y):
        return {(m.queryIdx,m.trainIdx) for m,n in matcher.knnMatch(x,y,k=2) if m.distance<.77*n.distance}
    pairs=sorted(votes(da,db)&{(j,i) for i,j in votes(db,da)})
    if len(pairs)<8:return None
    x,y=zip(*pairs)
    u,v=pa[list(x)],pb[list(y)]
    matrix,inliers=cv.estimateAffinePartial2D(u,v,ransacReprojThreshold=4)
    if matrix is None:return None
    mask=inliers.ravel().astype(bool)
    if mask.sum()<8 or mask.mean()<.44:return None
    def coverage(gray,pts):
        p=pts[mask]/np.float32(gray.shape[::-1])
        return cv.contourArea(cv.convexHull(p)),int(np.sum(np.all((p>.18)&(p<.82),axis=1)))
    (area,center),(area2,center2)=coverage(a,u),coverage(b,v)
    if min(area,area2)<.047 or min(center,center2)<3:return None
    dims=b.shape[::-1]
    overlap=cv.warpAffine(np.ones_like(a),matrix,dims,flags=cv.INTER_NEAREST)
    valid=cv.erode(overlap,np.ones((5,5),np.uint8))>0
    if valid.mean()<.42:return None
    # Compare common content after alignment. Exclude borders introduced by re-sizing.
    predicted=cv.warpAffine(a,matrix,dims)
    error=cv.absdiff(cv.GaussianBlur(predicted,(5,5),1),cv.GaussianBlur(b,(5,5),1))[valid]
    if np.mean(error)<2.6 and np.mean(error>12)<.016:
        raise ValueError('对齐后内容相同，平移、缩放或压缩不能证明发生变化')
    return dict(matches=int(mask.sum()),coverage=round(min(area,area2),4),overlap=round(float(valid.mean()),4),
                change=round(float(np.mean(error>12)),4))


def compare(items,images):
    result=[]
    features_by_index=[features(im) for im in images]
    for i in range(1,len(items)):
        data=correspondence(features_by_index[i-1],features_by_index[i])
        if data is None:
            raise ValueError('两幅画面缺少可核对的共同结构，请核对主体或改用独立镜头')
        a,b=items[i-1:i+1]
        result.append(dict(left=a['id'],right=b['id'],geometry=data,
                       order='declared_time' if a.get('origin') and a['origin']==b.get('origin') else 'declared_role'))
    return result
