import sys,os,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app'));os.environ['ALIEN_TRACKER_STATE_DIR']=str(ROOT/'validation/compact/state')
import desktop
from PySide6.QtWidgets import QApplication
app=QApplication([]);w=desktop.Window();w.project.confirm_discard=lambda:True
out=ROOT/'validation/compact';out.mkdir(parents=True,exist_ok=True)
try:
 w.workspace.compact.setChecked(True);w.resize(1280,800);w.show()
 def flush():
  for i in range(10):app.processEvents();time.sleep(.02)
 flush();w.grab().save(str(out/'compact.png'))
 assert w.width()<=1280,(w.width(),w.minimumSizeHint().width())
 assert not w.console.isVisible() and not w.playback_diagnostics.dock.isVisible()
 assert not w.workspace.overlay_panel.isVisible()
 baseline=w.image_stack.height()
 w.graph_toggle.setChecked(True);flush();w.grab().save(str(out/'graph.png'))
 print('window',w.width(),w.height(),'video height',baseline,'with graph',w.image_stack.height(),'graph height',w.graph_dock.height(),flush=True)
 assert w.image_stack.height()>=300
 w.camera_editor.corrections_toggle.setChecked(True);flush()
 w.graph_dock.setFloating(True);flush();assert w.image_stack.height()>=baseline-10
 w.graph_dock.close();flush();assert not w.graph_toggle.isChecked()
 w.workspace.overlays.setChecked(True);assert w.workspace.overlay_panel.isVisible()
 w.workspace.tracking.setChecked(False);assert not w.workspace.scroll.isVisible()
 w.workspace.tracking.setChecked(True);w.workspace.compact.setChecked(False);flush()
 assert w.open_button.isVisible() and w.console.isVisible()
 print('PASS compact layout, expandable settings, graph docking/floating, panel toggles and normal layout')
finally:w.close();app.processEvents()
