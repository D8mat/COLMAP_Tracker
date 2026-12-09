"""Space-saving workspace controls; independent of media and project data."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QToolButton,QMenu,QCheckBox,QLayout


class CompactWorkspace:
    def __init__(self,w,header,brand,scroll,panel,split,views,image_layout,rows,note):
        self.note=note;w.settings.setToolTip(note.text())
        self.w=w;self.brand=brand;self.scroll=scroll;self.panel=panel;self.split=split;self.views=views
        self.menu=w.menuBar().addMenu('View')
        self.compact=QAction('Compact layout',w);self.compact.setCheckable(True);self.menu.addAction(self.compact)
        self.tracking=QCheckBox('Tracking panel');self.tracking.setChecked(True);header.insertWidget(0,self.tracking)
        self.tracking.toggled.connect(scroll.setVisible)
        action=QAction('Tracking panel',w);action.setCheckable(True);action.setChecked(True)
        action.toggled.connect(self.tracking.setChecked);self.tracking.toggled.connect(action.setChecked);self.menu.addAction(action)
        self.files=QToolButton();self.files.setText('Files / export');self.files.setPopupMode(QToolButton.InstantPopup)
        files_menu=QMenu(self.files);self.hidden_buttons=[]
        names=('Open video','Open sequence','Prepared scene','Import TXT model','Export .blend','Export preview video…')
        for i in range(header.count()):
            button=header.itemAt(i).widget()
            if button is not None and hasattr(button,'text') and button.text() in names:
                self.hidden_buttons.append(button)
                entry=files_menu.addAction(button.text(),button.click)
                files_menu.aboutToShow.connect(lambda b=button,a=entry:a.setEnabled(b.isEnabled()))
        self.files.setMenu(files_menu);header.insertWidget(1,self.files)
        # Fold all overlay settings together without changing their enabled state.
        self.overlay_panel=QWidget();box=QVBoxLayout(self.overlay_panel);box.setContentsMargins(0,0,0,0);box.setSpacing(3)
        for row in rows:image_layout.removeItem(row);box.addLayout(row)
        image_layout.insertWidget(1,self.overlay_panel)
        image_layout.removeWidget(w.image_title);title=QHBoxLayout();title.addWidget(w.image_title,1)
        self.overlays=QToolButton();self.overlays.setText('Overlay settings');self.overlays.setCheckable(True)
        self.overlays.setChecked(True);self.overlays.toggled.connect(self.overlay_panel.setVisible);title.addWidget(self.overlays)
        image_layout.insertLayout(0,title)
        self.log=QAction('Processing log',w);self.log.setCheckable(True);self.log.setChecked(True)
        self.log.toggled.connect(w.console.setVisible);self.menu.addAction(self.log)
        self.menu.addAction(w.graph_dock.toggleViewAction());self.menu.addAction(w.editor_dock.toggleViewAction())
        self.menu.addAction(w.mesh_dock.toggleViewAction());self.menu.addAction(w.playback_diagnostics.dock.toggleViewAction())
        self.compact.toggled.connect(self.apply)
        area=w.screen().availableGeometry();small=area.width()<=1512 or area.height()<=950
        self.compact.setChecked(small)
        if not small:self.apply(False)

    def apply(self,on):
        w=self.w
        self.note.setVisible(not on)
        self.brand.setVisible(not on);self.files.setVisible(on)
        for button in self.hidden_buttons:button.setVisible(not on)
        self.overlays.setChecked(not on)
        self.log.setChecked(not on)
        w.playback_diagnostics.dock.setVisible(not on)
        w.graph_toggle.setChecked(False)
        self.panel.setMinimumWidth(220 if on else 270)
        self.scroll.setMinimumWidth(230 if on else 280);self.scroll.setMaximumWidth(280 if on else 16777215)
        self.split.setSizes([250 if on else 300,1100]);self.views.setSizes([600,600])
        w.camera_editor.corrections_toggle.setChecked(not on)
        w.camera_editor.graph.setMinimumHeight(100 if on else 125)
        for layout in w.centralWidget().findChildren(QLayout):layout.setSpacing(4 if on else 6)
        w.centralWidget().layout().setContentsMargins(6,4,6,4) if on else w.centralWidget().layout().setContentsMargins(9,9,9,9)
        from ui_theme import STYLE
        compact_style='''
QPushButton { padding:3px 6px; }
QToolButton { background:#333333; border:1px solid #444444; border-radius:3px; padding:3px 6px; }
QToolButton:checked { background:#2f75bd; }
QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox { padding:2px; }
QGroupBox { margin-top:9px; padding-top:7px; }
QDockWidget::title { padding:3px; }
QLabel#section,QLabel#stats { padding:3px; }
'''
        w.setStyleSheet(STYLE+(compact_style if on else ''))
