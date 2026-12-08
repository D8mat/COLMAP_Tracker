import os,sys,time,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app'))
os.environ['ALIEN_TRACKER_STATE_DIR']=str(ROOT/'validation/export-preview/state')
import desktop
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
from PySide6.QtCore import QTimer
from pipeline import read_model,CONFIG
folder=ROOT/'validation/export-preview';folder.mkdir(parents=True,exist_ok=True)
app=QApplication([]);w=desktop.Window();w.project.confirm_discard=lambda:True;w.show()
def wait():
    until=time.monotonic()+35
    while w.preview_export.running:
        app.processEvents();time.sleep(.005)
        assert time.monotonic()<until,'Export timeout'
    assert 'Preview exported:' in w.status.text(),w.status.text()
def probe(path):
    ffprobe=str(Path(CONFIG['ffmpeg']).with_name('ffprobe.exe'))
    return json.loads(subprocess.check_output([ffprobe,'-v','error','-show_streams','-of','json',str(path)]))['streams'][0]
try:
    model=ROOT/'validation/p0';w.pending=(model,model,30000/1001);w.model_loaded(read_model(model));app.processEvents()
    w.transport.ranges['solved']=(2,6);w.seek(3);original=w.image.pixmap().toImage()
    w.hide_overlay_toggle.setChecked(True);w.preview_export.start(folder/'hidden.mp4');wait()
    info=probe(folder/'hidden.mp4');assert (info['width'],info['height'])==(320,240);assert int(info['nb_frames'])==5;assert abs(eval(info['avg_frame_rate'])-30000/1001)<.001
    assert w.frame==3 and w.image.pixmap().toImage()==original
    w.hide_overlay_toggle.setChecked(False);w.floor_toggle.setChecked(True)
    w.viewport.add_primitive('Cube');w.cloud_toggle.setChecked(True)
    w.preview_export.start(folder/'grid.mp4');wait()
    assert (folder/'grid.mp4').read_bytes()!=(folder/'hidden.mp4').read_bytes()
    output=folder/'cancel.mp4';output.write_bytes(b'preserve')
    w.preview_export.start(output);w.preview_export.cancel();assert output.read_bytes()==b'preserve' and w.frame==3
    w.video.setText(str(model/'transport.mp4'));w.preview_source();w.player.play()
    deadline=time.monotonic()+10
    while w._source_timestamp is None or not w.transport.stamps:
        app.processEvents();time.sleep(.01);assert time.monotonic()<deadline
    w.pause();w.transport.ranges['source']=(1,5)
    w.preview_export.start(folder/'source.mp4');wait();assert int(probe(folder/'source.mp4')['nb_frames'])==5
    from image_sequence import scan_sequence
    data=scan_sequence(model,24.);data['size']=[320,240];w.sequence.configure(model,data);w.sequence.show()
    deadline=time.monotonic()+10
    while w.video_widget.pixmap() is None or w.video_widget.pixmap().isNull():
        app.processEvents();time.sleep(.01);assert time.monotonic()<deadline
    w.transport.ranges['source']=(2,4)
    w.mask_panel.masks=[dict(name='Export mask',enabled=True,start=0.,end=10.,keys=[[0.,.2,.2,.3,.3]])]
    w.preview_export.start(folder/'sequence.mp4');wait();assert int(probe(folder/'sequence.mp4')['nb_frames'])==3
    old=CONFIG['ffmpeg'];CONFIG['ffmpeg']='missing-ffmpeg-for-test'
    try:
        w.preview_export.start(folder/'failed.mp4')
        deadline=time.monotonic()+10
        while w.preview_export.running:
            app.processEvents();time.sleep(.01);assert time.monotonic()<deadline
        assert not (folder/'failed.mp4').exists() and 'Preview export:' in w.status.text()
    finally:CONFIG['ffmpeg']=old
    from PySide6.QtGui import QColor,QPainter
    from PySide6.QtCore import QPointF
    hires=folder/'hires';hires.mkdir(exist_ok=True)
    image=QImage(1280,720,QImage.Format_RGB32);image.fill(QColor('#808080'))
    painter=QPainter(image)
    for x,y,color in [(0,0,'red'),(1216,0,'green'),(0,656,'blue'),(1216,656,'yellow')]:
        painter.fillRect(x,y,64,64,QColor(color))
    painter.end();image.save(str(hires/'0001.png'))
    data=scan_sequence(hires,24.);data['size']=[1280,720];w.sequence.configure(hires,data);w.sequence.show()
    w.preview_quality.setCurrentIndex(3);w.hide_overlay_toggle.setChecked(True)
    w.video_widget.zoom=2.;w.video_widget.pan=QPointF(180,-90)
    assert w.video_widget.export_image(image)==image,'Export changes/crops full-resolution image'
    w.preview_export.start(folder/'full-resolution.mp4');wait()
    info=probe(folder/'full-resolution.mp4');assert (info['width'],info['height'])==(1280,720)
    subprocess.run([CONFIG['ffmpeg'],'-v','error','-y','-i',str(folder/'full-resolution.mp4'),'-frames:v','1',str(folder/'full-check.png')],check=True)
    decoded=QImage(str(folder/'full-check.png'))
    for x,y in [(32,32),(1248,32),(32,688),(1248,688)]:
        a=image.pixelColor(x,y);b=decoded.pixelColor(x,y)
        assert max(abs(a.red()-b.red()),abs(a.green()-b.green()),abs(a.blue()-b.blue()))<12
    assert w.video_widget.zoom==2. and w.video_widget.pan==QPointF(180,-90)
    print('PASS 1280x720 export at Preview 480 with zoom/pan: all four corners preserved')
    print('PASS sequence with masks and encoder failure cleanup')
    print('PASS solved MP4 frame count/FPS, overlay toggle, preview restore, cancel preserves output, source video export')
finally:
    if w.preview_export.running:w.preview_export.cancel()
    w.close();app.processEvents()
