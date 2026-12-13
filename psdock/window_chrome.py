"""Theme-coloured window decorations independent of OS caption colours."""
import weakref
from PySide6.QtCore import Qt, QObject, QEvent, QPoint, QRect
from PySide6.QtGui import QColor, QPainter, QPen, QLinearGradient
from PySide6.QtWidgets import (QWidget, QMainWindow, QDialog, QMenuBar, QLabel,
    QToolButton, QHBoxLayout, QVBoxLayout, QSizePolicy)
from .core import THEMES


def window_theme(window):
    node = window
    while node is not None:
        profile = getattr(node, 'p', None)
        if isinstance(profile, dict) and profile.get('theme') in THEMES:
            return profile['theme']
        store = getattr(node, 'store', None)
        if store is not None:
            profiles = store.data.get('profiles', [])
            index = store.data.get('active', 0)
            if isinstance(index, int) and 0 <= index < len(profiles):
                theme = profiles[index].get('theme', 'blue')
                if theme in THEMES: return theme
        node = node.parentWidget()
    return 'blue'


class CaptionButton(QToolButton):
    def __init__(self, bar, action):
        super().__init__(bar); self.bar = weakref.proxy(bar); self.action = action
        self.setObjectName('window_' + action); self.setFixedSize(42, 32)
        self.setFocusPolicy(Qt.NoFocus)

    def paintEvent(self, event):
        painter = QPainter(self)
        if self.underMouse() or self.isDown():
            painter.fillRect(self.rect(), QColor('#a93646' if self.action == 'close' else '#526579'))
        painter.setPen(QPen(QColor(self.bar.foreground), 1.5))
        x, y = self.width() // 2, self.height() // 2
        if self.action == 'minimize': painter.drawLine(x-5, y+3, x+5, y+3)
        elif self.action == 'close':
            painter.drawLine(x-5, y-5, x+5, y+5); painter.drawLine(x+5, y-5, x-5, y+5)
        elif self.bar.owner.isMaximized():
            painter.drawRect(x-3, y-5, 8, 8); painter.fillRect(x-6, y-2, 8, 8, QColor(self.bar.base)); painter.drawRect(x-6, y-2, 8, 8)
        else: painter.drawRect(x-5, y-5, 10, 10)


class CaptionBar(QWidget):
    def __init__(self, owner, controls=True):
        super().__init__(owner); self.owner = weakref.proxy(owner); self.start = None
        self.base, self.foreground = THEMES['blue']; self.setFixedHeight(36)
        self.setObjectName('window_caption')
        row = QHBoxLayout(self); row.setContentsMargins(8, 2, 4, 2); row.setSpacing(6)
        self.icon = QLabel(); self.icon.setFixedSize(22, 22)
        self.title = QLabel(owner.windowTitle()); self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        for label in (self.icon, self.title):
            label.setAttribute(Qt.WA_TransparentForMouseEvents); label.setStyleSheet('background:transparent;')
        row.addWidget(self.icon); row.addWidget(self.title, 1)
        self.buttons = {}
        for action in (('minimize', 'maximize', 'close') if controls else ('close',)):
            button = CaptionButton(self, action); row.addWidget(button); self.buttons[action] = button
        if controls:
            self.buttons['minimize'].clicked.connect(owner.showMinimized)
            self.buttons['maximize'].clicked.connect(self.toggle_maximized)
        self.buttons['close'].clicked.connect(owner.close)
        owner.windowTitleChanged.connect(self.title.setText)
        owner.windowIconChanged.connect(self.refresh_icon); self.refresh_icon()

    def refresh_icon(self, *args): self.icon.setPixmap(self.owner.windowIcon().pixmap(20, 20))

    def set_theme(self, theme):
        self.base, self.foreground = THEMES.get(theme, THEMES['blue'])
        self.title.setStyleSheet(f'background:transparent;color:{self.foreground};font-weight:700;')
        self.setProperty('theme', theme)
        for button in self.buttons.values(): button.update()
        self.refresh_controls(); self.update()

    def refresh_controls(self):
        node = self.owner
        while node is not None and not callable(getattr(node, 't', None)): node = node.parentWidget()
        translate = node.t if node is not None else lambda key: key
        for action, button in self.buttons.items():
            key = 'restore' if action == 'maximize' and self.owner.isMaximized() else action
            label = translate('window_' + key); button.setToolTip(label); button.setAccessibleName(label); button.update()

    def paintEvent(self, event):
        painter = QPainter(self); painter.fillRect(self.rect(), QColor(self.base))

    def toggle_maximized(self):
        if self.owner.isMaximized(): self.owner.showNormal()
        else: self.owner.showMaximized()
        self.refresh_controls()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and 'maximize' in self.buttons:
            self.start = None; self.toggle_maximized(); event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.start = event.globalPosition().toPoint(); self.origin = self.owner.pos()
            self.native_move = False; event.accept()

    def mouseMoveEvent(self, event):
        if self.start is None or not event.buttons() & Qt.LeftButton: return
        point = event.globalPosition().toPoint()
        if (point-self.start).manhattanLength() < 4: return
        if self.owner.isMaximized():
            ratio = event.position().x() / max(1, self.width()); self.owner.showNormal()
            self.owner.move(point.x()-round(self.owner.width()*ratio), point.y()-18)
            self.origin = self.owner.pos(); self.start = point
        handle = self.owner.windowHandle()
        if not self.native_move:
            self.native_move = True
            if handle and handle.startSystemMove(): self.start = None; return
        self.owner.move(self.origin + point-self.start)

    def mouseReleaseEvent(self, event): self.start = None


