import os
from tools.qt_test_environment import qt_test_application
import sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication
from psdock.hamlib import parse_models,server_arguments,ModelQuery,LocalRigctld
from psdock.core import profile
from psdock.radio import RadioSession,parse_caps
from psdock.updater import version
APP=qt_test_application()

def wait_until(check,limit=3):
 end=time.monotonic()+limit
 while time.monotonic()<end:
  APP.processEvents()
  if check():return True
  time.sleep(.005)
 return bool(check())

class HamlibTests(unittest.TestCase):
 def test_model_list_and_arguments_no_guessed_ids(self):
  self.assertEqual(parse_models('Rig #  Mfg Model\n  123  Icom  IC-705  Stable\n  999  Test  Test rig\n'),[(123,'Icom  IC-705  Stable'),(999,'Test  Test rig')])
  p=profile(0);p.update(hamlib_model=123,port='COM12',stop_bits='2',dtr_state='OFF')
  a=server_arguments(p);self.assertIn('stop_bits=2,dtr_state=OFF',a);self.assertEqual(a[a.index('-P')+1],'NONE');self.assertNotIn('-c',a);self.assertNotIn('rts_state',','.join(a))
  p['hamlib_model']=0
  with self.assertRaises(ValueError):server_arguments(p)
 def test_capabilities_scaling_rejection_and_readback(self):
  s=RadioSession();s.config=profile(0);s.config['backend']='hamlib';s.online=True
  s.capabilities={'set_levels':{'AF','RFPOWER','PREAMP','AGC'},'get_levels':{'AF','RFPOWER'},'set_funcs':{'NB','MON'},'caps':{'can set ptt':'Y'},'modes':{'USB'}}
  self.assertTrue(s.supports('af'));self.assertFalse(s.supports('nr'));self.assertTrue(s.supports('ptt'))
  self.assertEqual(s.encode(('set_rf_power',25)),b'+\\set_level RFPOWER 0.25\n')
  self.assertEqual(s.encode(('set_preamp',10)),b'+\\set_level PREAMP 10\n')
  self.assertEqual(s.encode(('set_monitor',True)),b'+\\set_func MON 1\n')
  s.pending=('af',None);s.hamlib_reply(['get_level: AF','Level Value: 0.42','RPRT 0']);self.assertEqual(s.state['af'],42)
  s.pending=('set_af',60);s.hamlib_reply(['set_level: AF 0.6','RPRT -4']);self.assertFalse(s.supports('af'));self.assertNotIn('af',s.state)
  s.pending=('pwr_w',None);s.hamlib_reply(['get_level: X','RPRT -1']);self.assertNotIn('pwr_w',s.state)
  s.abort()
 def test_ptt_off_rejection_during_shutdown_is_bounded(self):
  s=RadioSession();s.config=profile(0);s.config['backend']='hamlib';s.online=True;s.closing=True;s.owned_tx=True;s.tx_requested=True;s.pending=('set_ptt',False)
  errors=[];s.error.connect(errors.append);s.hamlib_reply(['set_ptt: 0','RPRT -1']);self.assertIsNone(s.transport);self.assertFalse(s.closing);self.assertTrue(s.owned_tx);self.assertTrue(errors)
 def test_tab_separated_capability_output(self):
  self.assertEqual(parse_caps(['Can set PTT:\tY','Preamp: 10 20'])['can set ptt'],'Y')
 def test_version_series_order(self):
  self.assertLess(version('0.3'),version('0.31'));self.assertLess(version('0.31'),version('0.4'));self.assertEqual(version('0.3'),version('0.30'));self.assertGreater(version('1.0'),version('0.99'))
 @unittest.skipIf(sys.platform=='win32','POSIX executable fixture; validate installed Windows rigctld manually')
 def test_query_async_cancel_timeout_and_failed_start(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'rigctld';path.write_text('#!'+sys.executable+'\nimport sys,time\nprint(" 123 Test Radio Stable",flush=True)\ntime.sleep(0.1)\n');path.chmod(0o755)
   q=ModelQuery();results=[];errors=[];q.ready.connect(results.append);q.failed.connect(errors.append)
   q.start(str(path));self.assertEqual(results,[]);self.assertTrue(wait_until(lambda:q.process is None));self.assertEqual(results[0][0][0],123)
   q.start(str(path));q.cancel();self.assertTrue(wait_until(lambda:q.process is None));self.assertEqual(len(results),1)
   q.start(str(path));q.expired();self.assertTrue(wait_until(lambda:q.process is None));self.assertTrue(errors)
   q.start(str(path)+'-missing');self.assertTrue(wait_until(lambda:q.process is None));self.assertGreaterEqual(len(errors),2)
 @unittest.skipIf(sys.platform=='win32','POSIX executable fixture; validate installed Windows rigctld manually')
 def test_owned_process_stop_and_occupied_port_refusal(self):
  class Guard:
   allowed=True
   def __init__(self,*args):pass
   def listen(self,*args):return self.allowed
   def close(self):pass
   def deleteLater(self):pass
  with tempfile.TemporaryDirectory() as d,patch('psdock.hamlib.QTcpServer',Guard):
   path=Path(d)/'rigctld';path.write_text('#!'+sys.executable+'\nimport time\ntime.sleep(30)\n');path.chmod(0o755)
   p=profile(0);p.update(hamlib_model=123,port='COM1',rigctld_path=str(path));m=LocalRigctld();errors=[];m.failed.connect(errors.append)
   Guard.allowed=False;self.assertFalse(m.start(p));self.assertIsNone(m.process);self.assertTrue(errors)
   Guard.allowed=True
   with patch.object(m,'try_ready'):
    self.assertTrue(m.start(p));self.assertTrue(wait_until(lambda:m.process.state()==QProcess.Running));owned=m.process.processId();self.assertGreater(owned,0)
    m.stop();self.assertTrue(wait_until(lambda:m.process is None));self.assertFalse(m.starting)
   # The manager has no API that terminates an external PID or sends TCP quit.
   m.stop();self.assertIsNone(m.process)
