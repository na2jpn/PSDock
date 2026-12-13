from PySide6.QtCore import Qt,Signal,QPoint,QRectF,QSize,QEvent,QMimeData
from PySide6.QtGui import QColor,QPainter,QPen,QFont,QDrag,QIcon,QPixmap
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QToolButton,QFrame,QSizePolicy,QLayout
from .core import THEMES,FLOATABLE
from .fonts import FONT_FAMILY

class Frequency(QLabel):
    clicked=Signal()
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.setMinimumSize(1,30);self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
    def fit_font(self):
        from PySide6.QtGui import QFontMetrics
        font=QFont(FONT_FAMILY);size=min(72,max(12,self.height()-4));font.setPixelSize(size)
        while size>10 and QFontMetrics(font).horizontalAdvance(self.text())>self.width()-8:
            size-=1;font.setPixelSize(size)
        self.setFont(font)
        self.setStyleSheet(f'background:transparent;color:{self.owner.p["frequency_color"]};font-family:"{FONT_FAMILY}";font-size:{size}px;border:0;')
    def setText(self,text):super().setText(text);self.fit_font()
    def resizeEvent(self,e):super().resizeEvent(e);self.fit_font()
    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:self.clicked.emit()
    def wheelEvent(self,e):self.owner.adjust(1 if e.angleDelta().y()>0 else -1);e.accept()

def panel_border(theme):
    base,accent=[QColor(c) for c in THEMES[theme]]
    return QColor(*(round(a*.50+b*.50) for a,b in zip(base.getRgb()[:3],accent.getRgb()[:3]))).name()

def window_icon(floating,color):
    pix=QPixmap(22,22);pix.fill(Qt.transparent);p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing);p.setPen(QPen(QColor(color),1.7))
    p.drawRect(3,7,12,11)
    if floating:
        p.drawLine(19,3,10,12);p.drawLine(10,7,10,12);p.drawLine(10,12,15,12)
    else:
        p.drawLine(10,12,19,3);p.drawLine(13,3,19,3);p.drawLine(19,3,19,9)
    p.end();return QIcon(pix)

class PanelName(QLabel):
    def __init__(self,text):
        super().__init__(text);self.full_text=text;self.setMinimumWidth(0);self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
    def resizeEvent(self,event):
        super().resizeEvent(event);self.setText(self.fontMetrics().elidedText(self.full_text,Qt.ElideRight,self.width()))

class DragMark(QWidget):
    def __init__(self, color):
        super().__init__();self.color=color;self.setFixedWidth(28);self.setAttribute(Qt.WA_TransparentForMouseEvents,True)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);p.setPen(Qt.NoPen);p.setBrush(QColor(self.color))
        for x in (10,17):
            for y in (-6,0,6):p.drawEllipse(QRectF(x-1.5,self.height()/2+y-1.5,3,3))

class Title(QWidget):
    def __init__(self,dock):
        super().__init__(dock);self.dock=dock;self.start=None;self.setFixedHeight(38);self.setCursor(Qt.OpenHandCursor)
        t=dock.owner.t;base,accent=THEMES[dock.owner.p['theme']]
        self.setObjectName('part_title_'+dock.key);self.setAttribute(Qt.WA_StyledBackground,True)
        self.setStyleSheet(f'QWidget#{self.objectName()} {{background:{base};border:0;border-top:0;border-bottom:0;}} QLabel {{background:transparent;}}')
        row=QHBoxLayout(self);row.setContentsMargins(4,2,3,2);row.setSpacing(2)
        grip=DragMark(accent);row.addWidget(grip)
        label=PanelName(t('part.'+dock.key));label.setObjectName('part_name_'+dock.key);label.setStyleSheet(f'color:{accent};font-weight:700;background:transparent;');label.setAttribute(Qt.WA_TransparentForMouseEvents,True);row.addWidget(label,1)
        self.float_button=None
        if dock.key in FLOATABLE:
            self.float_button=QToolButton();self.float_button.clicked.connect(lambda:dock.setFloating(not dock.isFloating()));row.addWidget(self.float_button)
        self.fold_button=QToolButton();self.fold_button.setText('−');self.fold_button.setToolTip(t('collapse_hint'));self.fold_button.clicked.connect(dock.collapse);row.addWidget(self.fold_button)
        close=QToolButton();close.setText('×');close.setToolTip(t('hide_hint'));close.clicked.connect(dock.hide);row.addWidget(close)
        for b in self.findChildren(QToolButton):b.setFixedSize(28,28);b.setCursor(Qt.ArrowCursor);b.setStyleSheet(f'QToolButton {{border:1px solid {panel_border(dock.owner.p["theme"])};border-radius:3px;color:{accent};}} QToolButton:hover {{background:#536579;}}')
        self.setToolTip(t('part.'+dock.key)+'\n'+t('drag_hint'));self.refresh()
    def refresh(self):
        if self.float_button:
            self.float_button.setIcon(window_icon(self.dock.isFloating(),THEMES[self.dock.owner.p['theme']][1]));self.float_button.setIconSize(QSize(22,22));self.float_button.setToolTip(self.dock.owner.t('dock_hint' if self.dock.isFloating() else 'float_hint'))
    def mousePressEvent(self,e):
        self.dock.owner.activate_profile()
        if e.button()==Qt.LeftButton:
            self.start=e.globalPosition().toPoint();self.origin=self.dock.pos();self.global_origin=self.dock.mapToGlobal(QPoint(0,0));self.dock.raise_()
            if self.dock.isFloating():
                handle=self.dock.windowHandle()
                if handle and handle.startSystemMove():self.start=None
    def mouseMoveEvent(self,e):
        if self.start is not None and e.buttons()&Qt.LeftButton:
            pos=self.origin+e.globalPosition().toPoint()-self.start
            if self.dock.isFloating():self.dock.move(pos)
            else:self.dock.owner.move_panel_global(self.dock.key,self.global_origin+e.globalPosition().toPoint()-self.start)
    def mouseReleaseEvent(self,e):self.start=None

