"""Raster AI masks retain holes and disconnected components; no contour approximation."""
import bisect
from pathlib import Path

def raster_path(mask,t):
    keys=mask['keys'];times=[key[0] for key in keys];i=min(len(keys)-1,bisect.bisect_left(times,t))
    if i and abs(times[i-1]-t)<=abs(times[i]-t):i-=1
    return Path(mask['cache'])/keys[i][1]

def tinted_mask(path,color=(255,70,100),alpha=100):
    from PySide6.QtGui import QImage,QColor
    import numpy as np
    source=QImage(str(path)).convertToFormat(QImage.Format_Grayscale8)
    if source.isNull():raise ValueError('Missing AI mask cache: '+str(path))
    values=np.frombuffer(source.constBits(),np.uint8).reshape(source.height(),source.bytesPerLine())[:,:source.width()]
    pixels=np.empty((source.height(),source.width(),4),np.uint8);pixels[:,:,:3]=color;pixels[:,:,3]=(values>0)*alpha
    return QImage(pixels.data,source.width(),source.height(),source.width()*4,QImage.Format_RGBA8888).copy()
