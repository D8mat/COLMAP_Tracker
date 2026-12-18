"""Integration check with an existing extracted COLMAP image directory."""
import os, sys, time
from pathlib import Path
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'app'))
os.environ['ALIEN_TRACKER_STATE_DIR']=str(root/'validation/live-test/state')
import desktop
from image_sequence import scan_sequence

folder = Path(sys.argv[1]).resolve()
app = desktop.QApplication([])
w = desktop.Window()
w.project.confirm_discard=lambda: True
try:
    w.show()
    from sequence_preview import first_size
    data=scan_sequence(folder,6.)
    data['size']=first_size(folder,data)
    w.sequence.configure(folder,data)
    w.sequence.show()
    w.output.setText(str(root/'validation/live-test'))
    w.fps.setValue(6)
    w.size.setValue(1280)
    w.gpu.setChecked(False)
    assert w.start_job(),w.status.text()
    job = w.job
    deadline=time.monotonic()+180
    seen=set()
    while w.job:
        app.processEvents()
        assert time.monotonic()<deadline
        if w.live.token and w.live.token not in seen:
            seen.add(w.live.token)
            print(w.live.token[0],w.live.info.text(),flush=True)
            if w.live.token[0]==4:
                assert len(w.live.scene.path) and len(w.live.scene.points)
                w.live.toggle()
                w.live.toggle()
        time.sleep(.015)
    assert job.state=='done',(job.message,job.folder)
    assert w.view_stack.currentIndex()==0
    assert any(t[0]==4 for t in seen)
    while w.loader and time.monotonic()<deadline:
        app.processEvents()
    assert w.poses
    print('PASS',len(w.poses), 'solved cameras')
finally:
    w.close()
    app.processEvents()
