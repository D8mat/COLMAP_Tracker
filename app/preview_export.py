"""Offline capture of the actual preview canvas, with cancellable MP4 encoding."""
import math
import os
import tempfile
from pathlib import Path
from PySide6.QtCore import QObject,QTimer,QProcess,Qt,QSize
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFileDialog,QProgressDialog
from PySide6.QtMultimedia import QMediaMetaData
from pipeline import CONFIG
from preview_cache import FrameCache


class PreviewExport(QObject):
    def __init__(self,w):
        super().__init__(w);self.w=w;self.running=False;self.process=None;self.timer=QTimer(self)
        self.timer.setSingleShot(True);self.timer.timeout.connect(self.render_next)

    def choose(self):
        w=self.w
        if self.running:return
        if not w.project.available() or w.mask_panel.add.isChecked():
            w.status.setText('Finish the current operation or mask drawing before exporting.');return
        canvas=w.active_image();pix=canvas.pixmap()
        if pix is None or pix.isNull():w.status.setText('Open a source or solved preview before exporting.');return
        path,_=QFileDialog.getSaveFileName(w,'Export preview video (current view, In/Out, no audio)','preview.mp4','MP4 video (*.mp4)')
        if path:self.start(path)

    def start(self,path):
        w=self.w
        path=Path(path).with_suffix('.mp4').resolve()
        if path==Path(w.video.text()).resolve():
            w.status.setText('Choose an output different from the source video.');return
        self.canvas=w.active_image();self.source=w.source_mode;self.sequence=w.sequence.active
        self.lo,self.hi=w.transport.bounds();self.index=0;self.files=[];self.log=''
        self.target=path;self.temp=None;self.staged=None;self.saved=None
        w.pause()
        self.saved=dict(frame=w.frame,sequence_frame=w.sequence.frame,source_frame=w.transport.source_frame,
            timestamp=w._source_timestamp,image=w._source_image,pix=QPixmap(self.canvas.pixmap()),
            camera=self.canvas.camera,pose=w.viewport.pose,editor_frame=w.camera_editor.frame,
            native=QSize(self.canvas.native_size),title=w.image_title.text(),label=w.time_label.text(),
            slider=w.slider.value(),reprojection=self.canvas.reprojection.frame)
        self.running=True
        self.dialog=QProgressDialog('Preparing preview export…','Cancel',0,100,w)
        self.dialog.setWindowTitle('Export preview video');self.dialog.setWindowModality(Qt.ApplicationModal)
        self.dialog.setAutoClose(False);self.dialog.setAutoReset(False);self.dialog.canceled.connect(self.cancel)
        self.dialog.show();w.set_busy(True)
        try:
            self.temp=tempfile.TemporaryDirectory(prefix='alien-preview-');self.folder=Path(self.temp.name)
            fd,name=tempfile.mkstemp(prefix='.alien-preview-',suffix='.mp4',dir=path.parent)
            os.close(fd);self.staged=Path(name)
            if not self.source:
                self.fps=w.model_fps;self.frames=list(range(self.lo,self.hi+1));self.timer.start(0)
            elif self.sequence:
                self.fps=w.sequence.data['fps'];self.frames=list(range(self.lo,self.hi+1));self.timer.start(0)
            else:
                self.fps=w.player.metaData().value(QMediaMetaData.VideoFrameRate) or 30.
                self.fps=float(self.fps)
                if not math.isfinite(self.fps) or self.fps<=0:self.fps=30.
                stamps=w.transport.stamps
                self.start_time=stamps[self.lo-1] if stamps else 0.
                end=stamps[self.hi] if stamps and self.hi<len(stamps) else w.player.duration()/1000.
                if end<=self.start_time:raise ValueError('Video duration is not available yet.')
                size=self.canvas.decode_size();limit=max(2,size.width(),size.height())
                args=['-ss',str(self.start_time),'-i',w.video.text(),'-t',str(end-self.start_time),'-an',
                      '-vf',f'fps={self.fps:.10g},scale={limit}:{limit}:force_original_aspect_ratio=decrease',
                      '-q:v','2',str(self.folder/'source_%08d.jpg')]
                self.run_process(args,self.prepared)
        except Exception as exc:self.finish(False,str(exc))

    def run_process(self,args,callback):
        self.log='';p=QProcess(self);self.process=p
        p.setProgram(CONFIG['ffmpeg']);p.setArguments(['-hide_banner','-nostdin','-y',*args])
        p.readyReadStandardError.connect(lambda:self.read_log(p))
        p.finished.connect(lambda code,status:self.process_done(p,code,callback))
        p.errorOccurred.connect(lambda error:self.process_error(p,error));p.start()

    def read_log(self,p):self.log=(self.log+bytes(p.readAllStandardError()).decode('utf-8',errors='replace'))[-5000:]
    def process_error(self,p,error):
        if p is self.process and error==QProcess.FailedToStart:self.finish(False,p.errorString())
    def process_done(self,p,code,callback):
        if p is not self.process:return
        self.read_log(p);self.process=None;p.deleteLater()
        if code:self.finish(False,self.log[-1500:]);return
        if self.running:callback()
    def prepared(self):
        self.files=sorted(self.folder.glob('source_*.jpg'));self.frames=list(range(len(self.files)))
        if not self.files:self.finish(False,'No video frames decoded.');return
        self.timer.start(0)

    def render_next(self):
        if not self.running:return
        try:
            if self.index==len(self.frames):self.encode();return
            w=self.w;frame=self.frames[self.index];size=self.canvas.decode_size()
            if not self.source:
                path=w.frame_cache.paths.get(frame)
                image=FrameCache.decode(path,(size.width(),size.height())) if path else None
                if path and image.isNull():raise ValueError('Cannot decode '+path)
                w.present_solved(frame,image)
            elif self.sequence:
                path=str(Path(w.sequence.folder)/w.sequence.data['files'][frame-1])
                image=FrameCache.decode(path,(size.width(),size.height()))
                if image.isNull():raise ValueError('Cannot decode '+path)
                w.sequence.present(frame,image)
            else:
                image=FrameCache.decode(str(self.files[frame]),(size.width(),size.height()))
                if image.isNull():raise ValueError('Cannot decode source frame.')
                timestamp=self.start_time+frame/self.fps;w._source_timestamp=timestamp;w._source_image=image
                w.transport.source_frame=w.transport.frame_at(timestamp) if w.transport.stamps else frame+1
                self.canvas.setPixmap(QPixmap.fromImage(image))
                solved=1+round(timestamp*w.model_fps)
                pose=w.pose_by_frame.get(solved) if w.video.text()==getattr(w,'model_video',None) else None
                w.viewport.set_pose(pose);self.canvas.camera=w.source_cameras.get(pose['camera']) if pose else None
            capture=self.canvas.grab().toImage()
            if not self.canvas.hide_overlays and self.canvas.overlay_error:raise ValueError(self.canvas.overlay_error)
            if not capture.save(str(self.folder/f'preview_{self.index:08d}.png')):raise ValueError('Cannot write preview frame.')
            self.index+=1;self.dialog.setValue(round(self.index/len(self.frames)*90))
            self.dialog.setLabelText(f'Rendering overlays: {self.index} / {len(self.frames)}')
            self.timer.start(0)
        except Exception as exc:self.finish(False,str(exc))

    def encode(self):
        self.dialog.setLabelText('Encoding MP4…');self.dialog.setValue(92)
        self.run_process(['-framerate',f'{self.fps:.10g}','-start_number','0','-i',str(self.folder/'preview_%08d.png'),
                          '-an','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2','-c:v','libx264','-preset','veryfast',
                          '-crf','18','-pix_fmt','yuv420p','-movflags','+faststart',str(self.staged)],self.complete)
    def complete(self):
        try:os.replace(self.staged,self.target)
        except OSError as exc:self.finish(False,str(exc));return
        self.finish(True)
    def cancel(self):self.finish(False,'Cancelled; existing output was preserved.')
    def finish(self,success,message=''):
        if not self.running:return
        self.running=False;self.timer.stop()
        if self.process is not None:
            p=self.process;self.process=None;p.kill();p.waitForFinished(3000);p.deleteLater()
        w=self.w;s=self.saved
        if s:
            w.frame=s['frame'];w.sequence.frame=s['sequence_frame'];w.transport.source_frame=s['source_frame']
            w._source_timestamp=s['timestamp'];w._source_image=s['image'];w.viewport.pose=s['pose'];w.viewport.update()
            self.canvas.set_native_size(s['native']);self.canvas.setPixmap(s['pix']);self.canvas.camera=s['camera']
            self.canvas.reprojection.frame=s['reprojection'];w.camera_editor.set_frame(s['editor_frame'])
            w.image_title.setText(s['title']);w.time_label.setText(s['label'])
            w.slider.blockSignals(True);w.slider.setValue(s['slider']);w.slider.blockSignals(False);w.transport.refresh()
        if self.staged and self.staged.exists():self.staged.unlink()
        if self.temp:self.temp.cleanup()
        self.dialog.close();self.dialog.deleteLater();w.set_busy(False)
        w.status.setText(f'Preview exported: {self.target}' if success else 'Preview export: '+message)
