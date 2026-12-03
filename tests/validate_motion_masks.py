"""Actual Qt drawing, worker tracking, persistence and COLMAP mask consumption."""
import sys,os,time,subprocess,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import desktop
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QPoint,QTimer
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from image_sequence import scan_sequence
from motion_masks import rectangle
from pipeline import CONFIG,ROOT,Job
from project_io import write_project,read_project
from mask_panel import MaskWorker

folder=ROOT/'validation/motion-masks';folder.mkdir(parents=True,exist_ok=True)
os.environ['ALIEN_TRACKER_STATE_DIR']=str(folder/'recovery')
app=QApplication([]);w=desktop.Window();w.show()
def until(condition,seconds=25):
    deadline=time.perf_counter()+seconds
    while not condition():
        app.processEvents();time.sleep(.01)
        assert time.perf_counter()<deadline,'Timed out'
    app.processEvents()
def run():
    job=None
    try:
        source=folder/'source';source.mkdir(exist_ok=True)
        rng=np.random.default_rng(42)
        small=rng.integers(30,200,(120,160),dtype=np.uint8)
        background=np.repeat(np.repeat(small,4,0),4,1)
        patch=rng.integers(0,255,(64,64),dtype=np.uint8)
        for i in range(12):
            data=background.copy();data[150+i*2:214+i*2,100+i*4:164+i*4]=patch
            QImage(data.data,640,480,640,QImage.Format_Grayscale8).copy().save(str(source/f'{i:03}.png'))
        seq=scan_sequence(source,10.);seq['size']=[640,480]
        p=w.mask_panel;p.dock.show();app.processEvents()
        p.add.click();assert not p.add.isChecked() and 'No source loaded' in p.status.text()
        w.sequence.configure(source,seq)
        w.source_mode=False;w.image_stack.setCurrentWidget(w.image);w.hide_overlay_toggle.setChecked(True)
        p.add.click();until(lambda:p.drawing)
        assert w.source_mode and not w.hide_overlay_toggle.isChecked()
        assert w.video_widget.cursor().shape()==Qt.CrossCursor
        assert 'LEFT mouse' in p.status.text()
        r=w.video_widget.image_rect()
        def at(x,y):return QPoint(round(r.left()+x/640*r.width()),round(r.top()+y/480*r.height()))
        QTest.mousePress(w.video_widget,Qt.LeftButton,pos=at(100,150));QTest.mouseMove(w.video_widget,at(164,214));QTest.mouseRelease(w.video_widget,Qt.LeftButton,pos=at(164,214));app.processEvents()
        assert len(p.masks)==1,p.status.text()
        np.testing.assert_allclose(p.masks[0]['keys'][0][1:],[100/640,150/480,.1,64/480],atol=.005)
        w.history.undo();assert not p.masks;w.history.redo();assert len(p.masks)==1
        # Use exact seed pixels to measure tracking independently of mouse rounding.
        p.masks[0]['keys']=[[0.,100/640,150/480,.1,64/480]];p.changed()
        p.steps.setValue(10);p.rate.setValue(10);p.track(1);until(lambda:p.worker is None)
        assert len(p.masks[0]['keys'])==11,p.status.text()
        np.testing.assert_allclose(rectangle(p.masks[0],1),[140/640,170/480,.1,64/480],atol=.004)
        tracked=p.document();w.history.undo();assert len(p.masks[0]['keys'])==1;w.history.redo();assert p.document()==tracked
        # A manual corner drag adds a time-local correction; Esc leaves data unchanged.
        w.transport.go(12);until(lambda:w.sequence.frame==12)
        r=w.video_widget.image_rect();rect=rectangle(p.masks[0],1.1)
        x,y,mw,mh=rect
        QTest.mousePress(w.video_widget,Qt.LeftButton,pos=at((x+mw)*640,(y+mh)*480))
        QTest.mouseMove(w.video_widget,at((x+mw)*640+12,(y+mh)*480+10))
        QTest.mouseRelease(w.video_widget,Qt.LeftButton,pos=at((x+mw)*640+12,(y+mh)*480+10));app.processEvents()
        assert len(p.masks[0]['keys'])==12
        assert rectangle(p.masks[0],1.1)[2]>mw
        assert p.masks[0]['keys'][0]==tracked[0]['keys'][0]
        w.history.undo();assert p.document()==tracked
        p.add.click();QTest.mousePress(w.video_widget,Qt.LeftButton,pos=at(10,10));QTest.mouseMove(w.video_widget,at(50,50))
        QTest.keyClick(w.video_widget,Qt.Key_Escape);assert p.drag is None and p.document()==tracked
        QTest.mouseRelease(w.video_widget,Qt.LeftButton,pos=at(50,50))
        w.transport.go(1);until(lambda:w.sequence.frame==1)
        # Save/reopen includes keys, range and enabled state.
        target=folder/'masks.tracker.json';write_project(target,w.project.snapshot());assert read_project(target)[0]['motion_masks']==tracked
        w.project.mark_saved();w.project.open_path(target);until(lambda:w.loader is None and w.sequence.active)
        assert p.document()==tracked
        # Backwards video tracking uses real ffmpeg decoding on the same timeline.
        video=folder/'motion.mp4'
        subprocess.run([CONFIG['ffmpeg'],'-v','error','-y','-framerate','10','-i',str(source/'%03d.png'),'-c:v','libx264','-pix_fmt','yuv420p',str(video)],check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        # Draw from the solved pane must also prepare a real video and wait for indexing.
        w.sequence.clear();w.video.setText(str(video));w.source_mode=False;w.image_stack.setCurrentWidget(w.image)
        w.hide_overlay_toggle.setChecked(True);p.add.click();until(lambda:p.drawing)
        assert w.source_mode and w.transport.stamps and not w.hide_overlay_toggle.isChecked()
        r=w.video_widget.image_rect()
        # Fast drags may only deliver press/release, without a move event.
        QTest.mousePress(w.video_widget,Qt.LeftButton,pos=at(100,150))
        QTest.mouseRelease(w.video_widget,Qt.LeftButton,pos=at(164,214));app.processEvents()
        assert len(p.masks)==1 and not p.drawing
        assert w.video_widget.cursor().shape()!=Qt.CrossCursor
        p.restore(tracked)
        worker=MaskWorker(str(video),None,1.,0.,10,rectangle(tracked[0],1.));results=[]
        worker.result.connect(lambda keys,message:results.append((keys,message)));worker.start();until(lambda:not worker.isRunning());until(lambda:bool(results))
        assert len(results[0][0])==10,results
        np.testing.assert_allclose(results[0][0][-1][1:],[100/640,150/480,.1,64/480],atol=.005)
        cancelled=MaskWorker(str(video),None,0.,1.,10,tracked[0]['keys'][0][1:]);cancel_results=[]
        cancelled.result.connect(lambda keys,message:cancel_results.append((keys,message)))
        cancelled.start();cancelled.requestInterruption();until(lambda:not cancelled.isRunning());until(lambda:bool(cancel_results))
        assert cancel_results[0][0]==[] and 'cancel' in cancel_results[0][1].lower()
        # Real pipeline stage prepares images and matching PNG masks, including downsampling.
        settings=dict(CONFIG,video=str(source),sequence=seq,output=str(folder/'jobs'),fps=5.,duration=0,size=640,overlap=3,gpu=False,solver='COLMAP',mask='',motion_masks=tracked)
        job=Job(settings);assert '--ImageReader.mask_path' in job.steps[1][1]
        job.tick();until(lambda:job.process.poll() is not None);assert job.process.returncode==0,(job.folder/'tracking.log').read_text()
        masks=sorted((job.folder/'masks').glob('*.png'));assert len(masks)==6
        for i,path in enumerate(masks):
            image=QImage(str(path));assert image.pixelColor(110+i*8,160+i*4).red()==0
            assert image.pixelColor(10,10).red()==255
        job.tick();until(lambda:job.process.poll() is not None,60);assert job.process.returncode==0,(job.folder/'tracking.log').read_text()
        connection=sqlite3.connect(job.folder/'database.db');count=0
        for name,rows,cols,data in connection.execute('SELECT images.name,keypoints.rows,keypoints.cols,keypoints.data FROM images JOIN keypoints USING(image_id)'):
            mask=QImage(str(job.folder/'masks'/(name+'.png')))
            for x,y in np.frombuffer(data,np.float32).reshape(rows,cols)[:,:2]:
                assert mask.pixelColor(int(x),int(y)).red()!=0,(name,x,y)
            count+=rows
        connection.close();assert count>0;job.cancel();job=None
        video_settings=dict(settings,video=str(video));video_settings.pop('sequence')
        job=Job(video_settings);job.tick();until(lambda:job.process.poll() is not None)
        assert job.process.returncode==0,(job.folder/'tracking.log').read_text()
        assert len(list((job.folder/'masks').glob('*.jpg.png')))==6
        job.cancel();job=None
        w.grab().save(str(folder/'masks.png'));w.project.mark_saved();w.close()
        print('PASS mask drawing, undo/redo, forward sequence/backward video tracking, project reopen, sampled per-image masks and actual COLMAP feature exclusion',flush=True);app.exit(0)
    except Exception:
        import traceback;traceback.print_exc()
        if job:job.cancel()
        app.exit(1)
QTimer.singleShot(300,run);sys.exit(app.exec())
