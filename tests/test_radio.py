import os
from tools.qt_test_environment import qt_test_application
import unittest
from PySide6.QtCore import QObject,QTimer,QByteArray
from PySide6.QtWidgets import QApplication
from psdock.radio import RadioSession,CivParser,bcd_encode,bcd_decode
from psdock.core import profile
APP=qt_test_application()
class Transport(QObject):
 def __init__(self,session,freq=7100000):super().__init__();self.session=session;self.buffer=b'';self.freq=freq;self.tx=False;self.writes=[];self.closed=False
 def readAll(self):data=self.buffer;self.buffer=b'';return QByteArray(data)
 def close(self):self.closed=True
 def reply(self,raw):self.buffer+=raw;self.session.read()
 def write(self,raw):
  self.writes.append(raw)
  if self.session.config['backend']=='civ':
   payload=raw[4:-1]
   if payload==b'\x03':answer=b'\x03'+bcd_encode(self.freq,5)
   elif payload[:1]==b'\x05':self.freq=bcd_decode(payload[1:]);answer=b'\xfb'
   elif payload==b'\x04':answer=b'\x04\x01\x01'
   elif payload==b'\x1c\x00':answer=b'\x1c\x00'+bytes([self.tx])
   elif payload[:2]==b'\x1c\x00':self.tx=bool(payload[2]);answer=b'\xfb'
   elif payload==b'\x15\x02':answer=b'\x15\x02\x01\x23'
   else:answer=b'\xfa'
   reply=b'\xfe\xfe\xe0\x94'+answer+b'\xfd'
  else:
   text=raw.decode().strip()[2:];command,*args=text.split(' ')
   if command=='get_freq':values=f'Frequency: {self.freq}\n'
   elif command=='set_freq':self.freq=int(args[0]);values=''
   elif command=='get_mode':values='Mode: USB\nPassband: 2400\n'
   elif command=='get_ptt':values=f'PTT: {int(self.tx)}\n'
   elif command=='set_ptt':self.tx=bool(int(args[0]));values=''
   elif command=='get_level':values='Level Value: -34\n'
   else:values=''
   reply=(command+':\n'+values+'RPRT 0\n').encode()
  QTimer.singleShot(0,lambda r=reply:self.reply(r) if not self.closed else None);return len(raw)
class RadioTests(unittest.TestCase):
 def connect(self,kind='civ',freq=7100000,tx=False):
  session=RadioSession();session.config=profile(0);session.config.update(backend=kind,allow_tx=tx);session.connecting=True;session.parser=CivParser(0x94);session.transport=Transport(session,freq);session.begin();self.spin();session.poller.stop();return session
 def spin(self):
  for _ in range(20):APP.processEvents()
 def test_bcd_and_parser_fragment_echo_and_wrong_radio(self):
  self.assertEqual(bcd_encode(7100000,5),bytes.fromhex('00 00 10 07 00'));self.assertEqual(bcd_decode(bytes.fromhex('00 40 07 14 00')),14074000)
  with self.assertRaises(ValueError):bcd_decode(b'\xfa')
  p=CivParser(0x94);self.assertEqual(p.feed(bytes.fromhex('fe fe 94 e0 03 fd fe fe e0 95 03 00 00 10 07 00 fd fe')),[])
  self.assertEqual(p.feed(bytes.fromhex('fe e0 94 03 00 00 10 07 00 fd')),[bytes.fromhex('03 00 00 10 07 00')])
 def test_three_independent_sessions_and_readback(self):
  sessions=[self.connect(freq=f) for f in [7100000,14074000,433000000]]
  self.assertEqual([s.state['frequency'] for s in sessions],[7100000,14074000,433000000])
  sessions[1].command('frequency',21078000);self.spin();self.assertEqual(sessions[1].state['frequency'],21078000);self.assertEqual(sessions[0].state['frequency'],7100000)
  for s in sessions:s.abort()
 def test_hamlib_frames_and_readback(self):
  s=self.connect('hamlib');self.assertTrue(s.online);s.request('mode');self.spin();self.assertEqual(s.state['mode'],'USB');s.command('frequency',14074000);self.spin();self.assertEqual(s.state['frequency'],14074000);s.abort()
 def test_ptt_permission_ownership_and_disconnect(self):
  s=self.connect(tx=False);self.assertFalse(s.set_ptt(True));self.assertFalse(s.transport.tx);s.abort()
  s=self.connect(tx=True);transport=s.transport;self.assertTrue(s.set_ptt(True));self.spin();self.assertTrue(s.state['ptt']);self.assertTrue(s.owned_tx)
  s.disconnect_radio();self.spin();self.assertIsNone(s.transport);self.assertFalse(transport.tx);self.assertFalse(s.owned_tx)
 def test_external_tx_not_claimed(self):
  s=self.connect(tx=True);s.transport.tx=True;s.request('ptt');self.spin();self.assertTrue(s.state['ptt']);self.assertFalse(s.owned_tx);self.assertFalse(s.set_ptt(True));s.disconnect_radio();self.assertIsNone(s.transport)
 def test_optional_nak_and_timeout(self):
  s=self.connect();s.request('nr');self.spin();self.assertIn('nr',s.unsupported);s.timeout();self.assertFalse(s.online);self.assertIsNone(s.transport)

 def test_hamlib_mode_names_and_civ_overflow(self):
  s=self.connect('hamlib');self.assertEqual(s.encode(('set_mode','USB-D')),b'+\\set_mode PKTUSB 0\n');s.abort()
  s=self.connect();errors=[];s.error.connect(errors.append);s.command('frequency',10240000000);self.spin();self.assertIsNone(s.target_frequency);self.assertTrue(errors);s.abort()
