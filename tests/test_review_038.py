"""PSDock review fixtures. No serial devices, audio devices or transmitters."""
import unittest,shutil,tempfile
from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt,QPoint,QEvent,QObject
from PySide6.QtTest import QTest
from tools.qt_test_environment import qt_test_application
from psdock.radio import RadioSession
from psdock.core import profile,ROOT,Store
from psdock.scope import AudioScope
from psdock.rf_scope import ScopeFrame
from psdock.app import MainWindow
APP=qt_test_application()
APP.setQuitOnLastWindowClosed(False)

class Sink(QObject):
    def __init__(self):
        super().__init__()
        self.writes=[]
    def write(self,b): self.writes.append(bytes(b))
    def close(self): pass

class SessionReview(unittest.TestCase):
    def setUp(self):
        s=self.s=RadioSession()
        s.config=profile(0)
        s.config.update(model='IC-7300',allow_tx=True)
        s.online=True
        s.state={'ptt':False,'tuner':1}
        s.transport=Sink()
    def tearDown(self):
        self.s.abort()
        APP.processEvents()
        self.s.deleteLater()
        APP.sendPostedEvents(None,QEvent.DeferredDelete)
    def test_rx_read_before_ptt_does_not_cancel_timer(self):
        s=self.s
        s.request('ptt')
        self.assertTrue(s.set_ptt(True))
        s.civ_reply(bytes.fromhex('1c0000'))
        APP.processEvents()
        self.assertTrue(s.owned_tx and s.watchdog.isActive())
        self.assertEqual(s.pending,('set_ptt',True))
    def test_earlier_tuner_reply_does_not_cancel_start(self):
        s=self.s
        s.request('tuner')
        self.assertTrue(s.command('tune',True))
        s.civ_reply(bytes.fromhex('1c0101'))
        APP.processEvents()
        self.assertTrue(s.tune_requested and s.owned_tx and s.watchdog.isActive())
    def test_stop_removes_unsent_tune(self):
        s=self.s
        s.request('s_meter')
        self.assertTrue(s.command('tune',True))
        self.assertTrue(s.set_ptt(False))
        self.assertNotIn(('set_tune',True),s.queue)
        s.civ_reply(bytes.fromhex('15020123'))
        APP.processEvents()
        self.assertEqual(s.pending,('set_ptt',False))
        self.assertFalse(s.tune_requested)
    def test_external_tx_before_dispatch_cancels_start(self):
        s=self.s
        s.request('ptt')
        s.set_ptt(True)
        s.civ_reply(bytes.fromhex('1c0001'))
        APP.processEvents()
        self.assertEqual(len(s.transport.writes),1)
        self.assertFalse(s.owned_tx)
    def test_full_queue_cannot_arm_tune(self):
        s=self.s
        s.queue.extend([('af',None)]*49)
        self.assertFalse(s.command('tune',True))
        self.assertFalse(s.owned_tx or s.tune_requested or s.watchdog.isActive())
    def test_full_queue_does_not_block_release(self):
        s=self.s
        s.request('s_meter')
        s.owned_tx=True
        s.queue.extend([('af',None)]*49)
        self.assertTrue(s.set_ptt(False))
        self.assertEqual(s.queue[0],('set_ptt',False))
    def test_scope_priority_and_coalescing(self):
        s=self.s
        s.scope_requested=True
        s.request('s_meter')
        s.queue.extend([('set_ptt',False),('ptt',None),('af',None),('swr_raw',None)])
        for n in [50000,20000]:s.set_scope_option('span',n)
        self.assertEqual(list(s.queue),[('set_ptt',False),('ptt',None),('set_scope_span',20000),('af',None),('swr_raw',None)])
        self.assertEqual(s.pending,('s_meter',None))
    def test_scope_option_passes_startup_polls(self):
        s=self.s
        s.scope_requested=True
        s.request('mode')
        s.refresh_controls()
        self.assertGreater(len(s.queue),20)
        s.set_scope_option('mode',1)
        self.assertEqual(s.pending,('mode',None))
        self.assertEqual(s.queue[0],('set_scope_mode',1))
    def test_expired_or_revoked_request_is_dropped(self):
        s=self.s
        s.request('s_meter')
        self.assertTrue(s.set_ptt(True))
        s.config['allow_tx']=False
        s.civ_reply(bytes.fromhex('15020123'))
        APP.processEvents()
        self.assertEqual(len(s.transport.writes),1)
        self.assertFalse(s.owned_tx or s.watchdog.isActive())
    def test_permissions_remain_off(self):
        s=self.s
        s.config['allow_tx']=False
        self.assertFalse(s.set_ptt(True))
        self.assertFalse(s.command('tune',True))
        self.assertFalse(s.transport.writes)

class ScopeReview(unittest.TestCase):
    def test_every_peak_survives_compression(self):
        from psdock.scope import project_rf
        for row in np.eye(475):
            self.assertEqual(project_rf(row,212).max(),1)
    def test_history_cache_is_bounded(self):
        scope=AudioScope('#aaaaaa')
        for i in range(120):
            scope.set_rf(ScopeFrame(7000000,7050000,bytes([i])*475,160))
            data,rgb=scope.rf_rows(212)
        self.assertEqual(rgb.shape,(100,212,3))
        self.assertEqual(len(scope.rf_cache),100)
        scope.set_rf(ScopeFrame(7100000,7150000,bytes([4])*475,160))
        self.assertEqual(scope.rf_rows(212)[1].shape,(1,212,3))
        scope.clear()
        self.assertFalse(scope.rf_cache)
    def test_changed_axis_cancels_drag(self):
        scope=AudioScope('#aaaaaa')
        scope.resize(400,140)
        emitted=[]
        scope.absoluteTune.connect(emitted.append)
        scope.set_rf(ScopeFrame(7000000,7050000,bytes([3])*475,160))
        QTest.mousePress(scope,Qt.LeftButton,pos=QPoint(100,50))
        scope.set_rf(ScopeFrame(7100000,7150000,bytes([3])*475,160))
        QTest.mouseRelease(scope,Qt.LeftButton,pos=QPoint(200,50))
        self.assertFalse(emitted)
        QTest.mouseClick(scope,Qt.LeftButton,pos=QPoint(200,50))
        self.assertEqual(emitted,[7125000])
    def test_permission_and_unknown_state_have_distinct_hints(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT/'lang',Path(tmp)/'lang')
            store=Store(tmp)
            p=store.data['profiles'][0]
            p['model']='IC-7300'
            w=MainWindow(store)
            try:
                s=w.sessions[0]
                s.config=dict(p)
                s.online=True
                s.state={'ptt':False,'tuner':1}
                ws=w.workspaces[0]
                ctrls={k:b for b,k in ws.fields['radio_controls']}
                ws.update_runtime()
                for name in ('ptt','tune'):
                    self.assertFalse(ctrls[name].isEnabled())
                    self.assertIn('高度な設定',ctrls[name].toolTip())
                s.config['allow_tx']=True
                s.state.pop('ptt')
                ws.update_runtime()
                self.assertIn('確認中',ctrls['ptt'].toolTip())
                s.state['ptt']=False
                ws.update_runtime()
                self.assertTrue(ctrls['ptt'].isEnabled() and ctrls['tune'].isEnabled())
            finally:
                w.close();w.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete)
