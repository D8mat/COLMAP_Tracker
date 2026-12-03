"""Prepare tracking images and matching COLMAP per-image exclusion masks."""
import json
import sys
import subprocess
from pathlib import Path
from motion_masks import active,rectangle,vertices,validate_masks


def export_masks(settings,folder):
    if settings.get('qt_packages'):sys.path.insert(0,settings['qt_packages'])
    from PySide6.QtGui import QImage,QImageReader,QPainter,QColor,QPolygonF
    from PySide6.QtCore import QRectF,QPointF,Qt
    masks=settings['motion_masks'];validate_masks(masks)
    folder=Path(folder);target=folder.parent/'masks';target.mkdir(exist_ok=True)
    images=sorted(folder.glob('frame_*'))
    if not images:raise ValueError('No images available for mask export.')
    indices=None
    if settings.get('sequence'):
        from image_sequence import sampled_indices
        seq=settings['sequence'];indices=sampled_indices(len(seq['files']),seq['fps'],settings['fps'],settings['duration'])
        if len(indices)!=len(images):raise ValueError('Mask/image sampling mismatch.')
    for i,path in enumerate(images):
        size=QImageReader(str(path)).size()
        if not size.isValid():raise ValueError('Cannot read image dimensions: '+str(path))
        t=indices[i]/seq['fps'] if indices is not None else i/settings['fps']
        image=QImage(size,QImage.Format_RGB32);image.fill(QColor('white'))
        painter=QPainter(image)
        for mask in masks:
            if active(mask,t):
                if mask.get('shape')=='raster':
                    from ai_raster import raster_path,tinted_mask
                    painter.drawImage(QRectF(0,0,size.width(),size.height()),tinted_mask(raster_path(mask,t),(0,0,0),255))
                    continue
                if mask.get('shape')=='polygon':
                    painter.setPen(Qt.NoPen);painter.setBrush(QColor('black'))
                    painter.drawPolygon(QPolygonF([QPointF(x*size.width(),y*size.height()) for x,y in vertices(mask,t)]),Qt.OddEvenFill)
                    continue
                x,y,w,h=rectangle(mask,t)
                # Conservative pixel coverage; no antialiasing at exclusion boundaries.
                import math
                left=math.floor(x*size.width());top=math.floor(y*size.height())
                right=math.ceil((x+w)*size.width());bottom=math.ceil((y+h)*size.height())
                painter.fillRect(QRectF(left,top,right-left,bottom-top),QColor('black'))
        painter.end()
        if not image.save(str(target/(path.name+'.png'))):raise ValueError('Cannot save image mask.')
    print(f'Exported {len(images)} per-image masks',flush=True)


def prepare(settings,folder):
    if settings.get('sequence'):
        from image_sequence import prepare_frames
        prepare_frames(settings,folder)
    else:
        command=[settings['ffmpeg'],'-hide_banner','-nostdin','-n','-i',settings['video']]
        if settings['duration']>0:command+=['-t',str(settings['duration'])]
        command+=['-vf','fps='+str(settings['fps']),'-q:v','2',str(Path(folder)/'frame_%06d.jpg')]
        subprocess.run(command,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    export_masks(settings,folder)


if __name__=='__main__':prepare(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')),sys.argv[2])
