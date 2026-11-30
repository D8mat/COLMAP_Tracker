"""Deterministic diagnostics checks plus real Qt dock construction."""
import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
os.environ['ALIEN_TRACKER_STATE_DIR']=str(Path(__file__).resolve().parents[1]/'validation/diagnostics-state')
import desktop
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QPixmap,QColor
from playback_diagnostics import timed
app=QApplication([])
w=desktop.Window()
d=w.playback_diagnostics
a=w.image
pixmap=QPixmap(20,20);pixmap.fill(QColor('red'));a.setPixmap(pixmap)
w.source_mode=False;w.playing=True
with patch('playback_diagnostics.time.perf_counter',return_value=10.) as clock:
    for i in range(31):
        clock.return_value=10+i/30;w.frame=i+1;d.painted(a);d.painted(a)
    d.refresh()
    assert len(d.frames)==31 and d.dropped==0
    assert '30.0 fps' in d.label.text(),d.label.text()
    w.frame=34;clock.return_value=11.1;d.painted(a)
    assert d.dropped==2
    w.playing=False;d.refresh();assert '0.0 fps' in d.label.text()
    w.playing=True;w.frame=80;d.painted(a);assert d.dropped==0
    w.frame=1;d.painted(a);assert len(d.frames)==1 and d.dropped==0
    clock.return_value=15;d.refresh();assert '0.0 fps' in d.label.text()
    d.reset();assert not d.frames and not d.samples and d.last is None
    a.clear();d.painted(a);assert not d.frames
w.playing=False
w.show();app.processEvents()
assert d.dock.isVisible()
d.dock.toggleViewAction().trigger();assert not d.dock.isVisible()
w.close();app.processEvents()
print('PASS diagnostics: distinct paints, FPS, skips, pause, restart, loop, stale frames, reset, missing image, dock toggle')