class ResizeEdge(QWidget):
    def __init__(self, owner, edges, cursor):
        super().__init__(owner); self.owner = weakref.proxy(owner); self.edges = edges; self.start = None
        self.setCursor(cursor); self.setObjectName('window_resize_edge')
        self.setAttribute(Qt.WA_NoSystemBackground)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton: return
        handle = self.owner.windowHandle()
        if handle and handle.startSystemResize(self.edges): return
        self.start = event.globalPosition().toPoint(); self.origin = self.owner.geometry()

    def mouseMoveEvent(self, event):
        if self.start is None or not event.buttons() & Qt.LeftButton: return
        delta = event.globalPosition().toPoint()-self.start; rect = QRect(self.origin)
        minimum = self.owner.minimumSize().expandedTo(self.owner.minimumSizeHint())
        maximum = self.owner.maximumSize()
        if self.edges & Qt.LeftEdge:
            width = min(maximum.width(), max(minimum.width(), self.origin.width()-delta.x())); rect.setLeft(self.origin.right()-width+1)
        if self.edges & Qt.RightEdge: rect.setWidth(min(maximum.width(), max(minimum.width(), self.origin.width()+delta.x())))
        if self.edges & Qt.TopEdge:
            height = min(maximum.height(), max(minimum.height(), self.origin.height()-delta.y())); rect.setTop(self.origin.bottom()-height+1)
        if self.edges & Qt.BottomEdge: rect.setHeight(min(maximum.height(), max(minimum.height(), self.origin.height()+delta.y())))
        self.owner.setGeometry(rect)

    def mouseReleaseEvent(self, event): self.start = None


