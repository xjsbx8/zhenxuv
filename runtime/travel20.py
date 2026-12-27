"""Measure the projected subject, including motion inside a changing image window."""
import math
import numpy as np
import cv2 as cv
from camera20 import poses


def subject(plan,obj):
    if 'window' not in plan:return obj['points']
    # Evaluate the four corners of the original subject in the parent texture.
    def pixels(box):
        l,t,r,b=box
        return np.float32([[l,t],[r-1,t],[r-1,b-1],[l,b-1]])
    M=cv.getPerspectiveTransform(pixels(obj['uv']),obj['points'])
    return cv.perspectiveTransform(pixels(plan['window'])[None],M)[0]


def track(plan,w=1080,h=1920):
    k=plan['selected']
    return np.array([subject(plan,next(o for o in poses(plan,i,w,h) if o['index']==k))
            for i in range(plan['shift'],plan['read'][0]+1)],dtype='float64')


def metrics(plan,w=1080,h=1920):
    return measure(track(plan,w,h),plan['shift'],plan['direction'])

def measure(pts,start,direction):
    velocity=np.diff(pts,axis=0)
    speed=np.linalg.norm(velocity,axis=2).max(axis=1)
    size=np.sqrt(np.array([cv.contourArea(q.astype('f'),oriented=True) for q in pts]))
    if not np.isfinite(size).all() or min(size)<=0:raise ValueError('目标投影翻转或退化')
    travel=pts[-1]-pts[0]
    along=np.sum(velocity*travel,axis=(1,2))/max(.0001,np.linalg.norm(travel))
    zoom=np.diff(np.log(size))
    sign=1 if direction=='in' else -1
    accel=np.diff(np.concatenate([np.zeros_like(velocity[:1]),velocity,np.zeros_like(velocity[:1])]),axis=0)
    return dict(peak_frame=int(np.argmax(speed))+start+1,
        peak_px=round(float(speed.max()),3),peak_log_zoom=round(float(abs(zoom).max()),5),
        reverse_px=round(max(0.,float(-min(along))),4),
        zoom_reversal=round(max(0.,float(-min(sign*zoom))),6),
        acceleration=round(float(np.linalg.norm(accel,axis=2).max()),3),
        edge_px=round(float(max(speed[0],speed[-1])),3))


def outgoing(plan):
    t=plan['tail20']
    k=plan['selected']
    pts=np.array([next(o['points'] for o in poses(plan,i,1080,1920) if o['index']==k)
                  for i in range(t['start'],t['original_end'])],dtype='float64')
    return measure(pts,t['start'],'out')

def within(m,document):
    return (m['peak_log_zoom']<=(.065 if document else .082) and
            m['peak_px']<=(68 if document else 86) and m['edge_px']<=2.0 and
            m['reverse_px']<=.1 and m['zoom_reversal']<=.00015)


def budget(plan):
    """Spend only time left after the statement anchor and a guaranteed read."""
    if plan['method']!='space':return plan
    n=plan['read'][1]
    rig=plan['camera']
    doc=rig['medium']=='document'
    minimum=max(34 if doc else 28,round(.32*n))
    available=min(48,n-plan['shift']-minimum)
    initial=min(available,plan['enter'])
    if initial<16:return None
    for yaw in dict.fromkeys([rig['yaw'],0.]):
        rig['yaw']=yaw
        length=initial
        while length<=available:
            plan.update(enter=length,read=[plan['shift']+length,n])
            motion=metrics(plan)
            if within(motion,doc):
                plan['travel']=motion
                return plan
            if motion['zoom_reversal']>.00015 or motion['reverse_px']>.1:break
            factor=max(motion['peak_px']/(68 if doc else 86),motion['peak_log_zoom']/(.065 if doc else .082),
                       (motion['edge_px']/2.)**(1/3))
            if length==available:break
            length=min(available,max(length+1,math.ceil(length*factor)))
    return None

