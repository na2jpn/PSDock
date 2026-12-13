"""Interaction/regression checks for the independent panel canvas and physical UI."""
import os
from tools.qt_test_environment import qt_test_application
import shutil,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint,QPointF,QEvent
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QDialog,QComboBox,QPushButton
from psdock.app import MainWindow,STYLE
from psdock.core import ROOT,Store,PARTS
from psdock.panel_layout import cell_size,CELL_W,CELL_H,GAP
from psdock.panel_controls import ChoiceButtons,NumberControl
from psdock.model_caps import available_bands,choice_options,meter_values,max_power,DATA
from psdock.meters import swr_color,alc_display,CYAN,GREEN,YELLOW,ORANGE,VERMILION,RED,BLUE
from psdock.radio import RadioSession,bcd_level
APP=qt_test_application()
APP.setStyleSheet(STYLE)
# The unit harness reuses one QApplication across many last-window closes.
APP.setQuitOnLastWindowClosed(False)

class Canvas034Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.tmp.name)/'lang');self.store=Store(self.tmp.name)
  self.store.data['ui_preview']=True
  for i,p in enumerate(self.store.data['profiles']):p.update(model=['IC-7300','IC-9700','FT-991A'][i],backend='hamlib_dll' if i==2 else 'civ',enabled=True)
  self.w=MainWindow(self.store,preview=True);self.w.show();APP.processEvents();self.ws=self.w.workspaces[0]
 def tearDown(self):self.w.close();APP.processEvents();self.tmp.cleanup()
 def test_blank_canvas_rectangles_survive_resize_and_save_reload(self):
  ws=self.ws
  for d in ws.docks.values():d.hide()
  for k,x,y,sz in [('scope',0,0,cell_size(4,1)),('frequency',0,180,cell_size(2,1)),('ptt',220,540,cell_size(1,1)),('dial',440,540,cell_size(1,1)),('noise',660,540,cell_size(1,1))]:
   d=ws.docks[k];d.show();ws.move_panel(k,QPoint(x,y));ws.resize_panel(k,sz.width(),sz.height())
  APP.processEvents();before={k:d.geometry() for k,d in ws.docks.items() if not d.isHidden()}
  self.w.resize(1700,1100);APP.processEvents();self.assertEqual(before,{k:ws.docks[k].geometry() for k in before})
  self.assertIs(ws.left_canvas.childAt(QPoint(500,440)),None)
  ws.resize_panel('frequency',*cell_size(1,1).toTuple());APP.processEvents()
  self.assertEqual(ws.docks['ptt'].geometry(),before['ptt']);self.assertEqual(ws.docks['frequency'].size(),cell_size(1,1))
  self.w.save();expected=ws.snapshot();self.w.change_view('triple');self.w.change_view('single');APP.processEvents()
  self.assertEqual(self.w.workspaces[0].snapshot()['panels'],expected['panels']);self.assertEqual(self.w.workspaces[0].snapshot()['visible'],expected['visible'])
 def test_minimum_notice_only_when_attempted_and_grip_at_real_corner(self):
  ws=self.ws;d=ws.docks['scope'];d.show();d.minimum_notice=None
  with patch('psdock.panel_layout.QToolTip.showText') as notice:
   ws.resize_panel('scope',100,50,True);APP.processEvents();notice.assert_called_once();self.assertIn('2×1',notice.call_args[0][1])
   ws.resize_panel('scope',100,50,True);notice.assert_called_once()
  self.assertEqual(d.grip.x()+d.grip.width(),d.width()-1);self.assertEqual(d.grip.y()+d.grip.height(),d.height()-1)
  self.assertEqual(d.size(),cell_size(2,1))
 def test_mouse_drag_and_grip_do_not_reflow_neighbours(self):
  ws=self.ws;d=ws.docks['frequency'];old=ws.docks['band'].geometry();start=d.pos();title=d.header
  QTest.mousePress(title,Qt.LeftButton,pos=QPoint(40,15));QTest.mouseMove(title,QPoint(260,195));QTest.mouseRelease(title,Qt.LeftButton,pos=QPoint(260,195));APP.processEvents()
  self.assertNotEqual(d.pos(),start);self.assertEqual(ws.docks['band'].geometry(),old)
  grip=d.grip;origin=grip.mapToGlobal(QPoint(10,10));QTest.mousePress(grip,Qt.LeftButton,pos=QPoint(10,10))
  move=QMouseEvent(QEvent.MouseMove,QPointF(10,10),QPointF(origin+QPoint(-220,0)),Qt.NoButton,Qt.LeftButton,Qt.NoModifier);APP.sendEvent(grip,move);QTest.mouseRelease(grip,Qt.LeftButton);APP.processEvents()
  self.assertEqual(d.size(),cell_size(1,1));self.assertEqual(ws.docks['band'].geometry(),old)
 def test_all_parts_can_reach_usable_minimum_and_collapse_restores_it(self):
  ws=self.ws
  for k,d in ws.docks.items():
   ws.resize_panel(k,*cell_size(1,1).toTuple());APP.processEvents()
   self.assertLessEqual(d.width(),cell_size(2,2).width());self.assertLessEqual(d.height(),cell_size(2,4).height(),k)
   size=d.size();d.collapse();self.assertEqual(d.height(),40);d.collapse();self.assertEqual(d.size(),size)
  self.assertEqual(ws.docks['ptt'].size(),cell_size(1,1));self.assertEqual(ws.docks['levels'].size(),cell_size(1,1));self.assertEqual(ws.docks['noise'].size(),cell_size(1,1))
 def test_frequency_font_scales_badges_follow_feedback_and_no_quick_connect(self):
  ws=self.ws;d=ws.docks['frequency'];ws.resize_panel('frequency',*cell_size(2,1).toTuple());APP.processEvents();font=ws.fields['frequency'].font().pixelSize()
  ws.resize_panel('frequency',*cell_size(1,1).toTuple());APP.processEvents();self.assertLess(ws.fields['frequency'].font().pixelSize(),font)
  self.assertNotIn('quick_connect',ws.fields)
  data=self.w.preview_values(0);data['connected']=True;data['ptt']=True;ws.update_runtime();self.assertIn('#ff6262',ws.fields['tx_badge'].styleSheet());self.assertIn('#8a949e',ws.fields['rx_badge'].styleSheet())
  data['ptt']=False;ws.update_runtime();self.assertIn('#70df9b',ws.fields['rx_badge'].styleSheet())
  data['connected']=False;ws.update_runtime();self.assertIn('#8a949e',ws.fields['rx_badge'].styleSheet());self.assertIn('#8a949e',ws.fields['tx_badge'].styleSheet())
 def test_physical_controls_direct_selection_numeric_and_compact_buttons(self):
  ws=self.ws
  for k in ('scope','rx','filter','rit','vfo','levels'):self.assertEqual(ws.docks[k].findChildren(QComboBox),[])
  p=next(w for w,k in ws.fields['radio_controls'] if k=='preamp');p.buttons()[-1].click();self.assertEqual(self.w.preview_values(0)['preamp'],2)
  c=next(w for w,k in ws.fields['radio_controls'] if k=='cw_pitch');self.assertIsInstance(c,NumberControl);c.slider.setValue(750);self.assertEqual(c.label.text(),'750 Hz');self.assertEqual(self.w.preview_values(0)['cw_pitch'],750)
  self.assertLess(ws.fields['ptt'].width(),100)
  before=self.w.preview_values(0)['step'];self.ws.fields['steps'].button(1000).click();self.assertEqual(self.w.preview_values(0)['step'],1000)
  for value in (1000,2500,5000,10000,25000):
   b=next(b for b in ws.fields['scope_width'].buttons() if b.property('choiceValue')==value);b.click();self.assertEqual(ws.fields['scope'].span,value)
   self.assertLessEqual(b.geometry().bottom(),ws.fields['scope_width'].height())
 def test_selected_radio_connect_and_disconnect_are_idempotent(self):
  self.w.select_target(1)
  with patch.object(RadioSession,'connect_radio',side_effect=AssertionError('hardware leaked')):
   self.w.connect_selected.click();self.assertTrue(self.w.preview_values(1)['connected']);self.assertFalse(self.w.preview_values(0).get('connected',False))
   self.w.connect_target(1);self.assertTrue(self.w.preview_values(1)['connected']);self.w.disconnect_selected.click();self.assertFalse(self.w.preview_values(1)['connected'])
   self.w.disconnect_target(1);self.assertFalse(self.w.preview_values(1)['connected'])
 def test_history_is_a_scrollable_document_window_and_about_has_no_history(self):
  self.w.open_guide('history');h=self.w.guide_windows['history'];self.assertNotIsInstance(h,QDialog)
  self.assertEqual(h.browser.toPlainText(),'0.01 — 2026-09-29\n開発開始。');self.assertNotIn('0.34',h.browser.toPlainText())
  h.browser.setPlainText('\n'.join(str(i) for i in range(1000)));h.resize(400,250);APP.processEvents();bar=h.browser.verticalScrollBar();self.assertGreater(bar.maximum(),0);bar.setValue(bar.maximum());self.assertEqual(bar.value(),bar.maximum())
  self.assertNotIn('history_body', (ROOT/'psdock/update_ui.py').read_text(encoding='utf-8'));self.assertNotIn('0.31', (ROOT/'docs/THIRD_PARTY.md').read_text(encoding='utf-8'))
 def test_float_return_keeps_reserved_canvas_rectangle(self):
  d=self.ws.docks['scope'];rect=d.geometry();self.assertEqual(d.header.float_button.toolTip(),'別ウィンドウにする');d.setFloating(True);APP.processEvents();d.move(100,100);d.resize(600,400)
  self.assertEqual(d.header.float_button.toolTip(),'元の場所に戻す');d.setFloating(False);APP.processEvents();self.assertEqual(d.geometry(),rect)
 def test_legacy_settings_preserve_visibility_and_keep_original_dock_state(self):
  self.ws.p['layouts']['preview_single']={'state':'LEGACY','visible':['frequency','ptt'],'folded':['ptt']};self.w.build_workspace();ws=self.w.workspaces[0]
  self.assertFalse(ws.docks['frequency'].isHidden());self.assertTrue(ws.docks['band'].isHidden());self.assertTrue(ws.docks['ptt'].folded);self.assertEqual(ws.snapshot()['legacy_state'],'LEGACY')

