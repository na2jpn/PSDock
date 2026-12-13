import os
from tools.qt_test_environment import qt_test_application
import json,shutil,tempfile,unittest,sys,time
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint,QPointF
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QSlider,QComboBox,QSpinBox,QPushButton
from psdock.core import ROOT,Store,PARTS,FLOATABLE
from psdock.app import MainWindow,STYLE
from psdock.radio import RadioSession
from psdock.models import CATALOG
APP=qt_test_application()
APP.setStyleSheet(STYLE)

class PreviewTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.tmp.name)/'lang');self.store=Store(self.tmp.name)
  self.store.data['ui_preview']=True;self.store.data['language']='en';self.w=MainWindow(self.store,preview=True);self.w.show();APP.processEvents()
 def tearDown(self):self.w.close();APP.processEvents();self.tmp.cleanup()
 def test_all_parts_controls_and_no_hardware_side_effects(self):
  self.assertEqual(len(self.w.workspaces),3);self.assertEqual(sum(map(len,CATALOG.values())),26)
  ws=self.w.workspaces[0];self.assertEqual(list(ws.docks),PARTS)
  self.assertTrue(all(w.isEnabled() for w,k in ws.fields['radio_controls']))
  real_freq=ws.p['frequency']
  with patch.object(RadioSession,'command',side_effect=AssertionError('radio command leaked')),patch.object(RadioSession,'set_ptt',side_effect=AssertionError('PTT leaked')):
   ws.fields['ptt'].click();self.assertTrue(self.w.preview_values(0)['ptt'])
   ws.set_frequency(433000000);ws.set_mode('DV')
   for widget,key in ws.fields['radio_controls']:
    if isinstance(widget,QSlider):widget.setValue(63)
    elif isinstance(widget,QSpinBox):widget.setValue(widget.maximum())
    elif isinstance(widget,QComboBox):widget.setCurrentIndex(widget.count()-1);widget.activated.emit(widget.currentIndex())
    elif isinstance(widget,QPushButton) and key!='ptt':widget.click()
   self.w.connect_radio(0);self.w.toggle_audio(0)
  self.assertEqual(ws.p['frequency'],real_freq);self.assertEqual(self.w.preview_values(0)['frequency'],433000000)
  self.assertIsNone(self.w.sessions[0].transport);self.assertIsNone(self.w.audio_inputs[0].source)
  self.assertEqual(self.w.sessions[0].state,{})
 def test_values_survive_poll_and_three_profile_roundtrip(self):
  ws=self.w.workspaces[0];ws.control_changed('af',72);ws.set_frequency(144123456);ws.set_mode('USB-D')
  self.w.radio_changed(0,{'frequency':1,'af':0,'mode':'FM'});self.w.tick()
  self.assertEqual(self.w.preview_values(0)['af'],72);self.assertEqual(ws.fields['level_af'][0].value(),72)
  self.assertNotEqual(self.w.preview_values(1)['frequency'],144123456)
  ws.docks['band'].hide();ws.docks['noise'].collapse();self.w.change_view('triple');APP.processEvents()
  self.assertFalse(self.w.workspaces[0].docks['band'].isHidden());self.w.change_view('single');APP.processEvents()
  ws=self.w.workspaces[0];self.assertTrue(ws.docks['band'].isHidden());self.assertTrue(ws.docks['noise'].folded)
  self.w.save();loaded=Store(self.tmp.name);self.assertEqual(loaded.data['profiles'][0]['preview_values']['af'],72)
  self.assertIn('preview_single',loaded.data['profiles'][0]['layouts']);self.assertIn('preview_compact',loaded.data['profiles'][0]['layouts'])
  self.w.set_preview(False);self.assertEqual(self.store.data['profiles'][0]['frequency'],7100000)
  self.assertTrue(all(not s.owned_tx and not s.tx_requested and not s.transport for s in self.w.sessions))
 def test_slider_mouse_wheel_keyboard_and_value_label(self):
  ws=self.w.workspaces[0];slider,label=ws.fields['level_af'];ws.docks['levels'].show();slider.setFocus()
  before=slider.value();QTest.keyClick(slider,Qt.Key_Right);self.assertGreater(slider.value(),before)
  before=slider.value();event=QWheelEvent(QPointF(10,10),QPointF(10,10),QPoint(),QPoint(0,120),Qt.NoButton,Qt.NoModifier,Qt.ScrollUpdate,False)
  APP.sendEvent(slider,event);self.assertGreater(slider.value(),before)
  QTest.mousePress(slider,Qt.LeftButton,pos=QPoint(slider.width()*3//4,slider.height()//2));QTest.mouseMove(slider,QPoint(slider.width()-10,slider.height()//2));QTest.mouseRelease(slider,Qt.LeftButton,pos=QPoint(slider.width()-10,slider.height()//2))
  self.w.tick();self.assertEqual(label.text(),str(slider.value())+'%');self.assertEqual(self.w.preview_values(0)['af'],slider.value())
 def test_float_fold_hide_restore_each_supported_part(self):
  ws=self.w.workspaces[0]
  for key in FLOATABLE:
   d=ws.docks[key];d.show();d.setFloating(True);APP.processEvents();d.resize(520,500);d.move(70,70)
   self.assertTrue(d.isFloating());d.collapse();self.assertTrue(d.folded);d.collapse();d.close();self.assertTrue(d.isHidden())
   self.w.toggle_part(0,key,True);self.assertFalse(d.isHidden());d.setFloating(False);self.assertFalse(d.isFloating())
  self.w.save();self.assertIn('preview_single',Store(self.tmp.name).data['profiles'][0]['layouts'])
 def test_session_guard_and_mode_switch_not_replaying_preview(self):
  s=self.w.sessions[0];s.online=True;s.config={'allow_tx':True}
  self.assertFalse(s.command('frequency',99));self.assertFalse(s.set_ptt(True));s.connect_radio(self.store.data['profiles'][0]);self.assertIsNone(s.transport)
  self.w.workspaces[0].control_changed('ptt',True);self.w.set_preview(False)
  self.assertFalse(s.inhibit);self.assertEqual(s.state,{});self.assertFalse(s.owned_tx);self.assertIsNone(s.transport)
 def test_settings_model_inventory_cancel_and_save(self):
  self.w.open_settings();d=self.w.settings;r=d.rows[0];items=[r['model'].itemText(i) for i in range(r['model'].count())]
  for names in CATALOG.values():
   for name in names:self.assertIn(name,items)
  r['model'].setCurrentText('FT-891');r['model'].activated.emit(r['model'].currentIndex());self.assertEqual(r['backend'].currentData(),'hamlib_dll')
  d.reject();self.assertEqual(self.store.data['profiles'][0]['hamlib_model'],0)
  self.w.open_settings();d=self.w.settings;r=d.rows[0];r['model'].setCurrentText('FT-891');d.commit()
  loaded=Store(self.tmp.name);self.assertEqual(loaded.data['profiles'][0]['hamlib_model'],1036)
  self.assertEqual(loaded.data['profiles'][0]['backend'],'hamlib_dll')

 @unittest.skipIf(sys.platform=='win32','POSIX executable fixture')
 def test_close_cancels_model_query_before_window_exits(self):
  path=Path(self.tmp.name)/'query-tool';path.write_text('#!'+sys.executable+'\nimport time\ntime.sleep(30)\n');path.chmod(0o755)
  self.w.open_settings();query=self.w.settings.queries[0];query.start(str(path));self.assertTrue(self.w.active_queries())
  self.w.close();self.assertTrue(self.w.shutdown_pending)
  end=time.monotonic()+3
  while time.monotonic()<end and self.w.isVisible():APP.processEvents();time.sleep(.005)
  self.assertFalse(self.w.isVisible());self.assertFalse(self.w.active_queries())
