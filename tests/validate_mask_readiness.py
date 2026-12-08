"""Mask drawing must work before ffprobe indexing completes."""
import os,sys,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
os.environ['ALIEN_TRACKER_STATE_DIR']=str(ROOT/'validation/mask-readiness-state')
import desktop
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
app=QApplication([]);w=desktop.Window();w.project.confirm_discard=lambda:True;w.show()
def until(condition):
    deadline=time.monotonic()+15
    while not condition():
        app.processEvents();time.sleep(.01)
        assert time.monotonic()<deadline,'Timed out: '+w.mask_panel.status.text()
try:
    source=ROOT/'validation/p0/transport.mp4'
    assert source.is_file()
    w.video.setText(str(source))
    with patch.object(w.transport,'index_source'):
        w.preview_source()
        p=w.mask_panel;p.dock.show();p.add.setChecked(True)
        until(lambda:p.drawing)
        assert not w.transport.stamps
        assert p.time()==w._source_timestamp and p.time() is not None
        assert p.duration()>0
        p.add.setChecked(False)
        w.player.setPosition(1000);w.player.play()
        until(lambda:w._source_timestamp is not None and w._source_timestamp>=1.)
        w.pause();app.processEvents()
        p.add.setChecked(True);until(lambda:p.drawing)
        shown=p.time()
        rect=w.video_widget.image_rect()
        start=QPoint(int(rect.x()+rect.width()*.3),int(rect.y()+rect.height()*.3))
        end=QPoint(int(rect.x()+rect.width()*.6),int(rect.y()+rect.height()*.6))
        QTest.mousePress(w.video_widget,Qt.LeftButton,pos=start)
        QTest.mouseMove(w.video_widget,end)
        QTest.mouseRelease(w.video_widget,Qt.LeftButton,pos=end)
        assert len(p.masks)==1,p.status.text()
        assert abs(p.masks[0]['keys'][0][0]-shown)<1e-6
        w.video.setText(str(ROOT/'validation/ai-masks/object.mp4'))
        assert p.time() is None and w._source_image is None
        assert not p.ready()
    print('PASS: real video without ffprobe index; draw after seek; mask matches displayed timestamp; source switch clears stale frame')
finally:
    w.close();app.processEvents()
