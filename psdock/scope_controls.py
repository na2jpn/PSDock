"""One wrapping row of direct scope controls; no dropdown or fixed-width overflow."""
from PySide6.QtCore import Signal,QSize
from PySide6.QtWidgets import QWidget,QPushButton,QButtonGroup,QSizePolicy
from .panel_layout import FlowLayout
from .rf_scope import RF_WIDTHS

AF_WIDTHS=(1000,2500,5000,10000,25000)


class ScopeControls(QWidget):
    sourceChanged=Signal(str)
    modeChanged=Signal(str)
    widthChanged=Signal(int)
    def __init__(self,t,parent=None):
        super().__init__(parent);self.flow=FlowLayout(self,spacing=3)
        self.sources=QButtonGroup(self);self.follows=QButtonGroup(self);self.widths=QButtonGroup(self)
        self.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Minimum)
        for label,value in [('RF','auto'),('AF','af')]:self.add(self.sources,label,value,self.sourceChanged)
        for label,value in [(t('fixed'),'fixed'),(t('follow'),'follow')]:self.add(self.follows,label,value,self.modeChanged)
        for width in sorted(set(AF_WIDTHS+RF_WIDTHS)):
            label=f'{width/1000:g}k' if width<1000000 else '1M'
            self.add(self.widths,label,width,self.widthChanged)
        self.configure(False,True,'auto','follow',10000)

    def add(self,group,label,value,signal):
        b=QPushButton(label,self);b.setCheckable(True);b.setProperty('panelButton',True);b.setProperty('choiceValue',value)
        b.setStyleSheet('QPushButton {padding:2px 4px;}');b.ensurePolished()
        from PySide6.QtGui import QFont,QFontMetrics
        font=QFont(b.font());font.setBold(True)
        b.setFixedSize(max(30,QFontMetrics(font).horizontalAdvance(label)+12),24)
        group.addButton(b);self.flow.addWidget(b);b.clicked.connect(lambda checked=False,v=value:signal.emit(v))

    @staticmethod
    def select(group,value):
        group.setExclusive(False)
        for b in group.buttons():b.setChecked(b.property('choiceValue')==value)
        group.setExclusive(True)

    def configure(self,rf,capable,source,mode,width,adjustable=True,span_adjustable=True):
        self.select(self.sources,source if capable else 'af');self.select(self.follows,mode);self.select(self.widths,width)
        for b in self.sources.buttons():b.setEnabled(capable or b.property('choiceValue')=='af')
        visible=RF_WIDTHS if rf else AF_WIDTHS
        for b in self.widths.buttons():b.setVisible(b.property('choiceValue') in visible);b.setEnabled(adjustable and span_adjustable)
        for b in self.follows.buttons():b.setEnabled(adjustable)
        self.updateGeometry()

    def buttons(self):return self.widths.buttons()
    def setValue(self,value):self.select(self.widths,value)
    def heightForWidth(self,width):return self.flow.heightForWidth(width)
    def hasHeightForWidth(self):return True
    def minimumSizeHint(self):return QSize(40,24)
    def sizeHint(self):return QSize(400,self.heightForWidth(400))
