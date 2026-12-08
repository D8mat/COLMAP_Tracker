"""Source preview mask editor and cancellable, bounded local motion tracking."""
import copy
import subprocess
import tempfile
import time
from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt,QObject,QEvent,QThread,Signal,QPointF,QRectF,QTimer
from PySide6.QtGui import QImage,QPainter,QPen,QColor,QPolygonF
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QListWidget,
    QLabel,QDockWidget,QSpinBox,QDoubleSpinBox,QCheckBox,QComboBox,QScrollArea)
from motion_masks import rectangle,geometry,vertices,put_key,active,track_rectangle,validate_masks
from ai_progress_view import AIProgressView
from pipeline import CONFIG


def gray(image):
    image=image.scaled(640,640,Qt.KeepAspectRatio,Qt.SmoothTransformation).convertToFormat(QImage.Format_Grayscale8)
    return np.frombuffer(image.constBits(),np.uint8).reshape(image.height(),image.bytesPerLine())[:,:image.width()].copy()


class MaskWorker(QThread):
    result=Signal(object,str);progress=Signal(int)
    def __init__(self,path,sequence,start,end,fps,rect,samples=None):
        super().__init__();self.path=path;self.sequence=copy.deepcopy(sequence);self.start_time=start;self.end_time=end;self.samples=copy.deepcopy(samples);self.rect=list(rect)

    def run(self):
        keys=[];message='Tracking complete'
        try:
            direction=1 if self.end_time>=self.start_time else -1
            from mask_frames import frame_samples,source_stamps,frame_filter
            samples=self.samples if self.samples is not None else frame_samples(source_stamps(self.path,self.sequence,self.isInterruptionRequested),self.start_time,self.end_time)
            times=[t for index,t in samples];count=len(times)
            indices=dict((t,index) for index,t in samples)
            with tempfile.TemporaryDirectory(prefix='alien-mask-') as temp:
                if self.sequence:
                    from preview_cache import FrameCache
                    def read(t):
                        index=indices[t]
                        return FrameCache.decode(str(Path(self.path)/self.sequence['files'][index]),(640,640))
                else:
                    low=min(times);output=str(Path(temp)/'%06d.png')
                    command=[CONFIG['ffmpeg'],'-v','error','-nostdin','-i',self.path,
                        '-vf',frame_filter(samples,640),'-vsync','0',
                        '-frames:v',str(count),output]
                    with (Path(temp)/'ffmpeg.log').open('w+') as log:
                        process=subprocess.Popen(command,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                        try:
                            while process.poll() is None:
                                if self.isInterruptionRequested():
                                    process.terminate();break
                                time.sleep(.04)
                            process.wait(timeout=5)
                        finally:
                            if process.poll() is None:process.kill();process.wait()
                        if self.isInterruptionRequested():self.result.emit([],'Tracking cancelled');return
                        if process.returncode:
                            log.seek(0);raise ValueError('Cannot decode tracking frames: '+log.read()[-600:])
                    files=sorted(Path(temp).glob('*.png'))
                    if len(files)!=count:raise ValueError('Could not decode the requested range. Shorten it and try again.')
                    ordered=files if direction>0 else list(reversed(files))
                    paths=dict(zip(times,ordered))
                    def read(t):return QImage(str(paths[t]))
                previous=None;rect=self.rect
                for i,t in enumerate(times):
                    if self.isInterruptionRequested():message='Tracking cancelled; partial result discarded';keys=[];break
                    image=read(t)
                    if image.isNull():raise ValueError('Cannot read tracking image.')
                    current=gray(image)
                    if previous is not None:
                        if current.shape!=previous.shape:raise ValueError('Image dimensions changed.')
                        try:rect,score=track_rectangle(previous,current,rect)
                        except ValueError as exc:
                            message=f'Stopped at {t:.3f} s: {exc}';break
                        keys.append([t,*rect])
                    previous=current;self.progress.emit(i)
        except Exception as exc:message=str(exc)
        if self.isInterruptionRequested():keys=[];message='Tracking cancelled; partial result discarded'
        self.result.emit(keys,message)


class MaskPanel(QObject):
    def __init__(self,w):
        super().__init__(w);self.w=w;self.masks=[];self.worker=None;self.drag=None;self.drawing=False;self.loading=False;self.pen_points=[];self.pen_time=None;self.pen_hover=None;self.ai_points=[];self.ai_time=None;self.ai_index=-1;self.raster_images={}
        self.panel=QWidget();layout=QVBoxLayout(self.panel);layout.setAlignment(Qt.AlignTop)
        self.info=QLabel('Rectangle: drag. Pen tool: click vertices; close on the first point or press Enter. Drag a vertex to reshape or inside to move. Zoom out to draw beyond the image.');self.info.setWordWrap(True);layout.addWidget(self.info)
        self.list=QListWidget();self.list.setFixedHeight(120);self.list.currentRowChanged.connect(self.selected);layout.addWidget(self.list)
        self.tool=QComboBox();self.tool.addItems(['Rectangle','Pen tool (polygon)','AI object (SAM 2.1 Tiny)']);self.tool.currentIndexChanged.connect(lambda _:self.abort_drag());layout.addWidget(self.tool)
        row=QHBoxLayout();layout.addLayout(row)
        self.add=QPushButton('Draw mask');self.add.setCheckable(True);self.add.toggled.connect(self.arm);row.addWidget(self.add)
        remove=QPushButton('Delete mask');remove.clicked.connect(self.remove);row.addWidget(remove)
        self.ai_new=QPushButton('New AI object (click)');self.ai_new.clicked.connect(self.new_ai_object);layout.addWidget(self.ai_new)
        self.ai_device=QComboBox();self.ai_device.addItems(['AI device: Auto','AI device: CPU','AI device: MPS']);layout.addWidget(self.ai_device)
        self.ai_help=QPushButton('AI setup instructions');self.ai_help.clicked.connect(self.show_ai_setup);layout.addWidget(self.ai_help)
        self.finish=QPushButton('Finish polygon (Enter)');self.finish.clicked.connect(self.finish_polygon);layout.addWidget(self.finish)
        self.enabled=QCheckBox('Exclude from tracking');self.enabled.toggled.connect(self.controls);layout.addWidget(self.enabled)
        row=QHBoxLayout();layout.addLayout(row);row.addWidget(QLabel('Active seconds'))
        self.start=QDoubleSpinBox();self.end=QDoubleSpinBox()
        for field in (self.start,self.end):field.setRange(0,1e7);field.setDecimals(3);field.setKeyboardTracking(False);row.addWidget(field);field.valueChanged.connect(self.controls)
        row=QHBoxLayout();layout.addLayout(row)
        self.steps=QSpinBox();self.steps.setRange(0,300);self.steps.setValue(0);self.steps.setSpecialValueText('To clip boundary');self.steps.setToolTip('0: track to the end or beginning of the clip. Set a number only to limit the run.');row.addWidget(QLabel('Frame limit (0 = all)'));row.addWidget(self.steps)
        row.addWidget(QLabel('Every source frame'))
        row=QHBoxLayout();layout.addLayout(row)
        for title,direction in [('Track backward',-1),('Track forward',1)]:
            button=QPushButton(title);button.clicked.connect(lambda checked=False,d=direction:self.track(d));row.addWidget(button)
        self.ai_live=AIProgressView();layout.addWidget(self.ai_live)
        self.cancel=QPushButton('Cancel tracking');self.cancel.clicked.connect(self.stop);self.cancel.setEnabled(False);layout.addWidget(self.cancel)
        delete_key=QPushButton('Remove key at current time');delete_key.clicked.connect(self.remove_key);layout.addWidget(delete_key)
        self.status=QLabel('Masks affect the next solve. Source preview only.');self.status.setWordWrap(True);layout.addWidget(self.status);layout.addStretch()
        self.dock=QDockWidget('Motion masks',w);self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);self.scroll.setWidget(self.panel);self.dock.setWidget(self.scroll);w.addDockWidget(Qt.RightDockWidgetArea,self.dock);self.dock.hide()
        self.menu=w.menuBar().addMenu('Masks');self.menu.addAction(self.dock.toggleViewAction())
        w.video_widget.motion_masks=self;w.video_widget.installEventFilter(self)
        w.video.textChanged.connect(self.source_changed)
        self.arm_timer=QTimer(self);self.arm_timer.setInterval(100);self.arm_timer.timeout.connect(self.finish_arm)
        self.arm_deadline=0.;self.priming=False

    def source_changed(self,*args):
        self.w._source_timestamp=None;self.w._source_image=None;self.w.video_widget.clear()
        if not self.worker and (self.masks or self.pen_points or self.add.isChecked()):self.restore([])

    def document(self):return copy.deepcopy(self.masks)
    def restore(self,masks):
        self.ai_live.clear()
        validate_masks(masks);self.raster_images={};self.ai_points=[];self.ai_time=None;self.ai_index=-1;self.masks=copy.deepcopy(masks);self.drag=None;self.add.setChecked(False);self.refresh()
    def refresh(self):
        if hasattr(self.w,'mask_timeline'):self.w.mask_timeline.invalidate()
        index=self.list.currentRow();self.list.blockSignals(True);self.list.clear()
        for mask in self.masks:self.list.addItem(mask['name']+f' ({len(mask["keys"])} keys)')
        self.list.setCurrentRow(min(max(0,index),len(self.masks)-1));self.list.blockSignals(False);self.selected();self.w.video_widget.update()
    def current(self):
        i=self.list.currentRow();return self.masks[i] if 0<=i<len(self.masks) else None
    def selected(self,*args):
        self.loading=True;mask=self.current()
        for field in (self.enabled,self.start,self.end):field.setEnabled(mask is not None)
        if mask:
            self.enabled.setChecked(mask['enabled']);self.start.setValue(mask['start']);self.end.setValue(mask['end'])
        self.loading=False;self.w.video_widget.update()
        if hasattr(self.w,'mask_timeline'):self.w.mask_timeline.invalidate()
    def changed(self):
        self.refresh()
        if hasattr(self.w,'history'):self.w.history.capture()
    def controls(self,*args):
        mask=self.current()
        if self.loading or mask is None or self.worker:return
        mask.update(enabled=self.enabled.isChecked(),start=min(self.start.value(),self.end.value()),end=max(self.start.value(),self.end.value()));self.changed()
    def time(self):
        w=self.w
        if w.sequence.active:return (w.sequence.frame-1)/w.sequence.data['fps']
        return w._source_timestamp
    def samples(self,start,end,limit=True):
        from mask_frames import frame_samples
        w=self.w
        stamps=([i/w.sequence.data['fps'] for i in range(len(w.sequence.data['files']))]
                if w.sequence.active else w.transport.stamps)
        try:return frame_samples(stamps,start,end,self.steps.value() if limit else 0)
        except ValueError as exc:self.notice(str(exc));return []
    def duration(self):
        w=self.w
        if w.sequence.active:return (len(w.sequence.data['files'])-1)/w.sequence.data['fps']
        return w.transport.stamps[-1] if w.transport.stamps else max(0.,w.player.duration()/1000.-.001)
    def notice(self,message):
        self.status.setText(message);self.w.status.setText(message)
    def busy(self):return bool(self.worker or self.w.job or self.w.loader or self.w.mesh_panel.running)
    def ready(self):
        if self.busy():self.notice('Finish or cancel the current operation before editing masks.');return False
        if not self.w.source_mode:self.notice('Use Draw mask to open the source preview.');return False
        if self.time() is None:self.notice('Waiting for a decoded source frame.');return False
        pix=self.w.video_widget.pixmap()
        if pix is None or pix.isNull():self.notice('Waiting for the source image to load.');return False
        return True
    def arm(self,on):
        if not on:
            self.arm_timer.stop();self.drawing=False;self.drag=None;self.pen_points=[];self.pen_time=None;self.pen_hover=None
            if self.priming:self.w.player.pause();self.priming=False
            self.add.setText('Draw mask');self.w.video_widget.unsetCursor();self.w.video_widget.update();return
        if self.busy():
            self.add.setChecked(False);self.notice('Finish or cancel the current operation before drawing a mask.');return
        w=self.w
        if not w.sequence.selected and not Path(w.video.text()).is_file():
            self.add.setChecked(False);self.notice('No source loaded. Open a video or image sequence first.');return
        if self.tool.currentIndex()==2:
            from ai_mask_worker import ai_ready
            if not ai_ready():self.add.setChecked(False);self.show_ai_setup();return
        w.pause();w.hide_overlay_toggle.setChecked(False)
        if not w.source_mode:
            target=max(0.,(w.frame-1)/w.model_fps) if w.poses else 0.
            w.video_widget.clear();w._source_image=None;w._source_timestamp=None;w.preview_source()
            if w.sequence.active:w.sequence.request(1+round(target*w.sequence.data['fps']))
            else:
                w.pending_source_position=round(target*1000)
                if w.player.duration()>0:
                    w.player.setPosition(min(w.pending_source_position,w.player.duration()));del w.pending_source_position
        pix=w.video_widget.pixmap()
        if not w.sequence.active and (pix is None or pix.isNull()):
            self.priming=True;w.player.play()
        self.add.setText('Preparing mask…');self.arm_deadline=time.monotonic()+15
        self.arm_timer.start();self.finish_arm()
    def finish_arm(self):
        if not self.add.isChecked():self.arm_timer.stop();return
        if self.busy() or not self.w.source_mode:
            self.add.setChecked(False);self.notice('Drawing cancelled: preview or operation changed.');return
        pix=self.w.video_widget.pixmap()
        if self.priming and pix is not None and not pix.isNull():
            self.w.player.pause();self.priming=False
        if not self.ready():
            if time.monotonic()>self.arm_deadline:
                reason=self.w.player.errorString() or self.status.text()
                self.add.setChecked(False);self.notice('Source preview unavailable: '+reason+' Try reopening the source video.')
            return
        self.arm_timer.stop()
        if self.priming:self.w.player.pause();self.priming=False
        self.drawing=True;self.add.setText('Cancel drawing (Esc)')
        self.w.video_widget.setCursor(Qt.CrossCursor);self.w.video_widget.setFocus()
        if self.tool.currentIndex()==2:
            self.notice('AI: click the object; Shift-click excludes background. Each click refines the mask. Then Track forward/backward.');return
        self.notice('Pen: LEFT click to add points, click the first point or Enter to close; Backspace removes the last point; Esc cancels.' if self.tool.currentIndex()==1 else 'Draw mask: hold the LEFT mouse button and drag a rectangle over the source image. Esc cancels.')
    def remove(self):
        if self.worker:return
        i=self.list.currentRow()
        if i>=0:self.masks.pop(i);self.changed()
    def remove_key(self):
        mask=self.current();t=self.time()
        if self.worker or mask is None or t is None:return
        fps=self.w.sequence.data['fps'] if self.w.sequence.active else 30.
        stamps=self.w.transport.stamps
        if not self.w.sequence.active and len(stamps)>1:
            i=max(1,min(len(stamps)-1,self.w.transport.source_frame-1));fps=1/max(1e-6,stamps[i]-stamps[i-1])
        nearest=min(mask['keys'],key=lambda k:abs(k[0]-t))
        keys=[k for k in mask['keys'] if k is not nearest] if abs(nearest[0]-t)<=.5/fps+1e-5 else mask['keys']
        if keys and len(keys)<len(mask['keys']):mask['keys']=keys;self.changed()
    def point(self,p):
        r=self.w.video_widget.image_rect()
        return [(p.x()-r.x())/r.width(),(p.y()-r.y())/r.height()]
    def screen_polygon(self,points):
        r=self.w.video_widget.image_rect()
        return QPolygonF([QPointF(r.x()+x*r.width(),r.y()+y*r.height()) for x,y in points])
    def finish_polygon(self):
        if not self.drawing or self.tool.currentIndex()!=1:return
        if self.pen_time is not None and abs(self.time()-self.pen_time)>1e-5:
            self.abort_drag();self.notice('Frame changed. Start the polygon on the new frame.');return
        if len(self.pen_points)<3:self.notice('Add at least three points to close the polygon.');return
        points=self.pen_points
        area=abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1])))/2
        if area<1e-8:self.notice('Polygon has no area. Move or add points before closing.');return
        values=[v for point in points for v in point]
        self.masks.append(dict(name=f'Mask {len(self.masks)+1}',shape='polygon',enabled=True,start=0.,end=self.duration(),keys=[[self.pen_time,*values]]))
        self.add.setChecked(False);self.refresh();self.list.setCurrentRow(len(self.masks)-1);self.changed();self.notice('Polygon created. Drag vertices to reshape it or drag inside to move it.')
    def pen_key(self,key):
        if not self.drawing or self.tool.currentIndex()!=1:return False
        if key in (Qt.Key_Return,Qt.Key_Enter):self.finish_polygon();return True
        if key==Qt.Key_Backspace:
            if self.pen_points:self.pen_points.pop();self.w.video_widget.update()
            return True
        return False
    def eventFilter(self,obj,event):
        if self.worker:return False
        if event.type()==QEvent.MouseButtonPress and event.button()==Qt.LeftButton and self.dock.isVisible():
            if not self.ready():return False
            self.w.pause();point=self.point(event.position());t=self.time()
            if self.drawing:
                if self.tool.currentIndex()==2:
                    if not obj.image_rect().contains(event.position()):return True
                    self.ai_click(point,t,0 if event.modifiers() & Qt.ShiftModifier else 1);return True
                if self.tool.currentIndex()==1:
                    if self.pen_time is not None and abs(t-self.pen_time)>1e-5:
                        self.abort_drag();self.notice('Frame changed. Start the polygon on the new frame.');return True
                    if self.pen_points and (event.position()-self.screen_polygon(self.pen_points)[0]).manhattanLength()<12 and len(self.pen_points)>=3:
                        self.finish_polygon();return True
                    if len(self.pen_points)>=256:self.notice('Maximum 256 polygon points. Close the polygon.');return True
                    if not self.pen_points:self.pen_time=t
                    self.pen_points.append(point);self.pen_hover=point;obj.update();return True
                self.drag=dict(mode='new',point=point,t=t,rect=[*point,.001,.001]);return True
            mask=self.current()
            if mask and mask.get('shape')!='raster' and active(mask,t):
                g=geometry(mask,t);points=vertices(mask,t);poly=self.screen_polygon(points)
                for i,corner in enumerate(poly):
                    if (event.position()-corner).manhattanLength()<12:
                        if mask.get('shape')=='polygon':self.drag=dict(mode='vertex',vertex=i,point=point,t=t,rect=g,original=g)
                        else:self.drag=dict(mode='resize',point=list(points[(i+2)%4]),t=t,rect=g)
                        return True
                if poly.containsPoint(event.position(),Qt.OddEvenFill):
                    self.drag=dict(mode='polygon_move' if mask.get('shape')=='polygon' else 'move',point=point,t=t,rect=g,original=g);return True
            for i,mask in reversed(list(enumerate(self.masks))):
                if mask.get('shape')!='raster' and active(mask,t) and self.screen_polygon(vertices(mask,t)).containsPoint(event.position(),Qt.OddEvenFill):self.list.setCurrentRow(i);return True
        elif event.type()==QEvent.MouseMove:
            if self.drag:self.update_drag(event.position());obj.update();return True
            if self.drawing and self.tool.currentIndex()==1:self.pen_hover=self.point(event.position());obj.update();return True
        elif event.type()==QEvent.MouseButtonRelease and event.button()==Qt.LeftButton and self.drag:
            self.update_drag(event.position())
            d=self.drag;self.drag=None;r=d['rect']
            if d['mode'] in ('vertex','polygon_move') or min(r[2:])>.002:
                if d['mode']=='new':
                    self.masks.append(dict(name=f'Mask {len(self.masks)+1}',enabled=True,start=0.,end=self.duration(),keys=[[d['t'],*r]]));self.refresh();self.list.setCurrentRow(len(self.masks)-1);self.add.setChecked(False)
                else:put_key(self.current(),d['t'],r)
                self.changed()
            obj.update();return True
        return False
    def update_drag(self,position):
        p=self.point(position);a=self.drag['point'];mode=self.drag['mode']
        if mode=='vertex':
            r=list(self.drag['original']);index=self.drag['vertex']*2;r[index:index+2]=p
        elif mode=='polygon_move':r=[v+p[i%2]-a[i%2] for i,v in enumerate(self.drag['original'])]
        elif mode=='move':
            x,y,width,height=self.drag['original'];r=[x+p[0]-a[0],y+p[1]-a[1],width,height]
        else:r=[min(p[0],a[0]),min(p[1],a[1]),abs(p[0]-a[0]),abs(p[1]-a[1])]
        self.drag['rect']=r
    def abort_drag(self):
        self.drag=None;self.add.setChecked(False);self.w.video_widget.update();self.status.setText('Mask edit cancelled. Existing masks are unchanged.')
    def draw(self,painter,rect):
        t=self.time()
        if t is None:return
        painter.save()
        for i,mask in enumerate(self.masks):
            if not active(mask,t):continue
            if mask.get('shape')=='raster':
                from ai_raster import raster_path,tinted_mask
                path=str(raster_path(mask,t))
                try:
                    if path not in self.raster_images:
                        if len(self.raster_images)>=8:self.raster_images.pop(next(iter(self.raster_images)))
                        self.raster_images[path]=tinted_mask(path)
                    painter.drawImage(rect,self.raster_images[path])
                except ValueError:
                    painter.setPen(QColor('#ff607c'));painter.drawText(rect.topLeft()+QPointF(8,20),'Missing AI mask cache')
                continue
            g=self.drag['rect'] if self.drag and self.drag['mode']!='new' and i==self.list.currentRow() else geometry(mask,t)
            if mask.get('shape')=='polygon':points=list(zip(g[::2],g[1::2]))
            else:
                x,y,w,h=g;points=[(x,y),(x+w,y),(x+w,y+h),(x,y+h)]
            self.draw_shape(painter,points,mask['name'],i==self.list.currentRow() and self.dock.isVisible(),rect)
        if self.drag and self.drag['mode']=='new':
            x,y,w,h=self.drag['rect'];self.draw_shape(painter,[(x,y),(x+w,y),(x+w,y+h),(x,y+h)],'New mask',True)
        if self.ai_time is not None and abs(t-self.ai_time)<1e-5 and self.tool.currentIndex()==2:
            for x,y,label in self.ai_points:
                painter.setPen(QPen(QColor('#5cff95' if label else '#ff607c'),2));painter.setBrush(Qt.NoBrush);painter.drawEllipse(QPointF(rect.x()+x*rect.width(),rect.y()+y*rect.height()),5,5)
        if self.pen_points:
            points=self.pen_points+([self.pen_hover] if self.pen_hover else [])
            painter.setBrush(Qt.NoBrush);painter.setPen(QPen(QColor('#ff607c'),2));painter.drawPolyline(self.screen_polygon(points))
            for point in self.screen_polygon(self.pen_points):painter.fillRect(QRectF(point.x()-4,point.y()-4,8,8),QColor('white'))
        painter.restore()
    def draw_shape(self,painter,points,name,selected,rect=None):
        poly=(QPolygonF([QPointF(rect.x()+x*rect.width(),rect.y()+y*rect.height()) for x,y in points])
              if rect is not None else self.screen_polygon(points))
        painter.setBrush(QColor(230,60,90,65));painter.setPen(QPen(QColor('#ff607c'),2 if selected else 1));painter.drawPolygon(poly,Qt.OddEvenFill)
        painter.drawText(poly[0]+QPointF(4,15),name)
        if selected:
            for p in poly:painter.fillRect(QRectF(p.x()-3,p.y()-3,6,6),QColor('white'))
    def new_ai_object(self):
        if self.busy():return
        self.abort_drag();self.list.setCurrentRow(-1);self.ai_index=-1;self.ai_time=None;self.ai_points=[]
        self.tool.setCurrentIndex(2);self.add.setChecked(True)
    def show_ai_setup(self):
        from PySide6.QtWidgets import QMessageBox
        import sys
        command='bash Setup_AI_macOS.command' if sys.platform=='darwin' else 'python app/ai_setup.py (Python 3.10–3.12)'
        self.notice('AI needs its separate environment and SAM 2.1 Tiny checkpoint.')
        QMessageBox.information(self.w,'AI setup',f'Run once in the project folder:\n{command}\n\nDownloads PyTorch and SAM 2.1 Tiny. Requires internet and several GB of disk space. Videos stay local. Restart the app afterwards. Auto selects Apple MPS when available; choose CPU if MPS fails.')
    def ai_click(self,point,t,label):
        index=self.list.currentRow();mask=self.current()
        if self.ai_time is None or abs(t-self.ai_time)>1e-5 or index!=self.ai_index:
            self.ai_points=[];self.ai_time=t;self.ai_index=index if mask and mask.get('shape')=='raster' else -1
        if not self.ai_points and not label:self.notice('First click inside the object; then Shift-click to exclude background.');return
        self.ai_points.append([*point,label]);self.start_ai(t,t,self.ai_points,'',True)
    def ai_track(self,direction):
        if not self.ready():return
        from ai_raster import raster_path
        mask=self.current();t=self.time()
        if not active(mask,t):self.notice('Seek to a frame with this AI mask, or click the object again there.');return
        seed=str(raster_path(mask,t))
        if not Path(seed).is_file():self.notice('AI mask cache is missing. Select the object again.');return
        plan=self.samples(t,self.duration() if direction>0 else 0.)
        if not plan:return
        if len(plan)<2:self.notice('No more frames in this direction.');return
        end=plan[-1][1]
        self.ai_index=self.list.currentRow();self.start_ai(t,end,[],seed,False)
    def start_ai(self,start,end,points,seed,preview):
        from ai_mask_worker import AIMaskWorker,ai_ready
        if not ai_ready():self.show_ai_setup();return
        plan=[(0,start)] if preview else self.samples(start,end)
        if not plan:return
        if not preview:start,end=plan[0][1],plan[-1][1]
        self.w.pause();self.drawing=False;self.drag=None;self.arm_timer.stop();self.ai_preview=preview
        image=self.w.video_widget.pixmap().toImage()
        self.worker=AIMaskWorker(self.w.video.text(),self.w.sequence.data if self.w.sequence.active else None,start,end,0,points,image,seed,['auto','cpu','mps'][self.ai_device.currentIndex()],samples=plan)
        self.worker.result.connect(self.ai_result);self.worker.progress.connect(self.notice);self.worker.progress.connect(self.ai_live.stage);self.worker.preview_ready.connect(self.ai_live.present);self.worker.finished.connect(self.finished)
        self.ai_live.begin();QTimer.singleShot(0,lambda:self.scroll.ensureWidgetVisible(self.cancel))
        self.lock_controls(True);self.w.set_busy(True);self.notice('Loading SAM 2.1 Tiny…');self.worker.start()
    def ai_result(self,result,message):
        if result is None:
            self.add.setChecked(False)
            if 'cancel' in message.lower():
                self.ai_live.finish(False,'Cancelled - provisional preview discarded.');self.notice('AI cancelled. Previous masks kept.');return
            self.status.setToolTip(message)
            detail=message.strip().splitlines()[-1][-300:] if message.strip() else 'Unknown error'
            self.ai_live.finish(False,'AI failed: '+detail)
            self.notice('AI failed: '+detail+' Try AI device: CPU if MPS failed.');return
        import shutil,uuid
        # Merge into a new immutable cache; undo keeps referencing the previous cache.
        if 0<=self.ai_index<len(self.masks) and self.masks[self.ai_index].get('shape')=='raster':
            previous=self.masks[self.ai_index];lo,hi=result['start'],result['end']
            for t,name in previous['keys']:
                if lo-1e-5<=t<=hi+1e-5:continue
                target='old_'+uuid.uuid4().hex+'.png'
                try:shutil.copyfile(Path(previous['cache'])/name,Path(result['cache'])/target)
                except OSError as exc:self.ai_live.finish(False,'Could not save result');self.add.setChecked(False);self.notice('AI merge failed: '+str(exc));return
                result['keys'].append([t,target])
            spans=sorted(previous.get('coverage',[[previous['start'],previous['end']]])+result['coverage']);merged=[]
            for a,b in spans:
                if merged and a<=merged[-1][1]+1e-6:merged[-1][1]=max(b,merged[-1][1])
                else:merged.append([a,b])
            result['coverage']=merged
            result['keys'].sort(key=lambda k:k[0]);result['start']=min(previous['start'],lo);result['end']=max(previous['end'],hi);result['name']=previous['name']
            self.masks[self.ai_index]=result
        else:
            result['name']=f'AI object {len(self.masks)+1}';self.masks.append(result);self.ai_index=len(self.masks)-1
        self.ai_live.finish(True,'Complete')
        self.raster_images={};self.refresh();self.list.setCurrentRow(self.ai_index);self.changed()
        self.add.setChecked(False)
        if self.ai_preview:
            self.add.blockSignals(True);self.add.setChecked(True);self.add.blockSignals(False);self.drawing=True;self.add.setText('Finish AI selection (Esc)')
        self.notice(f'{message} ({result.get("device","CPU")}). Shift-click to exclude background; Track forward/backward to propagate.')
    def track(self,direction):
        if self.current() is not None and self.current().get('shape')=='raster':self.ai_track(direction);return
        if not self.ready() or self.current() is None:return
        self.abort_drag();self.w.pause();mask=self.current();t=self.time()
        if not active(mask,t):self.status.setText('Current time is outside the enabled mask range.');return
        boundary=min(self.duration(),mask['end']) if direction>0 else mask['start']
        end=boundary
        # Preserve existing corrections: stop before the next key in this direction.
        ahead=[k[0] for k in mask['keys'] if (k[0]-t)*direction>1e-5]
        if ahead:end=min(end,min(ahead)) if direction>0 else max(end,max(ahead))
        plan=self.samples(t,end)
        if not plan:return
        if len(plan)<2:self.status.setText('No room before the next key or range boundary.');return
        end=plan[-1][1]
        self.tracking_index=self.list.currentRow();self.track_start=t;self.track_end=end
        self.track_geometry=geometry(mask,t);self.track_rect=rectangle(mask,t)
        self.worker=MaskWorker(self.w.video.text(),self.w.sequence.data if self.w.sequence.active else None,t,end,0,rectangle(mask,t),samples=plan)
        self.worker.result.connect(self.tracked);self.worker.progress.connect(lambda n:self.status.setText(f'Tracking mask: {n} frames'))
        self.worker.finished.connect(self.finished);self.lock_controls(True);self.w.set_busy(True);self.worker.start()
    def tracked(self,keys,message):
        mask=self.masks[self.tracking_index]
        for key in keys:
            if any(abs(old[0]-key[0])<1e-5 for old in mask['keys']):continue
            if mask.get('shape')=='polygon':
                delta=[key[1]-self.track_rect[0],key[2]-self.track_rect[1]]
                put_key(mask,key[0],[v+delta[i%2] for i,v in enumerate(self.track_geometry)])
            else:put_key(mask,key[0],key[1:])
        self.changed();self.status.setText(message+f' · {len(keys)} new keys. Check the preview before solving.')
    def finished(self):
        self.worker.deleteLater();self.worker=None;self.lock_controls(False);self.w.set_busy(False);self.selected()
    def lock_controls(self,busy):
        for widget in self.panel.findChildren(QWidget):
            if isinstance(widget,(QPushButton,QSpinBox,QDoubleSpinBox,QCheckBox,QListWidget,QComboBox)):widget.setEnabled(not busy)
        self.cancel.setEnabled(busy)
    def stop(self):
        if self.worker:self.worker.requestInterruption()
