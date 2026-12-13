from pathlib import Path
from PySide6.QtCore import QByteArray
from PySide6.QtWidgets import QDialog,QVBoxLayout,QTextBrowser,QDialogButtonBox
from .window_chrome import ThemedDialog as QDialog

class GuideWindow(QDialog):
    def __init__(self,app,key):
        super().__init__(app);self.app=app;self.key=key;self.setWindowTitle(app.t('guide.'+key));self.resize(780,650);box=QVBoxLayout(self);browser=QTextBrowser();browser.setOpenExternalLinks(True);box.addWidget(browser)
        language='ja' if app.store.data.get('language')=='ja' else 'en';path=Path(__file__).resolve().parents[1]/'docs/guides'/f'{key}_{language}.html'
        from .core import ROOT
        path=ROOT/'docs/guides'/f'{key}_{language}.html'
        try:browser.setHtml(path.read_text(encoding='utf-8'))
        except OSError:browser.setPlainText(app.t('no_input'))
        buttons=QDialogButtonBox(QDialogButtonBox.Close);buttons.rejected.connect(self.close);box.addWidget(buttons)
        geo=app.store.data.get('guide_geometry',{}).get(key)
        if geo:self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        app.ensure_on_screen(self)
    def closeEvent(self,event):
        self.app.store.data.setdefault('guide_geometry',{})[self.key]=bytes(self.saveGeometry().toBase64()).decode();event.accept()

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QHBoxLayout,QPushButton
from .window_chrome import ThemedWidget

class HistoryWindow(ThemedWidget):
    """A nonmodal document window with native selection, scrolling and resizing."""
    def __init__(self,app):
        super().__init__(app,Qt.Window);self.app=app;self.key='history';self.setWindowTitle(app.t('history'));self.resize(700,580);self.setMinimumSize(320,220)
        box=QVBoxLayout(self);self.browser=QTextBrowser();self.browser.setObjectName('history_text');self.browser.setOpenExternalLinks(True);box.addWidget(self.browser,1)
        self.browser.setPlainText(app.t('history_body'))
        row=QHBoxLayout();row.addStretch();close=QPushButton(app.t('close'));close.clicked.connect(self.close);row.addWidget(close);box.addLayout(row)
        geo=app.store.data.get('guide_geometry',{}).get(self.key)
        if geo:self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        app.ensure_on_screen(self)
    def closeEvent(self,event):
        self.app.store.data.setdefault('guide_geometry',{})[self.key]=bytes(self.saveGeometry().toBase64()).decode();event.accept()
