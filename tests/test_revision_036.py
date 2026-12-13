"""Bundled fonts without OS fonts, themed captions and real window actions."""
import os
from tools.qt_test_environment import qt_test_application
import shutil, subprocess, sys, tempfile, unittest, gc, weakref
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt, QPoint, QPointF, QEvent, QSize
from PySide6.QtGui import QColor, QMouseEvent, QWindow
from PySide6.QtWidgets import QTextBrowser
from PySide6.QtTest import QTest
from psdock.core import ROOT, Store, THEMES
from psdock.app import MainWindow, STYLE
from psdock.window_chrome import ThemedMainWindow
from psdock.update_ui import AboutDialog

APP = qt_test_application()
APP.setQuitOnLastWindowClosed(False)
APP.setStyleSheet(STYLE)


def move_with_button(widget, point, global_point):
    event = QMouseEvent(QEvent.MouseMove, QPointF(point), QPointF(global_point), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
    APP.sendEvent(widget, event); APP.processEvents()


class Revision036Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        shutil.copytree(ROOT/'lang', Path(self.tmp.name)/'lang')
        self.store = Store(self.tmp.name); self.store.data['ui_preview'] = True
        for p, theme in zip(self.store.data['profiles'], ('red','green','purple')):
            p.update(enabled=True, model='IC-7300', theme=theme)
        self.windows = []

    def tearDown(self):
        for window in reversed(self.windows):
            window.close(); window.deleteLater()
        APP.sendPostedEvents(None, QEvent.DeferredDelete); APP.processEvents(); self.tmp.cleanup()

    def main_window(self):
        window = MainWindow(self.store,preview=True); self.windows.append(window); window.show(); APP.processEvents(); return window

    def test_all_eight_caption_colours_and_floating_panel_own_theme(self):
        window = self.main_window()
        for theme, (base, foreground) in THEMES.items():
            self.store.data['profiles'][0]['theme'] = theme; window.select_target(0); APP.processEvents()
            self.assertEqual(window.chrome.bar.base, base)
            self.assertEqual(window.chrome.bar.foreground, foreground)
            self.assertEqual(window.chrome.bar.grab().toImage().pixelColor(2,18), QColor(base))
        window.select_target(1); self.assertEqual(window.chrome.bar.base, THEMES['green'][0])
        dock = window.workspaces[1].docks['scope']; dock.setFloating(True); APP.processEvents()
        self.assertTrue(dock.windowFlags() & Qt.FramelessWindowHint)
        self.assertEqual(dock.header.grab().toImage().pixelColor(2,18), QColor(THEMES['green'][0]))
        window.select_target(2); self.assertEqual(window.chrome.bar.base, THEMES['purple'][0])
        self.assertEqual(dock.header.grab().toImage().pixelColor(2,18), QColor(THEMES['green'][0]))
        dock.setFloating(False); window.change_view('triple'); window.select_target(1)
        self.assertEqual(window.chrome.bar.base, THEMES['green'][0])

    def test_caption_actions_move_resize_maximize_and_honour_close_rejection(self):
        class GuardedWindow(ThemedMainWindow):
            allow_close = False
            def closeEvent(self, event):
                if self.allow_close: event.accept()
                else: event.ignore()
        window = GuardedWindow(); self.windows.append(window); window.setMinimumSize(200,150)
        window.resize(500,350); window.move(100,100); window.show(); APP.processEvents()
        bar = window.chrome.bar; window.setWindowTitle('PSDock caption test')
        self.assertEqual(bar.title.text(), window.windowTitle())
        with patch.object(QWindow, 'startSystemMove', return_value=False):
            point = QPoint(60,18); origin = window.pos(); global_point = bar.mapToGlobal(point)
            QTest.mousePress(bar, Qt.LeftButton, pos=point)
            move_with_button(bar, point+QPoint(70,35), global_point+QPoint(70,35))
            QTest.mouseRelease(bar, Qt.LeftButton)
            self.assertEqual(window.pos(), origin+QPoint(70,35))
        with patch.object(QWindow, 'startSystemResize', return_value=False):
            edge = window.chrome.handles[-1]; start = window.size(); point = QPoint(2,2); global_point = edge.mapToGlobal(point)
            QTest.mousePress(edge, Qt.LeftButton, pos=point)
            move_with_button(edge, point+QPoint(30,20), global_point+QPoint(30,20)); QTest.mouseRelease(edge, Qt.LeftButton)
            self.assertEqual(window.size(), QSize(start.width()+30,start.height()+20))
        bar.buttons['maximize'].click(); APP.processEvents(); self.assertTrue(window.isMaximized())
        self.assertTrue(all(handle.isHidden() for handle in window.chrome.handles))
        bar.buttons['maximize'].click(); APP.processEvents(); self.assertFalse(window.isMaximized())
        bar.buttons['minimize'].click(); APP.processEvents(); self.assertTrue(window.isMinimized())
        window.showNormal(); APP.processEvents(); bar.buttons['close'].click(); self.assertTrue(window.isVisible())
        window.allow_close = True; bar.buttons['close'].click(); self.assertFalse(window.isVisible())

    def test_caption_does_not_retain_a_closed_window_until_cyclic_gc(self):
        enabled = gc.isenabled(); gc.disable()
        try:
            window = ThemedMainWindow(); window.show(); APP.processEvents(); window.close()
            reference = weakref.ref(window); del window
            self.assertIsNone(reference(), 'Caption children retained their closed parent')
        finally:
            if enabled: gc.enable()

    def test_about_has_font_notice_and_dialog_caption_inherits_theme(self):
        window = self.main_window(); window.select_target(2)
        dialog = AboutDialog(window); self.windows.append(dialog); dialog.show(); APP.processEvents()
        self.assertEqual(dialog.chrome.bar.base, THEMES['purple'][0])
        self.assertTrue(dialog.chrome.bar.isVisible())
        self.assertEqual(dialog.grab().toImage().pixelColor(dialog.width()//2,18), QColor(THEMES['purple'][0]))
        text = dialog.findChild(QTextBrowser).toPlainText()
        self.assertIn('Noto Sans JP', text); self.assertIn('Copyright 2014-2021 Adobe', text)
        self.assertIn('GNU General Public License v3.0', text)
        self.assertIn('GPL-3.0-only', text)
        self.assertIn('/LICENSE"', dialog.findChild(QTextBrowser).toHtml())
        self.assertIn('SIL Open Font License 1.1', text)
        self.assertIn('assets/fonts/OFL.txt', dialog.findChild(QTextBrowser).toHtml())
        dialog.chrome.bar.buttons['close'].click(); self.assertFalse(dialog.isVisible())

    def test_fontless_offscreen_process_uses_bundled_font_and_one_cell_rx(self):
        config = Path(self.tmp.name)/'empty-fontconfig.conf'
        config.write_text('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd"><fontconfig></fontconfig>')
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QPA_FONTDIR=str(ROOT/'assets/fonts'), FONTCONFIG_FILE=str(config), PYTHONPATH=str(ROOT))
        script = '''
import sys
from pathlib import Path
from tools.qt_test_environment import qt_test_application
from PySide6.QtGui import QFont, QFontInfo, QRawFont
from psdock.app import MainWindow, STYLE
from psdock.core import Store
from psdock.fonts import FONT_FAMILY
app=qt_test_application();app.setStyleSheet(STYLE)
assert QFontInfo(app.font()).family()==FONT_FAMILY
assert QFontInfo(app.font()).styleName()=='Regular'
bold=QFont(app.font());bold.setWeight(QFont.Bold)
assert QFontInfo(bold).styleName()=='Bold'
raw=QRawFont.fromFont(app.font())
assert all(raw.glyphIndexesForString('周波数受信送信無線機設定英数字ABC0123−×'))
store=Store(sys.argv[1]);store.data['ui_preview']=True
for p in store.data['profiles']:p.update(model='IC-7300',enabled=True)
w=MainWindow(store,preview=True);w.show();app.processEvents()
ws=w.workspaces[0]
assert ws.docks['rx'].size().toTuple()==(212,172),ws.docks['rx'].size()
assert ws.docks['mode'].size().toTuple()==(212,172)
assert QFontInfo(ws.fields['frequency'].font()).family()==FONT_FAMILY
w.close();print('No OS fonts: Japanese/Latin glyphs and 1x1 RX/mode passed')
'''
        result = subprocess.run([sys.executable,'-c',script,self.tmp.name],cwd=ROOT,env=env,capture_output=True,text=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
        self.assertIn('1x1 RX/mode passed',result.stdout)


if __name__ == '__main__': unittest.main()
