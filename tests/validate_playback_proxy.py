"""Exercise both frame-based proxy paths and restoration of originals."""
import os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'app'))
folder = ROOT/'validation/proxy'
folder.mkdir(exist_ok=True, parents=True)
os.environ['ALIEN_TRACKER_STATE_DIR'] = str(folder/'state')
import desktop
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
from pipeline import read_model

app = QApplication([])
w = desktop.Window()
w.project.confirm_discard = lambda: True
w.proxy.root = folder/'cache'

def wait(check):
    deadline = time.monotonic()+10
    while not check():
        app.processEvents()
        time.sleep(.005)
        assert time.monotonic()<deadline, w.status.text()

try:
    names = [f'f{i:03}.png' for i in range(1,21)]
    lines = []
    for i,name in enumerate(names,1):
        image = QImage(1280,720,QImage.Format_RGB32)
        image.fill(i*200)
        assert image.save(str(folder/name))
        lines.extend([f'{i} 1 0 0 0 0 0 -5 1 {name}',''])
    (folder/'cameras.txt').write_text('1 PINHOLE 1280 720 900 900 640 360\n')
    (folder/'images.txt').write_text('\n'.join(lines)+'\n')
    (folder/'points3D.txt').write_text('1 0 0 0 255 255 255 0\n')
    w.pending = (folder,folder,10.)
    w.model_loaded(read_model(folder))
    w.show()
    app.processEvents()
    for seq in (False,True):
        if seq:
            w.sequence.configure(folder,dict(files=names,size=[1280,720],fps=10.))
            w.sequence.show()
        w.proxy.action.trigger()
        wait(lambda: w.proxy.pending is None)
        assert w.proxy.active(), w.status.text()
        wait(lambda: len(w.proxy.buffered)==20)
        assert w.proxy.cache.get(2).width()==960
        assert w.proxy.original().paths[2].endswith('.png')
        w.toggle_play()
        wait(lambda: (w.sequence.frame if seq else w.frame)>=3)
        w.pause()
        frame = w.sequence.frame if seq else w.frame
        wait(lambda: w.proxy.original().get(frame) is not None)
        w.proxy.use.trigger()
        assert not w.proxy.active()
    w.proxy.clear_action.trigger()
    assert not list(w.proxy.root.glob('*.jpg'))
    assert (folder/names[0]).exists()
    print('Proxy playback OK')
finally:
    w.close()
    app.processEvents()
