"""Regression scenarios: operator layouts, relative tuning, IC-7300 wire feedback."""
import os
from tools.qt_test_environment import qt_test_application
import unittest,tempfile,shutil,time
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint,QPointF,QEvent,QObject,QByteArray,QTimer
from PySide6.QtGui import QMouseEvent,QWheelEvent
from PySide6.QtWidgets import QApplication,QTabBar
from PySide6.QtTest import QTest
from psdock.core import Store,ROOT,profile
from psdock.app import MainWindow,STYLE
from psdock.radio import RadioSession,CivParser,bcd_encode,bcd_decode,bcd_level
from psdock.panel_layout import cell_size,CELL_W,CELL_H
from psdock.civ7300 import bandwidths
APP=qt_test_application();APP.setQuitOnLastWindowClosed(False);APP.setStyleSheet(STYLE)
def spin(n=80):
 for _ in range(n):APP.processEvents()

class Layout035Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.tmp.name)/'lang');self.store=Store(self.tmp.name);self.store.data['ui_preview']=True
  for p in self.store.data['profiles']:p.update(model='IC-7300',enabled=True)
  self.w=MainWindow(self.store,preview=True);self.w.show();spin(3);self.ws=self.w.workspaces[0]
 def tearDown(self):self.w.close();spin(3);self.tmp.cleanup()
 def test_single_reference_and_fixed_left_no_scroll(self):
  ws=self.ws;self.assertEqual(ws.left_canvas.width(),652)
  expected={'scope':(0,0,652,172),'frequency':(0,180,432,172),'dial':(440,180,212,172),'band':(0,360,212,172),'mode':(220,360,212,172),'meter':(440,360,212,352),'rx':(0,540,212,172),'levels':(220,540,212,172)}
  for k,r in expected.items():self.assertEqual(ws.docks[k].geometry().getRect(),r,k);self.assertIs(ws.docks[k].parentWidget(),ws.left_canvas)
  before={k:ws.docks[k].geometry() for k in expected};ws.right_scroll.verticalScrollBar().setValue(360);spin(2)
  self.assertEqual(before,{k:ws.docks[k].geometry() for k in expected});self.assertFalse(ws.left_canvas.findChildren(type(ws.right_scroll)))
 def test_triple_reference_and_reset_positions(self):
  self.w.change_view('triple');spin(3)
  expected={'scope':(0,0,432,172),'frequency':(0,180,212,172),'band':(220,180,212,172),'meter':(0,360,212,352),'mode':(220,360,212,172),'dial':(220,540,212,172)}
  for ws in self.w.workspaces:
   for k,r in expected.items():self.assertEqual(ws.docks[k].geometry().getRect(),r,k)
  ws=self.w.workspaces[0];ws.move_panel('frequency',QPoint(440,900));self.w.collect();ws.p['layouts'].pop(ws.layout_key());self.w.build_workspace();spin(2)
  self.assertEqual(self.w.workspaces[0].docks['frequency'].geometry().getRect(),expected['frequency'])
 def test_scroll_indicators_only_for_real_hidden_parts_all_directions(self):
  ws=self.ws
  for d in ws.docks.values():d.hide()
  for k,pos in [('ptt',QPoint(0,0)),('noise',QPoint(2200,2000))]:
   ws.docks[k].show();ws.move_panel(k,pos)
  spin(5);area=ws.right_scroll;area.update_indicators();self.assertEqual(area.indicators.directions,{'right','down'})
  area.horizontalScrollBar().setValue(500);area.verticalScrollBar().setValue(500);spin(2);self.assertEqual(area.indicators.directions,{'left','up','right','down'})
  ws.docks['noise'].hide();area.horizontalScrollBar().setValue(0);area.verticalScrollBar().setValue(0);spin(2);self.assertEqual(area.indicators.directions,set())
 def test_move_across_seam_save_restore_and_float_return(self):
  ws=self.ws;d=ws.docks['scope'];ws.move_panel_global('scope',ws.right_canvas.mapToGlobal(QPoint(220,360)));spin(3)
  self.assertEqual(ws.regions['scope'],'right');self.assertIs(d.parentWidget(),ws.right_canvas);r=d.geometry()
  d.setFloating(True);spin(2);d.setFloating(False);self.assertEqual(d.geometry(),r);self.assertIs(d.parentWidget(),ws.right_canvas)
  self.w.save();snapshot=ws.snapshot();self.w.change_view('triple');self.w.change_view('single');spin(3)
  self.assertEqual(self.w.workspaces[0].snapshot()['panels'],snapshot['panels'])
 def test_clockwise_drag_and_all_steps_do_not_jump_on_press(self):
  ws=self.ws;dial=ws.fields['dial'];data=ws.values();data['frequency']=7100000
  for step in (1,10,100,1000,10000):
   ws.fields['steps'].button(step).click();old=data['frequency'];dial.remainder=0;dial.turn(3.6);self.assertEqual(data['frequency'],old+step);dial.turn(-3.6);self.assertEqual(data['frequency'],old)
  ws.set_step(100);old=data['frequency'];c=QPoint(dial.width()//2,dial.height()//2);radius=min(dial.width(),dial.height())//2-14
  QTest.mousePress(dial,Qt.LeftButton,pos=c+QPoint(0,-radius));self.assertEqual(data['frequency'],old)
  point=c+QPoint(radius,0);ev=QMouseEvent(QEvent.MouseMove,QPointF(point),QPointF(dial.mapToGlobal(point)),Qt.NoButton,Qt.LeftButton,Qt.NoModifier);APP.sendEvent(dial,ev);QTest.mouseRelease(dial,Qt.LeftButton,pos=point)
  clockwise=data['frequency']-old;self.assertIn(clockwise,(2400,2500))
  dial.remainder=0;dial.turn(-360);self.assertEqual(data['frequency'],old+clockwise-10000)
 def test_toolbar_buttons_only_and_independent_layouts(self):
  self.assertEqual(self.w.findChildren(QTabBar),[]);self.ws.docks['band'].hide();sessions=list(self.w.sessions)
  self.w.triple_button.click();spin(2);self.assertTrue(self.w.triple_button.isChecked());self.assertFalse(self.w.workspaces[0].docks['band'].isHidden())
  self.w.target_buttons.button(1).click();spin(2);self.assertEqual(self.w.profile_stack.currentIndex(),1);self.assertEqual(self.w.sessions,sessions)
  self.w.target_buttons.button(0).click();spin(2);self.assertTrue(self.w.workspaces[0].docks['band'].isHidden())

class IC7300Transport(QObject):
 """Fixed protocol fixtures; replies pass through framing and the real serial parser."""
 def __init__(self,s):
  super().__init__();self.s=s;self.buffer=b'';self.closed=False;self.writes=[];self.freq=50289570;self.mode=4;self.data=0;self.fil=2;self.offset=-1234;self.ptt=False
  self.registers={bytes.fromhex(k):bytes.fromhex(v) for k,v in {
   '14 01':'00 36','14 02':'02 55','14 03':'00 38','14 0a':'01 25','14 06':'00 71','14 12':'01 28','14 0e':'00 40','14 15':'00 51','14 09':'01 28',
   '16 02':'02','16 22':'01','16 40':'01','16 12':'01','16 45':'01','16 44':'00','16 47':'02','16 41':'00','16 48':'01',
   '11':'20','0f':'01','1c 01':'01','21 01':'01','21 02':'00','1a 07':'01','16 58':'01','16 42':'01','1a 03':'31','14 0d':'00 80','1b 00':'00 08 85',
   '15 02':'00 90','15 11':'00 00','15 12':'00 00','15 13':'00 00'}.items()}
 def close(self):self.closed=True
 def readAll(self):r=self.buffer;self.buffer=b'';return QByteArray(r)
 def deliver(self,payload):
  if not self.closed:self.buffer+=b'\xfe\xfe\xe0\x94'+payload+b'\xfd';self.s.read()
 def write(self,raw):
  q=bytes(raw)[4:-1];self.writes.append(q)
  if q==b'\x03':a=b'\x03'+bcd_encode(self.freq,5)
  elif q[:1]==b'\x05':self.freq=bcd_decode(q[1:]);a=b'\xfb'
  elif q==b'\x26\x00':a=q+bytes([self.mode,self.data,self.fil])
  elif q[:2]==b'\x26\x00' and len(q)==5:self.mode,self.data,self.fil=q[2:];a=b'\xfb'
  elif q==b'\x25\x01':a=q+bcd_encode(7100000,5)
  elif q==b'\x21\x00':a=q+bcd_encode(abs(self.offset),2)+bytes([self.offset<0])
  elif q[:2]==b'\x21\x00' and len(q)==5:self.offset=bcd_decode(q[2:4])*(-1 if q[4] else 1);a=b'\xfb'
  elif q==b'\x1c\x00':a=q+bytes([self.ptt])
  elif q[:2]==b'\x1c\x00':self.ptt=bool(q[2]);a=b'\xfb'
  elif q==b'\x07\xa0' or q in (b'\x07\x00',b'\x07\x01'):a=b'\xfb'
  elif q in self.registers:a=q+self.registers[q]
  else:
   prefix=next((p for p in self.registers if q.startswith(p) and len(q)>len(p)),None)
   if prefix:
    self.registers[prefix]=q[len(prefix):];a=b'\xfb'
    if prefix==b'\x1c\x01':self.ptt=q[-1]==2
   else:a=b'\xfa'
  QTimer.singleShot(0,lambda p=a:self.deliver(p));return len(raw)

class Radio035Tests(unittest.TestCase):
 def setUp(self):
  self.s=RadioSession();self.s.config=profile(0);self.s.config.update(model='IC-7300',backend='civ',allow_tx=False);self.s.parser=CivParser(0x94);self.s.connecting=True
  self.hw=IC7300Transport(self.s);self.s.transport=self.hw;self.s.begin();spin(120);self.s.poller.stop()
 def tearDown(self):self.s.abort();spin(2)
 def test_delayed_frequency_reply_still_triggers_initial_acquisition(self):
  self.s.abort();self.s.config['poll_ms']=10000;self.s.connecting=True;self.s.transport=IC7300Transport(self.s);self.s.parser=CivParser(0x94)
  hw=self.s.transport;original=hw.deliver
  def delayed(payload):
   if payload[:1]==b'\x03':QTimer.singleShot(40,lambda:original(payload))
   else:original(payload)
  hw.deliver=delayed;self.s.begin();spin(10);self.assertFalse(self.s.online);QTest.qWait(70);spin(120);self.s.poller.stop()
  self.assertEqual(self.s.state['rit_offset'],-1234);self.assertEqual(self.s.state['bandwidth'],2700)
 def test_initial_full_read_no_writes_or_tx(self):
  expected={'frequency':50289570,'mode':'RTTY','filter':2,'bandwidth':2700,'rit_offset':-1234,'xit_offset':-1234,'rit':True,'xit':False,'tuner':1,'split':True,'ip_plus':True,'tone_freq':885,'tbw':'mid','notch':'mn','other_frequency':7100000,'preamp':2,'agc':1,'ptt':False}
  for k,v in expected.items():self.assertEqual(self.s.state.get(k),v,k)
  self.assertFalse(self.s.unsupported);self.assertFalse(self.hw.ptt)
  self.assertTrue(all(q in self.hw.registers or q in (b'\x03',b'\x26\x00',b'\x21\x00',b'\x25\x01',b'\x1c\x00') for q in self.hw.writes))
 def test_controls_write_readback_actual_external_changes_and_data_mode(self):
  for key,value in [('rit_offset',-9876),('rit',False),('xit',True),('split',False),('filter',3),('bandwidth',2400),('ip_plus',False),('notch','an'),('notch_freq',60),('tone_freq',1000),('tbw','narrow'),('tuner',False)]:
   self.assertTrue(self.s.command(key,value),key);spin(50)
   actual=self.s.state.get(key);self.assertAlmostEqual(float(actual),float(value),delta=1) if isinstance(value,(float,int)) else self.assertEqual(actual,value,key)
  self.assertEqual(self.s.state['xit_offset'],-9876)
  self.assertTrue(self.s.command('rit_clear',True));spin(20);self.assertEqual(self.s.state['rit_offset'],0)
  self.s.command('mode','USB-D');spin(30);self.assertEqual(self.s.state['mode'],'USB-D');self.s.command('filter',1);spin(30);self.assertEqual(self.s.state['mode'],'USB-D')
  self.hw.offset=500;self.hw.registers[b'\x1a\x07']=b'\x01';self.hw.registers[b'\x16\x58']=b'\x00'
  for _ in range(8):self.s.poll();spin(40)
  self.assertEqual(self.s.state['rit_offset'],500);self.assertTrue(self.s.state['ip_plus']);self.assertEqual(self.s.state['tbw'],'wide');self.assertFalse(self.s.unsupported)
 def test_vfo_commands_and_true_readback_no_fabricated_ab(self):
  self.s.command('vfo','VFOB');spin(30);self.assertIn(b'\x07\x01',self.hw.writes);self.assertNotIn('vfo',self.s.state);self.assertEqual(self.s.state['other_frequency'],7100000)
  self.s.command('vfo_copy',True);spin(30);self.assertIn(b'\x07\xa0',self.hw.writes)
 def test_tune_requires_permission_and_disconnect_stops_owned_tx(self):
  self.assertFalse(self.s.command('tune',True));self.assertNotIn(b'\x1c\x01\x02',self.hw.writes)
  self.s.config['allow_tx']=True;self.assertTrue(self.s.command('tune',True));spin(30);self.assertTrue(self.s.owned_tx);self.assertTrue(self.hw.ptt)
  self.s.disconnect_radio();spin(60);self.assertIn(b'\x1c\x01\x00',self.hw.writes);self.assertFalse(self.hw.ptt);self.assertIsNone(self.s.transport)
 def test_nak_is_failure_not_physical_non_support_and_recovers(self):
  self.s.pending=('rit',None);self.s.civ_reply(b'\xfa');self.assertEqual(self.s.control_status('rit'),'control_read_failed');self.assertTrue(self.s.physical('rit'));self.assertNotIn('rit',self.s.state)
  self.s.retry_after['rit']=0;self.s.poll();spin(60)
  for _ in range(8):self.s.poll();spin(30)
  self.assertTrue(self.s.state['rit']);self.assertNotIn('rit',self.s.control_errors)
 def test_bandwidth_protocol_boundaries_and_signed_bcd(self):
  self.assertEqual(self.s.encode(('set_rit_offset',-1234)),bytes.fromhex('21 00 34 12 01'))
  self.assertEqual(self.s.encode(('set_bandwidth',2700)),bytes.fromhex('1a 03 31'))
  self.assertEqual(len(bandwidths('RTTY')),32);self.assertEqual(self.s.encode(('set_bandwidth',12000)),bytes.fromhex('1a 03 31'));self.s.state['mode']='AM';self.assertEqual(self.s.encode(('set_bandwidth',10000)),bytes.fromhex('1a 03 49'))
  self.s.state['mode']='FM'
  with self.assertRaises(ValueError):self.s.encode(('set_bandwidth',2400))

if __name__=='__main__':unittest.main()
