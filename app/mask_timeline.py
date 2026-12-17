"""Mask coverage and keyframe markers aligned with the playback slider."""
import bisect
from PySide6.QtCore import Qt,QPointF,QRectF
from PySide6.QtGui import QPainter,QColor,QPen,QPolygonF
from PySide6.QtWidgets import QWidget,QToolTip,QStyle,QStyleOptionSlider


class MaskTimeline(QWidget):
    def __init__(self,w):
        super().__init__();self.w=w;self.setFixedHeight(30);self.setMouseTracking(True)
        self.setToolTip('Green: frames in RAM. Mask ranges above; mask keyframes below. Click a diamond to select its mask and seek.')
        w.slider.rangeChanged.connect(lambda *_:self.invalidate());w.slider.valueChanged.connect(lambda *_:self.update())
        self.cache=None
    def invalidate(self):self.cache=None;self.update()
    def available(self):
        w=self.w
        return hasattr(w,'mask_panel') and (w.source_mode or not getattr(w,'model_video','') or w.model_video==w.video.text())
    def value_at(self,t):
        w=self.w
        if w.sequence.active:return 1+t*w.sequence.data['fps']
        return t*1000 if w.source_mode else 1+t*w.model_fps
    def frame_at(self,t):
        w=self.w
        if w.sequence.active:return max(1,min(len(w.sequence.data['files']),1+round(t*w.sequence.data['fps'])))
        if w.source_mode:
            stamps=w.transport.stamps
            if not stamps:return None
            i=bisect.bisect_left(stamps,t);i=min(len(stamps)-1,i)
            if i and abs(stamps[i-1]-t)<=abs(stamps[i]-t):i-=1
            return i+1
        return max(w.slider.minimum(),min(w.slider.maximum(),1+round(t*w.model_fps)))
    def x_at(self,t):
        slider=self.w.slider;opt=QStyleOptionSlider();slider.initStyleOption(opt)
        handle=slider.style().subControlRect(QStyle.CC_Slider,opt,QStyle.SC_SliderHandle,slider)
        margin=handle.width()/2;span=max(1,self.width()-2*margin)
        fraction=(self.value_at(t)-slider.minimum())/max(1,slider.maximum()-slider.minimum())
        if opt.upsideDown:fraction=1-fraction
        return margin+fraction*span
    def entries(self):
        if not self.available():return []
        w=self.w
        signature=(self.width(),w.slider.minimum(),w.slider.maximum(),w.source_mode,w.sequence.active,
                   w.sequence.data['fps'] if w.sequence.active else w.model_fps,w.mask_panel.list.currentRow())
        if self.cache is not None and self.cache[0]==signature:return self.cache[1]
        entries=[]
        for index,mask in enumerate(w.mask_panel.masks):
            keys=[];pixels=set()
            for key in mask['keys']:
                t=key[0]
                if mask['start']<=t<=mask['end']:
                    x=self.x_at(t);pixel=round(x)
                    if 0<=x<=self.width() and pixel not in pixels:keys.append((x,t));pixels.add(pixel)
            from motion_masks import intervals
            for lo,hi in intervals(mask):entries.append((index,mask,self.x_at(lo),self.x_at(hi),[(x,t) for x,t in keys if lo<=t<=hi]))
        self.cache=(signature,entries);return entries
    def paintEvent(self,event):
        painter=QPainter(self);painter.fillRect(self.rect(),QColor('#202020'))
        proxy=getattr(self.w,'proxy',None)
        if proxy and proxy.buffered and (self.w.sequence.active or not self.w.source_mode):
            fps=self.w.sequence.data['fps'] if self.w.sequence.active else self.w.model_fps
            width=abs(self.x_at(1/fps)-self.x_at(0)) if self.w.slider.maximum()>self.w.slider.minimum() else 3
            for frame in proxy.buffered:
                x=self.x_at((frame-1)/fps)
                painter.fillRect(QRectF(x-width/2,0,max(2,width),3),QColor('#47d58c'))
        entries=self.entries()
        if not entries:
            painter.setPen(QColor('#888888'));painter.drawText(self.rect(),Qt.AlignCenter,'Masks: no masks on this timeline');return
        selected=self.w.mask_panel.list.currentRow()
        # Draw selected mask last so its keys stay visible over other masks.
        for index,mask,left,right,keys in sorted(entries,key=lambda e:e[0]==selected):
            color=QColor('#ff607c' if index==selected else '#967580') if mask['enabled'] else QColor('#606060')
            painter.setPen(QPen(color,4 if index==selected else 2,Qt.SolidLine if mask['enabled'] else Qt.DashLine))
            painter.drawLine(QPointF(max(0,left),7),QPointF(min(self.width(),right),7)) if right>=0 and left<=self.width() else None
            painter.setPen(QPen(color,1));painter.setBrush(color)
            for x,t in keys:painter.drawPolygon(QPolygonF([QPointF(x,14),QPointF(x+4,19),QPointF(x,24),QPointF(x-4,19)]))
        w=self.w
        t=(w.slider.value()-1)/(w.sequence.data['fps'] if w.sequence.active else w.model_fps) if not w.source_mode or w.sequence.active else w.slider.value()/1000
        painter.setPen(QPen(QColor('#eeeeee'),1));x=self.x_at(t);painter.drawLine(QPointF(x,1),QPointF(x,28))
    def hit(self,x):
        hits=[(abs(px-x),index,t,mask) for index,mask,left,right,keys in self.entries() for px,t in keys if abs(px-x)<=6]
        selected=self.w.mask_panel.list.currentRow()
        return min(hits,key=lambda h:(h[0],h[1]!=selected)) if hits else None
    def mouseMoveEvent(self,event):
        hit=self.hit(event.position().x())
        if hit:
            _,index,t,mask=hit;frame=self.frame_at(t)
            text=f'{mask["name"]} — keyframe {frame if frame is not None else "(indexing)"} · {t:.3f} s'+(' · disabled' if not mask['enabled'] else '')
        else:
            matching=[mask for index,mask,left,right,keys in self.entries() if left<=event.position().x()<=right]
            text='; '.join(f'{m["name"]}: {m["start"]:.3f}–{m["end"]:.3f} s'+(' (disabled)' if not m['enabled'] else '') for m in matching) or 'Mask ranges above · keyframes below'
        QToolTip.showText(event.globalPosition().toPoint(),text,self)
    def mousePressEvent(self,event):
        if event.button()!=Qt.LeftButton:return
        w=self.w;panel=w.mask_panel
        if panel.worker or panel.drag or panel.pen_points:return
        hit=self.hit(event.position().x())
        if hit:
            _,index,t,mask=hit;frame=self.frame_at(t)
            if frame is None:return
            panel.abort_drag();panel.list.setCurrentRow(index);w.transport.go(frame)
            self.update()
