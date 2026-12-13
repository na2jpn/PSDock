"""Native Windows font must not determine styled radio-panel button widths."""
import os
from tools.qt_test_environment import qt_test_application
import shutil,tempfile,unittest
from pathlib import Path
from PySide6.QtCore import QEvent
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication,QStyleFactory
from psdock.core import Store,ROOT
from psdock.app import MainWindow,STYLE

APP=qt_test_application()
APP.setQuitOnLastWindowClosed(False)

class NativeFontLayoutTests(unittest.TestCase):
 def test_native_fonts_preserve_single_and_triple_reference_layout(self):
  old_font=QFont(APP.font());old_sheet=APP.styleSheet();old_style=APP.style().objectName() or 'Fusion'
  styles=[s for s in ('Windows','Fusion') if s in QStyleFactory.keys()]
  try:
   APP.setStyleSheet(STYLE)
   for style in styles:
    APP.setStyle(style)
    for points in (9,12,16,20):
     APP.setFont(QFont('Sans Serif',points))
     for view in ('single','triple'):
      with self.subTest(style=style,points=points,view=view),tempfile.TemporaryDirectory() as tmp:
       shutil.copytree(ROOT/'lang',Path(tmp)/'lang');store=Store(tmp);store.data.update(ui_preview=True,view=view)
       for p in store.data['profiles']:p.update(model='IC-7300',enabled=True)
       w=MainWindow(store,preview=True)
       try:
        w.show();APP.processEvents()
        for ws in w.workspaces:
         dock=ws.docks['mode'];choices=ws.fields['modes']
         if not ws.compact:self.assertEqual(ws.docks['rx'].size().toTuple(),(212,172))
         self.assertEqual(dock.geometry().getRect(),(220,360,212,172))
         for b in choices.buttons():
          choices.setValue(b.property('choiceValue'));APP.processEvents()
          self.assertEqual(b.font().pixelSize(),12)
          self.assertGreaterEqual(b.width(),b.fontMetrics().horizontalAdvance(b.text())+16)
          self.assertTrue(choices.rect().contains(b.geometry()),b.text())
       finally:w.close();w.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete);APP.processEvents()
  finally:
   APP.setStyle(old_style);APP.setFont(old_font);APP.setStyleSheet(old_sheet)

if __name__=='__main__':unittest.main()
