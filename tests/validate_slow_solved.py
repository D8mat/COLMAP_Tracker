"""Slow disk decoding must still present frames instead of starving the canvas."""
import os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
os.environ['ALIEN_TRACKER_STATE_DIR']=str(ROOT/'validation/slow-solved/state')
import desktop
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QColor
from pipeline import read_model
folder=ROOT/'validation/slow-solved';folder.mkdir(parents=True,exist_ok=True)
app=QApplication([]);w=desktop.Window();w.project.confirm_discard=lambda:True
(folder/'cameras.txt').write_text('1 PINHOLE 320 240 250 250 160 120\n')
(folder/'points3D.txt').write_text('1 0 0 0 255 255 255 0\n')
lines=[]
for i in range(1,91):
    name=f'frame_{i:06}.jpg';lines.extend([f'{i} 1 0 0 0 0 0 -5 1 {name}',''])
    image=QImage(320,240,QImage.Format_RGB32);image.fill(QColor(i*2,40,70));image.save(str(folder/name))
(folder/'images.txt').write_text('\n'.join(lines)+'\n')
try:
    w.pending=(folder,folder,30.);w.model_loaded(read_model(folder));w.show();app.processEvents()
    w.hide_overlay_toggle.setChecked(True);w.preview_quality.setCurrentIndex(3)
    w.pause();w.frame_cache.configure(folder,w.poses)
    original=w.frame_cache.decode
    def slow(path,size):
        time.sleep(.085)
        return original(path,size)
    w.frame_cache.decode=slow
    w.seek(1);w.playing=True;w.play_origin=time.perf_counter();w.play_frame=1;w.schedule_solved()
    presented=[];present=w.present_solved
    def record(frame,image):
        present(frame,image)
        if image is not None:presented.append(frame)
    w.present_solved=record
    deadline=time.perf_counter()+1.5
    while time.perf_counter()<deadline:
        app.processEvents();time.sleep(.001)
    during_playback=list(presented)
    w.pause()
    print('Presented during slow decode:',during_playback,flush=True)
    assert len(set(during_playback))>=8,'Slow decoding starves playback'
    assert all(b>a for a,b in zip(presented,presented[1:])),presented
    w.seek(24);assert w.frame==24 and w.camera_editor.frame==24
    assert w.image.pixmap() is not None
    print('PASS slow solved playback, monotonic frames, exact paused seek, camera synchronization')
finally:
    w.project.confirm_discard=lambda:True;w.close();app.processEvents()