class WindowChrome(QObject):
    def __init__(self, owner, controls=True, overlay=False):
        # Qt owns the decoration children. Back-references must not keep a
        # closed top-level window alive until arbitrary cyclic-GC timing.
        super().__init__(owner); self.owner = weakref.proxy(owner); self.overlay = overlay
        self.bar = CaptionBar(owner, controls); self.handles = []
        specs = [(Qt.LeftEdge, Qt.SizeHorCursor), (Qt.RightEdge, Qt.SizeHorCursor),
                 (Qt.TopEdge, Qt.SizeVerCursor), (Qt.BottomEdge, Qt.SizeVerCursor),
                 (Qt.TopEdge|Qt.LeftEdge, Qt.SizeFDiagCursor), (Qt.TopEdge|Qt.RightEdge, Qt.SizeBDiagCursor),
                 (Qt.BottomEdge|Qt.LeftEdge, Qt.SizeBDiagCursor), (Qt.BottomEdge|Qt.RightEdge, Qt.SizeFDiagCursor)]
        for edges, cursor in specs: self.handles.append(ResizeEdge(owner, edges, cursor))
        owner.installEventFilter(self); self.set_theme(window_theme(owner))

    def set_theme(self, theme): self.bar.set_theme(theme)

    def update_edges(self):
        w, h, s = self.owner.width(), self.owner.height(), 5
        if self.overlay:
            self.bar.setGeometry(0, 0, w, self.bar.height()); self.bar.raise_()
        rects = [(0,s,s,h-2*s),(w-s,s,s,h-2*s),(s,0,w-2*s,s),(s,h-s,w-2*s,s),
                 (0,0,s,s),(w-s,0,s,s),(0,h-s,s,s),(w-s,h-s,s,s)]
        for handle, rect in zip(self.handles, rects):
            handle.setGeometry(*rect); handle.setVisible(not self.owner.isMaximized() and not self.owner.isFullScreen()); handle.raise_()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Show, QEvent.WindowStateChange):
            self.update_edges(); self.bar.refresh_controls()
        return False


class ThemeLine(QWidget):
    """The PS series accent immediately below the main menu."""
    def __init__(self,parent=None):
        super().__init__(parent);self.setObjectName('ps_theme_line');self.setFixedHeight(3);self.set_theme('blue')
    def set_theme(self,theme):
        self.theme=theme;self.update()
    def paintEvent(self,event):
        base,accent=THEMES.get(self.theme,THEMES['blue']);gradient=QLinearGradient(0,0,self.width(),0)
        gradient.setColorAt(0,QColor(base));gradient.setColorAt(.18,QColor(accent));gradient.setColorAt(.65,QColor(base));gradient.setColorAt(1,QColor(base).darker(140))
        painter=QPainter(self);painter.fillRect(self.rect(),gradient)


class ThemedMainWindow(QMainWindow):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs); self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.chrome = WindowChrome(self)
        top = QWidget(self); row = QVBoxLayout(top); row.setContentsMargins(0,0,0,0); row.setSpacing(0)
        row.addWidget(self.chrome.bar); self._theme_menu = QMenuBar(top); row.addWidget(self._theme_menu)
        self.theme_line=ThemeLine(top);row.addWidget(self.theme_line)
        self.setMenuWidget(top)

    def menuBar(self): return self._theme_menu


class ThemedDialog(QDialog):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs); self.chrome = None
        if self.windowType() != Qt.Popup: self.setWindowFlag(Qt.FramelessWindowHint, True)

    def showEvent(self, event):
        if self.chrome is None and self.windowType() != Qt.Popup and self.layout():
            self.chrome = WindowChrome(self, controls=False, overlay=True)
            margins = self.layout().contentsMargins()
            self.layout().setContentsMargins(margins.left(), margins.top()+self.chrome.bar.height(), margins.right(), margins.bottom())
        if self.chrome:
            self.chrome.set_theme(window_theme(self)); self.chrome.bar.show(); self.chrome.update_edges()
        super().showEvent(event)


class ThemedWidget(QWidget):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs); self.setWindowFlag(Qt.FramelessWindowHint, True); self.chrome = None

    def showEvent(self, event):
        if self.chrome is None and self.layout():
            self.chrome = WindowChrome(self, overlay=True)
            margins = self.layout().contentsMargins()
            self.layout().setContentsMargins(margins.left(), margins.top()+self.chrome.bar.height(), margins.right(), margins.bottom())
        if self.chrome:
            self.chrome.set_theme(window_theme(self)); self.chrome.bar.show(); self.chrome.update_edges()
        super().showEvent(event)
