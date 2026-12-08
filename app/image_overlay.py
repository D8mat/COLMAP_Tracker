"""Image canvas: one transform for video, grid, geometry and loupe."""
from playback_diagnostics import timed
import math
from PySide6.QtCore import Qt,QPointF,QRectF,QSize,Signal
from PySide6.QtGui import QPainter,QColor,QPen,QImage,QPixmap
from PySide6.QtWidgets import QLabel,QSizePolicy
from scene_geometry import transform_matrix
from floor_grid import project_floor
from overlay_renderer import CalibratedRenderer
from reprojection_overlay import ReprojectionOverlay


class OverlayImage(QLabel):
    view_changed=Signal()
    def __init__(self,text,viewport):
        super().__init__(text);self.viewport=viewport;self.camera=None;self.enabled_overlay=True;self.opacity=.65
        # QLabel normally advertises the current pixmap's dimensions to layouts.
        # On Retina this feeds decoded pixel sizes back into window sizing.
        # This canvas scales/clips its own content; media must never size the window.
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.enabled_grid=False;self.enabled_points=False;self.enabled_mesh=False
        self.cloud_size=3.;self.cloud_color='RGB';self.renderer=CalibratedRenderer();self.overlay_error=''
        self.reprojection=ReprojectionOverlay();self.preview_limit=0;self.overlay_limit=1600
        self.native_size=QSize();self.zoom=None;self.pan=QPointF();self.pan_start=None;self.loupe=False;self.hide_overlays=False;self.cursor_point=None
        self.setMouseTracking(True);self.setToolTip('Wheel: zoom at cursor · Middle/right drag: pan · Fit / 100% in toolbar')

    def set_native_size(self,size):self.native_size=QSize(size)

    def sizeHint(self):return QSize(320,240)

    def minimumSizeHint(self):return QSize(0,0)

    def scale_factor(self):
        size=self.native_size
        if not size.isValid():return 1.
        return self.zoom if self.zoom is not None else min(self.width()/size.width(),self.height()/size.height())

    def image_rect(self):
        size=self.native_size if self.native_size.isValid() else (self.pixmap().size() if self.pixmap() else QSize(1,1))
        width,height=size.width()*self.scale_factor(),size.height()*self.scale_factor()
        return QRectF((self.width()-width)/2+self.pan.x(),(self.height()-height)/2+self.pan.y(),width,height)

    def decode_size(self):
        if not self.native_size.isValid():return self.size()
        scale=max(self.scale_factor()*self.devicePixelRatioF(),1. if self.loupe else 0.)
        result=self.native_size*min(1.,scale)
        if self.preview_limit and max(result.width(),result.height())>self.preview_limit:
            result=result.scaled(QSize(self.preview_limit,self.preview_limit),Qt.KeepAspectRatio)
        return result

    def fit_image(self):
        self.zoom=None;self.pan=QPointF();self.view_changed.emit();self.update()

    def actual_size(self):
        self.zoom=1./self.devicePixelRatioF();self.pan=QPointF();self.view_changed.emit();self.update()

    def wheelEvent(self,event):
        if not self.native_size.isValid():return
        anchor=event.position();center=QPointF(self.width()/2,self.height()/2);old=self.scale_factor()
        self.zoom=max(.02,min(8.,old*math.exp(event.angleDelta().y()/120*.15)))
        self.pan=anchor-center-(anchor-center-self.pan)*(self.zoom/old)
        self.view_changed.emit();self.update();event.accept()

    def mousePressEvent(self,event):
        if event.button() in (Qt.MiddleButton,Qt.RightButton):self.pan_start=event.position();self.setCursor(Qt.ClosedHandCursor)
        else:super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        self.cursor_point=event.position()
        if self.pan_start is not None:self.pan+=event.position()-self.pan_start;self.pan_start=event.position()
        self.update()

    def mouseReleaseEvent(self,event):self.pan_start=None;self.unsetCursor()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.zoom is None:self.view_changed.emit()

    @timed('Image paint')
    def paintEvent(self,event):
        painter=QPainter(self)
        self.draw_canvas(painter,self.pixmap(),self.image_rect(),QRectF(self.rect()))
        painter.end()

    def export_image(self,image):
        # Render the full image directly, independent of widget size, Retina,
        # inspection zoom/pan, loupe and interactive preview resolution limits.
        size=image.size() if image is not None and not image.isNull() else self.native_size
        result=QImage(size,QImage.Format_RGB32);result.fill(QColor('#171717'))
        painter=QPainter(result)
        try:
            self.draw_canvas(painter,QPixmap.fromImage(image) if image is not None else None,
                             QRectF(0,0,size.width(),size.height()),QRectF(0,0,size.width(),size.height()),export=True)
        finally:painter.end()
        return result

    def draw_canvas(self,painter,pix,rect,bounds,export=False):
        painter.fillRect(bounds,QColor('#171717'));self.overlay_error=''
        if pix is None or pix.isNull():
            painter.setPen(QColor('#d7d7d7'));painter.drawText(bounds,Qt.AlignCenter|Qt.TextWordWrap,self.text());return
        overlay=None;grid=None
        if not self.hide_overlays:self.reprojection.prepare(self.camera,self.viewport.pose,rect)
        if not self.hide_overlays and self.camera is not None and self.viewport.pose is not None:
            draw_objects=self.enabled_overlay and any(o.get('visible',True) for o in self.viewport.objects)
            draw_points=self.enabled_points and len(self.viewport.points)>0
            draw_mesh=self.enabled_mesh and self.viewport.mesh is not None
            if draw_objects or draw_points or draw_mesh:
                try:
                    # Bound the distortion-map allocation when inspecting a full-resolution image.
                    render_size=pix.size().scaled(QSize(self.overlay_limit,self.overlay_limit),Qt.KeepAspectRatio) if not export and max(pix.width(),pix.height())>self.overlay_limit else pix.size()
                    overlay=self.renderer.render(self.viewport,self.camera,render_size,points=draw_points,mesh=draw_mesh,objects=draw_objects,point_size=self.cloud_size,point_color=self.cloud_color);self.overlay_error=''
                except Exception as exc:self.overlay_error=str(exc)
            else:self.overlay_error=''
            if self.enabled_grid:grid=project_floor(transform_matrix(self.viewport.scene_transform)@self.viewport.pose,self.camera,self.viewport.floor_spacing,self.viewport.floor_height)
        def draw_content():
            painter.save();painter.setClipRect(rect,Qt.IntersectClip);painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap(rect,pix,QRectF(pix.rect()))
            if grid is not None:
                for segment,axis in zip(*grid):
                    painter.setPen(QPen(QColor(155,177,202,130) if axis==0 else QColor('#f0304d' if axis==1 else '#81cd00'),1 if axis==0 else 1.6))
                    a,b=segment;painter.drawLine(QPointF(rect.left()+a[0]*rect.width(),rect.top()+a[1]*rect.height()),QPointF(rect.left()+b[0]*rect.width(),rect.top()+b[1]*rect.height()))
            if overlay is not None:painter.setOpacity(self.opacity);painter.drawImage(rect,overlay);painter.setOpacity(1.)
            if not self.hide_overlays:self.reprojection.draw(painter,rect)
            painter.restore()
        draw_content()
        if not export and self.loupe and self.cursor_point is not None and rect.contains(self.cursor_point):
            lens=QRectF(self.width()-162,12,150,150);painter.save();painter.setClipRect(lens);painter.fillRect(lens,QColor('#171717'))
            painter.translate(lens.center());painter.scale(3,3);painter.translate(-self.cursor_point);draw_content();painter.restore()
            painter.setPen(QPen(QColor('#7cadf0'),2));painter.drawRect(lens)
        if not self.hide_overlays and hasattr(self,'motion_masks'):self.motion_masks.draw(painter,rect)
        if self.overlay_error:
            painter.setPen(QColor('#d7d7d7'));painter.drawText(bounds.adjusted(8,8,-8,-8),Qt.TextWordWrap,'Overlay: '+self.overlay_error)
        if not self.hide_overlays:self.reprojection.legend(painter,bounds)
