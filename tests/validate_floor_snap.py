import sys,os,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app'))
os.environ['ALIEN_TRACKER_STATE_DIR']=str(ROOT/'validation/floor-snap/state')
import desktop
from PySide6.QtWidgets import QApplication
app=QApplication([]);w=desktop.Window();w.project.confirm_discard=lambda:True
try:
    e=w.editor;v=w.viewport
    assert not e.snap_floor.isEnabled()
    v.add_primitive('Cube');v.objects[0]['position']=[2.,3.,5.];v.objects[0]['scale']=2.;v.edited.emit()
    before=copy.deepcopy(v.objects[0]);w.history.capture();count=len(w.history.undo_stack)
    e.snap_floor.click();assert v.objects[0]['position']==[2.,3.,2.]
    assert len(w.history.undo_stack)==count+1
    w.history.undo();assert v.objects[0]==before
    w.history.redo();assert v.objects[0]['position']==[2.,3.,2.]
    v.objects[0]['locked']=True;v.edited.emit();assert not e.snap_floor.isEnabled()
    e.snap_to_floor();assert v.objects[0]['position']==[2.,3.,2.]
    v.objects[0]['locked']=False;w.floor_height.setValue(4.);v.edited.emit();e.snap_floor.click()
    assert v.objects[0]['position']==[2.,3.,6.]
    v.add_primitive('Cone');e.snap_floor.click();assert abs(v.objects[1]['position'][2]-4)<1e-8
    print('PASS floor button, cube/cone, floor height, locked objects, single-step Undo/Redo')
finally:w.close();app.processEvents()