class PartDock(QFrame):
    visibilityChanged=Signal(bool)
    topLevelChanged=Signal(bool)
    def __init__(self,key,body,owner):
        super().__init__(owner.panel_parent(key));self.key=key;self.owner=owner;self.folded=False;self.floating=False;self._body=body;self.docked_rect=None
        self.setObjectName('part_'+key);self.setWindowTitle(owner.t('part.'+key));self.setAttribute(Qt.WA_StyledBackground,True)
        base,accent=THEMES[owner.p['theme']];self.setStyleSheet(f'QFrame#{self.objectName()} {{background:{base};border:1px solid {panel_border(owner.p["theme"])};border-radius:4px;}}')
        self.box=QVBoxLayout(self);self.box.setContentsMargins(1,1,1,1);self.box.setSpacing(0);self.box.setSizeConstraint(QLayout.SetNoConstraint);self.header=Title(self);self.box.addWidget(self.header);self.box.addWidget(body,1)
        self.grip=CornerGrip(owner,key,self);self.grip.setToolTip(owner.t('resize_hint'));self.topLevelChanged.connect(lambda _:self.header.refresh())
    def widget(self):return self._body
    def titleBarWidget(self):return self.header
    def isFloating(self):return self.floating
    def setFloating(self,value):
        if bool(value)==self.floating:return
        if value and self.key not in FLOATABLE:return
        visible=not self.isHidden()
        if value:
            self.docked_rect=self.geometry();point=self.mapToGlobal(QPoint(0,0));self.floating=True;self.setParent(self.owner,Qt.Window|Qt.FramelessWindowHint);self.move(point)
            self.setWindowTitle(self.owner.label()+' — '+self.owner.t('part.'+self.key))
        else:
            self.floating=False;self.setParent(self.owner.panel_parent(self.key),Qt.Widget)
            if self.docked_rect:self.setGeometry(self.docked_rect)
            self.setWindowTitle(self.owner.t('part.'+self.key))
        self.setVisible(visible);self.topLevelChanged.emit(self.floating);self.owner.update_extent()
    def collapse(self):
        self.folded=not self.folded;self.grip.setVisible(not self.folded);self._body.setVisible(not self.folded);self.header.fold_button.setText('+' if self.folded else '−')
        if self.folded:self.expanded_size=self.size();self.resize(self.width(),40)
        else:self.resize(getattr(self,'expanded_size',QSize(self.width(),172)))
        self.owner.update_extent()
    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,'grip'):self.grip.move(self.width()-self.grip.width()-1,self.height()-self.grip.height()-1);self.grip.raise_()
    def showEvent(self,e):super().showEvent(e);self.visibilityChanged.emit(True)
    def hideEvent(self,e):super().hideEvent(e);self.visibilityChanged.emit(False)
    def closeEvent(self,e):self.hide();e.ignore()

class CornerGrip(QWidget):
    def __init__(self,owner,key,parent=None):
        super().__init__(parent);self.owner=owner;self.key=key;self.origin=None;self.setFixedSize(22,22);self.setCursor(Qt.SizeFDiagCursor)
    def paintEvent(self,e):
        p=QPainter(self);p.setPen(QPen(QColor(THEMES[self.owner.p['theme']][1]),1.6))
        for i in (5,10,15):p.drawLine(20-i,20,20,20-i)
    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:
            d=self.owner.docks[self.key];self.owner.activate_profile();self.origin=e.globalPosition().toPoint();self.start_size=d.size();d.minimum_notice=None;d.left_limit_notice=False;d.raise_()
    def mouseMoveEvent(self,e):
        if self.origin is not None and e.buttons()&Qt.LeftButton:
            delta=e.globalPosition().toPoint()-self.origin;self.owner.resize_panel(self.key,self.start_size.width()+delta.x(),self.start_size.height()+delta.y(),True)
    def mouseReleaseEvent(self,e):self.origin=None

class RigHeader(QLabel):
    def __init__(self,index,text,parent=None):
        super().__init__(text,parent);self.index=index;self.start=QPoint();self.setCursor(Qt.OpenHandCursor)
        self.setMargin(10);self.setStyleSheet('font-weight:700; background:#263342; border-radius:5px;')
    def mousePressEvent(self,e): self.start=e.position().toPoint()
    def mouseMoveEvent(self,e):
        if e.buttons()&Qt.LeftButton and (e.position().toPoint()-self.start).manhattanLength()>10:
            drag=QDrag(self);mime=QMimeData();mime.setData('application/x-psdock-rig',str(self.index).encode());drag.setMimeData(mime);drag.exec(Qt.MoveAction)

class RigColumn(QFrame):
    moved=Signal(int,int)
    def __init__(self,index):
        super().__init__();self.index=index;self.setAcceptDrops(True)
    def dragEnterEvent(self,e):
        if e.mimeData().hasFormat('application/x-psdock-rig'):e.acceptProposedAction()
    def dropEvent(self,e):
        try: src=int(bytes(e.mimeData().data('application/x-psdock-rig')).decode())
        except ValueError:return
        if src in [0,1,2]:self.moved.emit(src,self.index);e.acceptProposedAction()