class RadioFacts034Tests(unittest.TestCase):
 def test_every_meter_is_polled_each_cycle(self):
  s=RadioSession();s.online=True;s.config={'model':'IC-7300','backend':'civ'};asked=[]
  with patch.object(s,'request',asked.append):s.poll()
  self.assertTrue({'s_meter','pwr_raw','swr_raw','alc_raw'}.issubset(asked))
 def test_model_bands_and_optional_hardware(self):
  self.assertEqual(list(available_bands({'model':'IC-9700'})),['144','430','1200'])
  self.assertNotIn('1200',available_bands({'model':'IC-7100'}));self.assertNotIn('144',available_bands({'model':'IC-7300'}));self.assertIn('430',available_bands({'model':'FT-991A'}))
  self.assertNotIn('10000',available_bands({'model':'IC-905'}));self.assertIn('10000',available_bands({'model':'IC-905','option_10g':True}));self.assertIn('1200',available_bands({'model':'IC-9100','option_1200':True}))
  self.assertEqual(len(DATA),26)
 def test_attenuator_and_preamp_are_real_choices_not_arbitrary_db(self):
  self.assertEqual(choice_options({'model':'IC-7300','backend':'civ'},'attenuator'),[('OFF',0),('20 dB',20)])
  self.assertEqual(choice_options({'model':'FT-710','backend':'hamlib_dll'},'attenuator'),[('OFF',0),('6 dB',6),('12 dB',12),('18 dB',18)])
  self.assertEqual(choice_options({'model':'FT-891','backend':'hamlib_dll'},'preamp'),[('OFF',0),('P.AMP1',10)])
 def test_calibrated_meter_units_missing_values_and_band_power(self):
  p={'model':'IC-7300','backend':'civ','frequency':7100000};values=meter_values(p,{'s_meter':120,'swr_raw':48,'alc_raw':60,'pwr_raw':213})
  self.assertEqual(values,{'s_db':0,'swr':1.5,'alc':.5,'pwr_w':100})
  self.assertTrue(all(v is None for v in meter_values(p,{}).values()))
  self.assertEqual(max_power({'model':'IC-9700'},1295000000),10);self.assertEqual(max_power({'model':'FT-710'},7100000),100);self.assertEqual(max_power({'model':'IC-7100'},433000000),35)
 def test_swr_and_alc_threshold_boundaries(self):
  for v,color in [(1,CYAN),(1.199,CYAN),(1.2,GREEN),(1.5,YELLOW),(1.8,ORANGE),(2.1,VERMILION),(2.6,RED),(6,RED)]:self.assertEqual(swr_color(v),color)
  self.assertEqual(alc_display(0,.7)[1],BLUE);self.assertLess(alc_display(None,1)[0],.2)
  self.assertEqual(alc_display(.01)[1],GREEN);self.assertEqual(alc_display(.75)[1],ORANGE);self.assertEqual(alc_display(1)[1],RED)
 def test_civ_pitch_and_noise_levels_roundtrip_use_actual_units(self):
  s=RadioSession();s.config={'model':'IC-7300','backend':'civ'};self.assertTrue(s.supports('cw_pitch'));self.assertTrue(s.supports('nb_level'));self.assertEqual(s.encode(('set_cw_pitch',600)),b'\x14\x09'+bcd_level(128))
  s.civ_reply(b'\x14\x09'+bcd_level(128));self.assertAlmostEqual(s.state['cw_pitch'],600,delta=4)
  self.assertTrue(s.supports('attenuator'));self.assertEqual(s.encode(('set_attenuator',20)),b'\x11\x20');s.civ_reply(b'\x11\x20');self.assertEqual(s.state['attenuator'],20)

class AudioLifecycle034Tests(unittest.TestCase):
 def test_automatic_capture_tracks_explicit_ids_and_never_defaults_or_keys_tx(self):
  from psdock.audio import AudioInput
  with tempfile.TemporaryDirectory() as tmp:
   shutil.copytree(ROOT/'lang',Path(tmp)/'lang');store=Store(tmp);store.data['profiles'][0].update(audio_in_id='radio-rx',mic_device_id='desk-mic')
   with patch.object(AudioInput,'start',return_value=True) as start,patch.object(RadioSession,'set_ptt',side_effect=AssertionError('PTT leaked')):
    w=MainWindow(store);w.show();APP.processEvents();self.assertEqual(start.call_args_list[0].args,('radio-rx',0));self.assertEqual(start.call_args_list[1].args,('desk-mic',0));count=start.call_count
    w.reconcile_audio();self.assertEqual(start.call_count,count);w.store.data['profiles'][0]['audio_in_id']='new-radio';w.reconcile_audio();self.assertEqual(start.call_args.args,('new-radio',0))
    w.store.data['profiles'][0]['enabled']=False;w.reconcile_audio();self.assertEqual(start.call_args.args,('new-radio',0));w.close();APP.processEvents()
