import os
from tools.qt_test_environment import qt_test_application
import unittest,tempfile,shutil,json
from pathlib import Path
from PySide6.QtWidgets import QApplication,QPushButton
from PySide6.QtGui import QImage,QColor
from psdock.app import MainWindow
from psdock.core import ROOT,Store
APP=qt_test_application()
class FeatureTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.temp.name)/'lang');self.store=Store(self.temp.name);self.store.data['profiles'][0]['model']='IC-7300';self.window=MainWindow(self.store);self.window.show();APP.processEvents()
 def tearDown(self):self.window.close();APP.processEvents();self.temp.cleanup()
 def test_connected_controls_and_meter_values(self):
  session=self.window.sessions[0];session.config=self.store.data['profiles'][0].copy();session.online=True;session.state={'frequency':14074000,'mode':'USB','s_meter':123,'ptt':False,'af':51};self.window.radio_changed(0,session.state);self.window.radio_status(0,'online');ws=self.window.workspaces[0]
  self.assertEqual(ws.fields['frequency'].text(),'014.074.000');self.assertEqual(ws.fields['level_af'][0].value(),51);self.assertIn('S9',ws.fields['meters'].gauges['S'].display()[1]);self.assertFalse(ws.fields['ptt'].isEnabled());self.assertTrue(ws.fields['level_af'][0].isEnabled())
  session.online=False;session.state={};ws.update_runtime();self.assertFalse(ws.fields['level_af'][0].isEnabled())
 def test_guides_assets_and_timezone_data(self):
  for key in ['setup','shortcuts','capabilities']:
   self.window.open_guide(key);first=self.window.guide_windows[key];self.window.open_guide(key);self.assertIs(first,self.window.guide_windows[key]);first.close()
  from zoneinfo import ZoneInfo
  self.store.data['timezone']='Europe/London';self.window.tick();self.assertIn('UTC',self.window.clock.text());self.assertTrue((ROOT/'assets/psdock.ico').exists())
 def test_image_preparation(self):
  panel=self.window.workspaces[0].fields['sstv_panel'];panel.image=QImage(100,100,QImage.Format_RGB32);panel.image.fill(QColor('red'));panel.caption.setText('JH1HST');image=panel.prepared();self.assertEqual((image.width(),image.height()),(320,256));self.assertEqual(image.pixelColor(160,100).name(),'#ff0000')
 def test_three_radio_independent_scroll_and_state(self):
  for p in self.store.data['profiles']:p['enabled']=True
  self.window.change_view('triple');APP.processEvents();self.assertEqual(len(self.window.headers),3);self.window.radio_status(1,'online');self.assertIn(self.window.t('online'),self.window.headers[1].text());self.assertIn(self.window.t('offline'),self.window.headers[0].text())
