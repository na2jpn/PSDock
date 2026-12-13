from copy import deepcopy
import re
from PySide6.QtCore import Signal,Qt,QSize,QRect
from PySide6.QtGui import QColor,QPainter,QPen
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QTabWidget,QWidget,QFormLayout,
    QCheckBox,QLineEdit,QComboBox,QPushButton,QLabel,QDialogButtonBox,QColorDialog,QMessageBox,
    QGroupBox,QScrollArea,QSpinBox)
from .core import THEMES,hub_mapping
from .radio import RadioSession,serial_inventory,MODEL_ADDRESSES
from .audio import devices
from .models import CATALOG,manufacturer

from .settings_ui import Settings

from .window_chrome import ThemedDialog as QDialog

class HubBranchCheck(QCheckBox):
    """A visible square in every state, with the entire numbered cell clickable."""
    def __init__(self,text,parent=None):
        super().__init__(text,parent);self.setMinimumHeight(28);self.setMinimumWidth(44)
    def sizeHint(self):return QSize(max(44,25+self.fontMetrics().horizontalAdvance(self.text())),28)
    def hitButton(self,pos):return self.rect().contains(pos)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        on=self.isChecked();enabled=self.isEnabled();y=(self.height()-18)//2
        p.setPen(QPen(QColor('#85c5d2' if enabled else '#586675'),1.4))
        p.setBrush(QColor(('#30545c' if on else '#15202b') if enabled else '#29333e'))
        p.drawRoundedRect(QRect(1,y,18,18),3,3)
        if on:
            p.setPen(QPen(QColor('#8ce9df' if enabled else '#81909d'),2,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            p.drawLine(5,y+9,9,y+13);p.drawLine(9,y+13,15,y+5)
        p.setPen(QColor('#dce4eb' if enabled else '#81909d'));p.drawText(QRect(26,0,self.width()-26,self.height()),Qt.AlignLeft|Qt.AlignVCenter,self.text())
        if self.hasFocus():
            p.setBrush(Qt.NoBrush);p.setPen(QPen(QColor('#b9dce5'),1,Qt.DotLine));p.drawRoundedRect(self.rect().adjusted(0,0,-1,-1),3,3)

class ResetLayout(QDialog):
    def __init__(self,app,index):
        super().__init__(app);t=app.t;self.setWindowTitle(t('reset_layout'));root=QVBoxLayout(self)
        text=QLabel(t('reset_note',name=app.profile_label(index)));text.setWordWrap(True);root.addWidget(text)
        check=QCheckBox(t('confirm_reset'));root.addWidget(check)
        buttons=QDialogButtonBox();execute=buttons.addButton(t('execute_reset'),QDialogButtonBox.AcceptRole);execute.setEnabled(False)
        buttons.addButton(t('cancel'),QDialogButtonBox.RejectRole);root.addWidget(buttons)
        check.toggled.connect(execute.setEnabled);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject)

class Hub(QDialog):
    def __init__(self,app):
        super().__init__(app);self.app=app;self.t=t=app.t;self.setWindowTitle(t('hub_settings'));self.resize(630,650)
        root=QVBoxLayout(self);note=QLabel(t('hub_pending'));note.setWordWrap(True);root.addWidget(note)
        self.os_names={row[0].upper() for row in serial_inventory()};inventory=QLabel(t('os_ports')+': '+(', '.join(sorted(self.os_names)) or '—'));inventory.setWordWrap(True);root.addWidget(inventory)
        scroll=QScrollArea();scroll.setWidgetResizable(True);body=QWidget();boxes=QVBoxLayout(body);self.rows=[]
        for i,p in enumerate(app.store.data['profiles']):
            if not p['enabled']:continue
            group=QGroupBox(app.profile_label(i));form=QFormLayout(group);physical=QLineEdit(p['port']);form.addRow(t('physical_port'),physical)
            count=QSpinBox();count.setRange(2,9);count.setValue(max(2,len(p['hub_ports'])));form.addRow(t('client_count'),count)
            result=QLabel();result.setWordWrap(True);form.addRow(t('planned_ports'),result)
            def update(*args,a=physical,b=count,c=result):
                try:c.setText('   /   '.join(hub_mapping(a.text(),b.value())))
                except ValueError:c.setText(t('invalid_port'))
            physical.textChanged.connect(update);count.valueChanged.connect(update);update();boxes.addWidget(group)
            branches=[];branch_row=QHBoxLayout();branch_row.setSpacing(8);form.addRow(branch_row)
            for j in range(9):
                check=HubBranchCheck(str(j+1));check.setAccessibleName(t('hub_branch',n=j+1));check.setChecked(p.get('hub_enabled',[True]*9)[j] if j<len(p.get('hub_enabled',[])) else True);branch_row.addWidget(check);branches.append(check);check.setEnabled(j<count.value())
            count.valueChanged.connect(lambda value,bs=branches:[b.setEnabled(j<value) for j,b in enumerate(bs)])
            self.rows.append((i,physical,count,branches))
        boxes.addStretch();scroll.setWidget(body);root.addWidget(scroll)
        row=QHBoxLayout();reset=QPushButton(t('hub_reset'));reset.clicked.connect(self.reset_plan);row.addWidget(reset);row.addStretch()
        save=QPushButton(t('save_plan'));save.clicked.connect(self.commit);row.addWidget(save);close=QPushButton(t('close'));close.clicked.connect(self.reject);row.addWidget(close);root.addLayout(row)
    def commit(self):
        draft=deepcopy(self.app.store.data['profiles']);used=set()
        physical={p['port'].upper() for p in draft if p['enabled'] and p['port']}
        for i,port,count,branches in self.rows:
            # Hub edits do not silently change the radio's physical COM assignment.
            if port.text().upper()!=draft[i]['port'].upper():
                QMessageBox.warning(self,self.t('error'),self.t('hub_radio_first'));return
            try:planned=hub_mapping(port.text(),count.value())
            except ValueError:QMessageBox.warning(self,self.t('error'),self.t('invalid_port'));return
            if (set(planned)&physical) or (set(planned)&used) or (set(planned)&self.os_names):
                QMessageBox.warning(self,self.t('error'),self.t('hub_collision'));return
            used.update(planned);draft[i]['hub_ports']=planned;draft[i]['hub_enabled']=[b.isChecked() for b in branches[:count.value()]]
        if self.app.commit_profiles(draft):self.accept()

    def reset_plan(self):
        dialog=QDialog(self);dialog.setWindowTitle(self.t('hub_reset'));box=QVBoxLayout(dialog);label=QLabel(self.t('hub_confirm'));label.setWordWrap(True);box.addWidget(label);check=QCheckBox(self.t('confirm_reset'));box.addWidget(check)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.button(QDialogButtonBox.Ok).setEnabled(False);check.toggled.connect(buttons.button(QDialogButtonBox.Ok).setEnabled);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);box.addWidget(buttons)
        if dialog.exec()!=QDialog.Accepted:return
        for _,_,count,branches in self.rows:
            count.setValue(2)
            for b in branches:b.setChecked(True)
