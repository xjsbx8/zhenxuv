"""Small, silent reaction. No blocking UI and no external assets."""
import sys
def sprite(layer,n):
    import cv2 as cv,numpy as np,bear_stage
    canvas=np.zeros((1920,1080,3),np.uint8)
    bear_stage.draw(canvas,dict(layer,pose='story',speaks=False),n,())
    return cv.resize(canvas[278:1358],(208,208),interpolation=cv.INTER_AREA)
if __name__=='__main__':
    import cv2 as cv
    cv.setNumThreads(2)
    action=sys.argv[1];n=int(sys.argv[2])
    assert action in ('deny','lose','react') and 1<=n<=45
    for i in range(n):
        pic=sprite(dict(start=0,end=n,beat=round(.36*n),action=action),i)
        sys.stdout.buffer.write(pic[:,:,::-1].tobytes())
