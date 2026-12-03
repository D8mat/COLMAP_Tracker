"""Polygon pen, outside-image handles, animated tracking and rasterization."""
import os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import desktop
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QPoint,QTimer
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from pipeline import ROOT,CONFIG
from image_sequence import scan_sequence
from motion_masks import geometry,rectangle,validate_masks
from project_io import write_project,read_project
from mask_export import export_masks
folder=ROOT/'validation/polygon-masks';folder.mkdir(parents=True,exist_ok=True)
os.environ['ALIEN_TRACKER_STATE_DIR']=str(folder/'recovery')
app=QApplication([]);w=desktop.Window();w.show()
def until(fn):
    deadline=time.perf_counter()+15
    while not fn():
        app.processEvents();time.sleep(.01)
        assert time.perf_counter()<deadline,'timeout'
    app.processEvents()
def run():
    try:
        source=folder/'images';source.mkdir(exist_ok=True)
        patch=np.random.default_rng(42).integers(0,255,(64,64),dtype=np.uint8)
        for i in range(2):
            pixels=np.zeros((480,640),np.uint8);pixels[150:214,100+i*4:164+i*4]=patch
            QImage(pixels.data,640,480,640,QImage.Format_Grayscale8).copy().save(str(source/f'frame_{i+1:06}.png'))
        seq=scan_sequence(source,10.);seq['size']=[640,480];w.sequence.configure(source,seq)
        p=w.mask_panel;p.dock.show();p.tool.setCurrentIndex(1);p.add.click();until(lambda:p.drawing)
        w.video_widget.zoom=.35;w.video_widget.update();app.processEvents()
        def at(x,y):
            r=w.video_widget.image_rect();return QPoint(round(r.x()+x*r.width()),round(r.y()+y*r.height()))
        # A concave polygon starts beyond the left edge, closes on its first point.
        points=[(-.1,.2),(.6,.2),(.3,.5),(.6,.8),(-.1,.8)]
        for x,y in points:QTest.mouseClick(w.video_widget,Qt.LeftButton,pos=at(x,y))
        QTest.mouseClick(w.video_widget,Qt.LeftButton,pos=at(*points[0]))
        assert len(p.masks)==1 and p.masks[0]['shape']=='polygon' and not p.drawing
        assert len(p.masks[0]['keys'][0])==11;validate_masks(p.document())
        before=p.document()
        QTest.mousePress(w.video_widget,Qt.LeftButton,pos=at(*points[0]))
        QTest.mouseRelease(w.video_widget,Qt.LeftButton,pos=at(-.25,.1))
        assert geometry(p.masks[0],0)[0]<-.2
        w.history.undo();assert p.document()==before
        # All geometry can move beyond the right edge, while the seed stays intact.
        w.transport.go(2);until(lambda:w.sequence.frame==2)
        w.video_widget.zoom=.15;app.processEvents()
        QTest.mousePress(w.video_widget,Qt.LeftButton,pos=at(.1,.45))
        QTest.mouseRelease(w.video_widget,Qt.LeftButton,pos=at(1.5,.45))
        assert rectangle(p.masks[0],.1)[0]>1 and p.masks[0]['keys'][0]==before[0]['keys'][0]
        export_masks(dict(CONFIG,motion_masks=p.document(),fps=10.,duration=0),source)
        first=QImage(str(folder/'masks/frame_000001.png.png'));last=QImage(str(folder/'masks/frame_000002.png.png'))
        assert first.pixelColor(0,240).red()==0 and first.pixelColor(320,240).red()==255
        assert last.pixelColor(320,240).red()==255 and last.pixelColor(639,240).red()==255
        target=folder/'polygon.tracker.json';write_project(target,w.project.snapshot());assert read_project(target)[0]['motion_masks']==p.document()
        # Pen supports Backspace, Enter and Esc without committing an unfinished draft.
        p.add.click();QTest.mouseClick(w.video_widget,Qt.LeftButton,pos=at(.1,.1));QTest.mouseClick(w.video_widget,Qt.LeftButton,pos=at(.2,.1))
        QTest.keyClick(w.video_widget,Qt.Key_Backspace);assert len(p.pen_points)==1
        QTest.keyClick(w.video_widget,Qt.Key_Escape);assert not p.pen_points and len(p.masks)==1
        # Track polygon vertices using the actual sequence worker.
        w.transport.go(1);until(lambda:w.sequence.frame==1)
        p.restore([dict(name='Tracked polygon',shape='polygon',enabled=True,start=0,end=.1,keys=[[0,100/640,150/480,164/640,150/480,164/640,214/480,100/640,214/480]])])
        p.rate.setValue(10);p.steps.setValue(1);p.track(1);until(lambda:p.worker is None)
        assert len(p.masks[0]['keys'])==2,p.status.text()
        np.testing.assert_allclose(np.array(geometry(p.masks[0],.1))-geometry(p.masks[0],0),[4/640,0]*4,atol=.002)
        # Timeline shows ranges/keys and clicks seek to the selected source frame.
        timeline=w.mask_timeline;app.processEvents();entries=timeline.entries()
        assert len(entries)==1 and len(entries[0][4])==2
        QTest.mouseClick(timeline,Qt.LeftButton,pos=QPoint(round(timeline.x_at(.1)),19))
        until(lambda:w.sequence.frame==2)
        assert p.list.currentRow()==0
        p.masks[0]['enabled']=False;p.changed();assert timeline.entries()[0][1]['enabled'] is False
        w.history.undo();assert timeline.entries()[0][1]['enabled'] is True
        # Solved FPS and variable-rate video use their own frame mappings.
        from types import SimpleNamespace
        from mask_timeline import MaskTimeline
        fake=SimpleNamespace(w=SimpleNamespace(sequence=SimpleNamespace(active=False),source_mode=True,transport=SimpleNamespace(stamps=[0.,.04,.11,.15])))
        assert MaskTimeline.frame_at(fake,.1)==3
        assert MaskTimeline.frame_at(fake,.049)==2
        w.transport.go(1);until(lambda:w.sequence.frame==1)
        # Restore the concave shape for the visual check.
        p.restore(before);p.tool.setCurrentIndex(1);p.add.click()
        for x,y in [(.1,.1),(.2,.1),(.2,.2)]:QTest.mouseClick(w.video_widget,Qt.LeftButton,pos=at(x,y))
        QTest.keyClick(w.video_widget,Qt.Key_Return);assert len(p.masks)==2 and not p.drawing
        w.grab().save(str(folder/'pen.png'));w.project.mark_saved();w.close()
        print('PASS pen close/Enter/Backspace/Esc, concave masks, outside vertices and whole shapes, undo, persistence, clipped export, polygon tracking');app.exit(0)
    except Exception:
        import traceback;traceback.print_exc();app.exit(1)
QTimer.singleShot(300,run);sys.exit(app.exec())
