"""Wider native text must not force the three IC-7300 RX choices onto two rows."""
import os
from tools.qt_test_environment import qt_test_application
import shutil,tempfile,unittest,subprocess,sys
from pathlib import Path
from PySide6.QtCore import QPoint,QRect,QEvent
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication,QStyleFactory,QWidget
from psdock.app import MainWindow,STYLE
from psdock.core import Store,ROOT
from psdock.panel_controls import ChoiceButtons
APP=qt_test_application();APP.setQuitOnLastWindowClosed(False)

class CompactRxRowsTests(unittest.TestCase):
 def test_wider_native_text_keeps_rx_readable_in_one_cell(self):
  # Keep global font/style changes isolated from the suite's other Qt windows.
  env=dict(os.environ);env['PYTHONPATH']=str(ROOT)+os.pathsep+env.get('PYTHONPATH','')
  result=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--wide-font-worker'],env=env,capture_output=True,text=True,timeout=60)
  self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
 def run_wider_cases(self):
  font=QFont(APP.font());sheet=APP.styleSheet();style=APP.style().objectName() or 'Fusion'
  try:
   APP.setStyleSheet(STYLE)
   for native_style in (s for s in ('Windows','Fusion') if s in QStyleFactory.keys()):
    APP.setStyle(native_style)
    for stretch in (115,125):
     native=QFont('Sans Serif',12);native.setStretch(stretch);APP.setFont(native)
     with self.subTest(style=native_style,stretch=stretch),tempfile.TemporaryDirectory() as tmp:
      shutil.copytree(ROOT/'lang',Path(tmp)/'lang');store=Store(tmp);store.data['ui_preview']=True
      for p in store.data['profiles']:p.update(model='IC-7300',enabled=True)
      w=MainWindow(store,preview=True)
      try:
       w.show();APP.processEvents();ws=w.workspaces[0];dock=ws.docks['rx'];self.assertEqual(dock.size().toTuple(),(212,172))
       for control,key in ws.fields['radio_controls']:
        if key not in ('preamp','attenuator','agc'):continue
        control.buttons()[-1].click();APP.processEvents()
        self.assertEqual(ws.values()[key],control.buttons()[-1].property('choiceValue'))
        self.assertEqual(control.heightForWidth(control.width()),26,key)
        for b in control.buttons():
         self.assertEqual(b.font().pixelSize(),12)
         self.assertGreaterEqual(b.width(),b.fontMetrics().horizontalAdvance(b.text())+6,b.text())
         self.assertTrue(control.rect().contains(b.geometry()),(key,b.text()))
         self.assertTrue(dock.widget().rect().contains(QRect(b.mapTo(dock.widget(),QPoint(0,0)),b.size())),key)
      finally:w.close();w.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete);APP.processEvents()
  finally:APP.setStyle(style);APP.setFont(font);APP.setStyleSheet(sheet)
 def test_text_that_cannot_fit_still_wraps_without_hiding_options(self):
  host=QWidget();host.setStyleSheet(STYLE)
  control=ChoiceButtons([('FAST',1),('MID',2),('SLOW',3)],parent=host,compact_row=True)
  try:
   height=control.heightForWidth(75);self.assertGreater(height,26);control.resize(75,height)
   control.flow.setGeometry(QRect(0,0,75,height))
   changed=[];control.changed.connect(changed.append)
   for b in control.buttons():
    self.assertTrue(control.rect().contains(b.geometry()));b.click()
   self.assertEqual(changed,[1,2,3])
  finally:host.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete)

if __name__=='__main__':
 if '--wide-font-worker' in sys.argv:
  result=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([CompactRxRowsTests('run_wider_cases')]))
  raise SystemExit(0 if result.wasSuccessful() else 1)
 unittest.main()
