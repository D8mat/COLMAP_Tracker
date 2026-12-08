"""Optional integration: real SAM 2 weights, UI clicks and video propagation."""
import os,sys,time,json,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import desktop
from pipeline import ROOT,CONFIG
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QPoint,QTimer
from PySide6.QtGui import QImage,QPainter,QColor
from PySide6.QtTest import QTest
from image_sequence import scan_sequence
from ai_mask_worker import ai_ready,AIMaskWorker
from ai_raster import raster_path
from project_io import write_project,read_project
from mask_export import export_masks
assert ai_ready(),'Run app/ai_setup.py first'
folder=ROOT/'validation/ai-masks';folder.mkdir(parents=True,exist_ok=True)
os.environ['ALIEN_TRACKER_STATE_DIR']=str(folder/'recovery')
app=QApplication([]);w=desktop.Window();w.show()
def until(fn,seconds=180):
    deadline=time.perf_counter()+seconds
    while not fn():
        app.processEvents();time.sleep(.02)
        assert time.perf_counter()<deadline,'AI timeout: '+w.mask_panel.status.text()
    app.processEvents()
def run():
    try:
        source=folder/'images';source.mkdir(exist_ok=True)
        for i in range(17):
            image=QImage(320,240,QImage.Format_RGB32);image.fill(QColor('#bbbbbb'))
            painter=QPainter(image);painter.setBrush(QColor('#e83232'));painter.setPen(Qt.NoPen);painter.drawEllipse(75+i*3,80,70,80)
            painter.setBrush(QColor('#4060ad'));painter.drawRect(225,50,45,120);painter.end();image.save(str(source/f'frame_{i+1:06}.png'))
        seq=scan_sequence(source,10.);seq['size']=[320,240];w.sequence.configure(source,seq)
        p=w.mask_panel;p.dock.show();p.ai_device.setCurrentIndex(1);p.ai_new.click();until(lambda:p.drawing)
        r=w.video_widget.image_rect();at=lambda x,y:QPoint(round(r.x()+x*r.width()),round(r.y()+y*r.height()))
        QTest.mouseClick(w.video_widget,Qt.LeftButton,pos=at(110/320,.5));until(lambda:p.worker is None)
        assert len(p.masks)==1,p.status.text()
        first=p.document();image=QImage(str(raster_path(p.masks[0],0)))
        assert image.pixelColor(round(image.width()*110/320),image.height()//2).red()==255
        assert image.pixelColor(5,5).red()==0
        print('PASS real SAM point segmentation',flush=True)
        QTest.mouseClick(w.video_widget,Qt.LeftButton,Qt.ShiftModifier,pos=at(.78,.5));until(lambda:p.worker is None)
        assert len(p.ai_points)==2 and p.ai_points[-1][2]==0 and len(p.masks)==1,p.status.text()
        assert p.steps.value()==0
        p.rate.setValue(10);p.track(1)
        assert p.ai_live.running and p.ai_live.last is None
        live=[];p.worker.preview_ready.connect(lambda snapshot:live.append(snapshot))
        until(lambda:p.ai_live.last is not None and p.ai_live.last['completed']>=3)
        assert p.worker is not None and 0<p.ai_live.bar.value()<1000
        assert not p.ai_live.canvas.image.isNull() and p.ai_live.last['eta'] is not None
        assert w.sequence.frame==1 and len(p.masks[0]['keys'])==1,'Preview changed the timeline or committed partial masks'
        p.ai_live.grab().save(str(folder/'live-progress.png'))
        until(lambda:p.worker is None)
        assert live and live[-1]['completed']==17 and live[-1]['total']==17
        assert all(a['completed']<b['completed'] for a,b in zip(live,live[1:]))
        assert p.ai_live.bar.value()==1000 and not p.ai_live.running
        assert len(p.masks[0]['keys'])==17,p.status.text()
        image=QImage(str(raster_path(p.masks[0],1.6)))
        assert image.pixelColor(round(image.width()*158/320),image.height()//2).red()==255
        print('PASS 17-frame propagation across memory batch boundary',flush=True)
        tracked=p.document();w.history.undo();assert len(p.masks[0]['keys'])==1;w.history.redo();assert p.document()==tracked
        target=folder/'ai.tracker.json';write_project(target,w.project.snapshot());assert read_project(target)[0]['motion_masks']==tracked
        w.project.mark_saved();w.project.open_path(target);until(lambda:w.loader is None and w.sequence.active)
        assert p.document()==tracked
        export_masks(dict(CONFIG,motion_masks=p.document(),fps=10.,duration=0),source)
        exported=QImage(str(folder/'masks/frame_000017.png.png'))
        assert exported.pixelColor(158,120).red()==0 and exported.pixelColor(5,5).red()==255
        # A real video input takes the ffmpeg preparation path; track backwards.
        video=folder/'object.mp4';subprocess.run([CONFIG['ffmpeg'],'-v','error','-y','-framerate','10','-i',str(source/'frame_%06d.png'),'-c:v','libx264','-pix_fmt','yuv420p',str(video)],check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        seed=QImage(str(source/'frame_000017.png'));worker=AIMaskWorker(str(video),None,1.6,1.4,10,[],seed,str(raster_path(tracked[0],1.6)),'cpu');results=[]
        backward=[];worker.preview_ready.connect(lambda snapshot:backward.append(snapshot))
        worker.result.connect(lambda result,message:results.append((result,message)));worker.start();until(lambda:not worker.isRunning());until(lambda:bool(results))
        assert results[0][0] is not None,results
        assert len(results[0][0]['keys'])==3
        assert backward[-1]['completed']==3 and backward[-1]['eta']==0
        assert all(a['source_time']>b['source_time'] for a,b in zip(backward,backward[1:]))
        # Cancellation must not replace the completed masks.
        p.steps.setValue(16);p.track(1);assert p.worker is not None
        until(lambda:p.ai_live.last is not None and p.ai_live.last['completed']>=2)
        p.stop();until(lambda:p.worker is None);assert p.document()==tracked
        assert p.ai_live.canvas.image.isNull() and not p.ai_live.running
        p.ai_new.click();until(lambda:p.drawing)
        r=w.video_widget.image_rect();QTest.mouseClick(w.video_widget,Qt.LeftButton,pos=at(.78,.5));until(lambda:p.worker is None)
        assert len(p.masks)==2 and p.masks[0]==tracked[0],p.status.text()
        p.abort_drag();w.history.undo();assert p.document()==tracked
        w.grab().save(str(folder/'ai.png'));w.project.mark_saved();w.close()
        print('PASS real AI selection/refinement, cached tracking, batch boundary, project reload, undo/redo, export, reverse video and cancellation',flush=True);app.exit(0)
    except Exception:
        import traceback;traceback.print_exc();app.exit(1)
QTimer.singleShot(300,run);sys.exit(app.exec())
