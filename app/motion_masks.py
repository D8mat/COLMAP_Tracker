"""Source-space exclusion rectangles and polygons, keyed in seconds (independent of solve FPS)."""
import bisect
import math
import numpy as np


def validate_masks(masks):
    if not isinstance(masks,list) or len(masks)>100:raise ValueError('Invalid motion masks.')
    for mask in masks:
        if not isinstance(mask,dict) or not isinstance(mask.get('name'),str) or type(mask.get('enabled')) is not bool:raise ValueError('Invalid mask.')
        start,end=mask.get('start'),mask.get('end')
        if any(type(x) not in (int,float) or not math.isfinite(x) for x in (start,end)) or not 0<=start<=end:raise ValueError('Invalid mask time range.')
        keys=mask.get('keys')
        if not isinstance(keys,list) or not 1<=len(keys)<=100000:raise ValueError('Invalid mask keyframes.')
        shape=mask.get('shape','rectangle')
        if shape not in ('rectangle','polygon','raster'):raise ValueError('Invalid mask shape.')
        if shape=='raster':
            import re
            if not isinstance(mask.get('cache'),str) or not mask['cache']:raise ValueError('Missing AI cache path.')
            coverage=mask.get('coverage',[[start,end]])
            if not isinstance(coverage,list) or not coverage:raise ValueError('Invalid AI coverage.')
            for interval in coverage:
                if not isinstance(interval,list) or len(interval)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in interval) or not 0<=interval[0]<=interval[1]:raise ValueError('Invalid AI coverage.')
            previous=-1
            for key in keys:
                if not isinstance(key,list) or len(key)!=2 or type(key[0]) not in (int,float) or not math.isfinite(key[0]) or key[0]<0 or key[0]<=previous or not isinstance(key[1],str) or not re.fullmatch(r'[A-Za-z0-9_-]+\.png',key[1]):raise ValueError('Invalid AI mask frame.')
                previous=key[0]
            continue
        count=len(keys[0]) if isinstance(keys[0],list) else 0
        if shape=='polygon' and (count<7 or count>513 or count%2!=1):raise ValueError('A polygon needs 3 to 256 vertices.')
        previous=-1
        for key in keys:
            if not isinstance(key,list) or len(key)!=(5 if shape=='rectangle' else count) or any(type(x) not in (int,float) or not math.isfinite(x) for x in key):raise ValueError('Invalid mask keyframe.')
            t=key[0]
            if t<=previous or t<0 or any(abs(v)>1e6 for v in key[1:]):raise ValueError('Invalid mask coordinates.')
            if shape=='rectangle' and min(key[3:])<=0:raise ValueError('Invalid mask rectangle.')
            previous=t



def geometry(mask,t):
    keys=mask['keys'];i=bisect.bisect_right([k[0] for k in keys],t)
    if i==0:return list(keys[0][1:])
    if i==len(keys):return list(keys[-1][1:])
    a,b=keys[i-1],keys[i];f=(t-a[0])/(b[0]-a[0])
    return [x+(y-x)*f for x,y in zip(a[1:],b[1:])]


def vertices(mask,t):
    g=geometry(mask,t)
    if mask.get('shape')=='polygon':return list(zip(g[::2],g[1::2]))
    x,y,w,h=g;return [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]


def rectangle(mask,t):
    if mask.get('shape')!='polygon':return geometry(mask,t)
    points=np.array(vertices(mask,t));lo=points.min(axis=0);hi=points.max(axis=0)
    return [*lo,*(hi-lo)]


def put_key(mask,t,rect):
    mask['keys']=[k for k in mask['keys'] if abs(k[0]-t)>1e-5]+[[float(t),*map(float,rect)]]
    mask['keys'].sort(key=lambda k:k[0])


def intervals(mask):
    spans=mask.get('coverage',[[mask['start'],mask['end']]]) if mask.get('shape')=='raster' else [[mask['start'],mask['end']]]
    return [(max(a,mask['start']),min(b,mask['end'])) for a,b in spans if max(a,mask['start'])<=min(b,mask['end'])]

def active(mask,t):return mask['enabled'] and any(a-1e-6<=t<=b+1e-6 for a,b in intervals(mask))


def track_rectangle(previous,current,rect):
    """Local normalized correlation, translation only. Reject weak/ambiguous matches."""
    from scipy.signal import fftconvolve
    height,width=previous.shape
    x,y,w,h=rect
    x0=max(0,min(width,round(x*width)));y0=max(0,min(height,round(y*height)))
    x1=max(0,min(width,round((x+w)*width)));y1=max(0,min(height,round((y+h)*height)))
    if x1-x0<8 or y1-y0<8:raise ValueError('Mask left the image; automatic tracking stopped. Add manual keys outside the image.')
    # Track an interior patch so its search can move across an image edge.
    inset_x=(x1-x0)//4;inset_y=(y1-y0)//4
    x0+=inset_x;x1-=inset_x;y0+=inset_y;y1-=inset_y
    template=previous[y0:y1,x0:x1].astype(float)
    if min(template.shape)<6 or template.std()<3:raise ValueError('Mask has too little texture. Enlarge it or add a manual keyframe.')
    radius=max(12,min(64,round(max(template.shape)*.4)))
    left=max(0,x0-radius);top=max(0,y0-radius)
    search=current[top:min(height,y1+radius),left:min(width,x1+radius)].astype(float)
    zero=template-template.mean();kernel=np.ones(template.shape);n=template.size
    sums=fftconvolve(search,kernel,mode='valid');squares=fftconvolve(search*search,kernel,mode='valid')
    variance=np.maximum(0,squares-sums*sums/n)
    scores=fftconvolve(search,zero[::-1,::-1],mode='valid')/np.sqrt(np.maximum(variance*np.sum(zero*zero),1e-9))
    dy,dx=np.unravel_index(np.argmax(scores),scores.shape);score=float(scores[dy,dx])
    rivals=scores.copy();rivals[max(0,dy-3):dy+4,max(0,dx-3):dx+4]=-1
    if score<.60 or (rivals.max()>.95*score):raise ValueError('Tracking lost or ambiguous. Correct the mask at this point and track again.')
    nx=x+(left+dx-x0)/width;ny=y+(top+dy-y0)/height
    return [nx,ny,w,h],score
