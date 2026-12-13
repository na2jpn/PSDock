"""Protocol fixtures and integration: no radio, audio device or FTDI DLL required."""
import os
from tools.qt_test_environment import qt_test_application
import unittest,shutil,tempfile,time,threading
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PySide6.QtCore import QTimer,QObject,QByteArray,QPoint,QEvent
from PySide6.QtTest import QTest
from psdock.core import ROOT,Store,profile
from psdock.radio import RadioSession,CivParser,bcd_encode
from psdock.rf_scope import CivScopeAssembler,ScopeFrame,scope_kind
from psdock.ft710_scope import parse_frame,Ft710Scope,ScopeUnavailable
from psdock.scope import AudioScope
from psdock.app import MainWindow,STYLE

APP=qt_test_application();APP.setQuitOnLastWindowClosed(False);APP.setStyleSheet(STYLE)


def pieces(model='IC-7300',mode=0,first=14000000,second=25000,receiver=0,frequency_size=5,outside=False):
    count=15 if model=='IC-7610' else 11;points=689 if count==15 else 475
    pixels=bytes((i%150)+1 for i in range(points))
    header=b'\x27\x00'+bytes([receiver,1,int(str(count),16),mode])+bcd_encode(first,frequency_size)+bcd_encode(second,frequency_size)+bytes([outside])
    result=[header]
    if outside:return result,pixels
    for seq,start in enumerate(range(0,points,50),2):result.append(b'\x27\x00'+bytes([receiver,int(str(seq),16),int(str(count),16)])+pixels[start:start+50])
    return result,pixels


def ft_frame(frequency=14200000,span=6,mode=0,tx=False):
    raw=bytearray(4096);raw[:850]=bytes(i%256 for i in range(850))
    raw[2900+64:2900+69]=bytes.fromhex(f'{frequency:010d}')
    raw[2900+32]=span;raw[2900+52]=mode;raw[2900+22]=128 if tx else 0
    raw[-4:]=bytes.fromhex('ff01ee01');return bytes(raw)


class ScopeProtocolTests(unittest.TestCase):
    def test_literal_header_and_bcd_sequence_eleven(self):
        # Published 14.000..14.350 MHz FIX header; no dial frequency involved.
        decoder=CivScopeAssembler('IC-7300')
        self.assertIsNone(decoder.feed(bytes.fromhex('2700000111010000001400000035140000')))
        for sequence in range(2,11):self.assertIsNone(decoder.feed(bytes.fromhex('270000')+bytes([int(str(sequence),16),0x11])+b'\x32'*50))
        frame=decoder.feed(bytes.fromhex('2700001111')+b'\x64'*25)
        self.assertEqual((frame.lower,frame.upper),(14000000,14350000));self.assertEqual(len(frame.values),475)
        self.assertEqual(frame.values[-25:],b'\x64'*25)

    def test_common_models_and_7610_different_shape(self):
        for model in ('IC-7300','IC-7300MK2','IC-705','IC-9700','IC-905','IC-7610'):
            with self.subTest(model=model):
                decoder=CivScopeAssembler(model);packets,pixels=pieces(model);frames=[decoder.feed(p) for p in packets]
                self.assertEqual([v for v in frames if v is not None],[ScopeFrame(13975000,14025000,pixels,200 if model=='IC-7610' else 160)])

    def test_905_six_byte_frequency_and_negative_lower_edge(self):
        decoder=CivScopeAssembler('IC-905');packets,pixels=pieces('IC-905',first=10240000000,frequency_size=6)
        for p in packets:frame=decoder.feed(p)
        self.assertEqual(frame.lower,10239975000);self.assertEqual(frame.values,pixels)
        decoder=CivScopeAssembler('IC-7300');packets,_=pieces(mode=1,first=2000,second=5000)
        packets[0]=packets[0][:10]+bytes([0xf0])+packets[0][11:]
        for p in packets:frame=decoder.feed(p)
        self.assertEqual(frame.lower,-2000)

    def test_missing_duplicate_reordered_corrupt_and_expired_frames_never_publish(self):
        good,_=pieces()
        variants=[good[:4]+good[5:],good[:4]+[good[3]]+good[4:],good[:2]+[good[3],good[2]]+good[4:],good[:-1]+[good[-1]+b'\0'],good[:2]+[good[2][:-1]+b'\xff']+good[3:]]
        for stream in variants:
            d=CivScopeAssembler('IC-7300');self.assertFalse(any(d.feed(p) is not None for p in stream))
            self.assertIsNotNone([d.feed(p) for p in good][-1])
        now=[0];d=CivScopeAssembler('IC-7300',clock=lambda:now[0]);d.feed(good[0]);now[0]=3
        self.assertFalse(any(d.feed(p) is not None for p in good[1:]))

    def test_interleaved_receiver_and_three_radio_streams_are_independent(self):
        decoders=[CivScopeAssembler('IC-7300') for _ in range(3)]
        streams=[pieces(first=f)[0] for f in (7100000,14000000,21000000)];last={}
        for packets in zip(*streams):
            for n,p in enumerate(packets):
                frame=decoders[n].feed(p)
                if frame:last[n]=frame
        self.assertEqual([last[n].lower for n in range(3)],[7075000,13975000,20975000])
        d=CivScopeAssembler('IC-7610');main,_=pieces('IC-7610');sub,_=pieces('IC-7610',receiver=1,first=7100000);frames=[]
        for p,q in zip(main,sub):
            frames.extend(v for v in (d.feed(p),d.feed(q)) if v)
        self.assertEqual([f.receiver for f in frames],[0,1])

    def test_lan_shape_and_outside_do_not_reuse_old_waveform(self):
        packets,pixels=pieces();header=packets[0][:3]+b'\x01\x01'+packets[0][5:]
        self.assertEqual(CivScopeAssembler('IC-7300').feed(header+pixels).values,pixels)
        d=CivScopeAssembler('IC-7300');outside,_=pieces(outside=True)
        self.assertTrue(d.feed(outside[0]).out_of_range)
        self.assertFalse(any(d.feed(p) is not None for p in packets[1:]))

    def test_ft710_uses_packet_frequency_and_rejects_unknown_axis_or_tx(self):
        frame=parse_frame(ft_frame());self.assertEqual((frame.lower,frame.upper),(14150000,14250000));self.assertEqual(frame.values[:3],bytes([255,254,253]))
        for raw in (ft_frame()[:-1],ft_frame(span=15),b'\xff'*4096):
            with self.assertRaises(ValueError):parse_frame(raw)
        for raw,reason in [(ft_frame(mode=1),'scope_center_required'),(ft_frame(tx=True),'scope_tx')]:
            with self.assertRaisesRegex(ScopeUnavailable,reason):parse_frame(raw)

    def test_model_selection_does_not_claim_new_yaesu_or_all_icom(self):
        self.assertEqual(scope_kind({'model':'FT-710','backend':'hamlib_dll'}),'ft710')
        for model in ('FTDX10','FTX-1 Field','FTX-1','FT-991A','FT-991','IC-7100','IC-7200'):
            self.assertEqual(scope_kind({'model':model,'backend':'hamlib_dll' if model.startswith('FT') else 'civ'}),'af')


class ScopeTransport(QObject):
    def __init__(self,session):super().__init__();self.session=session;self.writes=[];self.closed=False
    def close(self):self.closed=True
    def write(self,raw):self.writes.append(bytes(raw));return len(raw)


class ScopeSessionTests(unittest.TestCase):
    def setUp(self):
        self.s=RadioSession();self.s.config=profile(0);self.s.config.update(model='IC-7300',baud=115200)
        self.s.online=True;self.s.parser=CivParser(0x94);self.s.transport=ScopeTransport(self.s)
    def tearDown(self):self.s.abort();self.s.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete)
    def test_startup_readonly_scope_does_not_key_ptt_and_uses_optional_ack(self):
        self.s.enable_scope();t=self.s.transport
        self.assertEqual(t.writes[-1],bytes.fromhex('fefe94e0271001fd'));self.s.civ_reply(b'\xfb');APP.processEvents()
        self.assertEqual(t.writes[-1],bytes.fromhex('fefe94e0271101fd'));self.s.civ_reply(b'\xfb');APP.processEvents()
        self.assertFalse(self.s.owned_tx);self.assertFalse(self.s.set_ptt(True))
        self.assertEqual(self.s.encode(('set_scope_span',50000)),bytes.fromhex('2715000050020000'))
        self.assertFalse(self.s.set_scope_option('span',25000))
    def test_unsolicited_waveform_never_finishes_meter_request_or_restarts_deadline(self):
        self.s.enable_scope();self.s.civ_reply(b'\xfb');APP.processEvents();self.s.civ_reply(b'\xfb');APP.processEvents()
        self.s.request('s_meter');pending=self.s.pending;timer=self.s.deadline.remainingTime()
        packets,_=pieces()
        for p in packets:self.s.civ_reply(p)
        self.assertEqual(self.s.pending,pending);self.assertLessEqual(self.s.deadline.remainingTime(),timer)
        received=[];self.s.scopeFrame.connect(received.append);self.s.flush_scope();self.assertEqual(len(received),1)
        self.s.civ_reply(bytes.fromhex('15020123'));self.assertIsNone(self.s.pending);self.assertEqual(self.s.state['s_meter'],123)
    def test_scope_nak_or_timeout_does_not_disconnect_control(self):
        for nak in (True,False):
            self.s.enable_scope()
            if nak:self.s.civ_reply(b'\xfa')
            else:self.s.timeout()
            self.assertTrue(self.s.online);self.assertIsNotNone(self.s.transport);self.assertEqual(self.s.scope_state,'scope_failed')
            self.s.request('frequency');self.s.civ_reply(b'\x03'+bcd_encode(7100000,5));APP.processEvents()
            self.assertEqual(self.s.state['frequency'],7100000)
    def test_stale_disconnect_and_test_only_clear_scope(self):
        self.s.enable_scope();self.s.civ_reply(b'\xfb');APP.processEvents();self.s.civ_reply(b'\xfb');APP.processEvents()
        for p in pieces()[0]:self.s.civ_reply(p)
        self.s.flush_scope();self.s.scope_last=time.monotonic()-3;received=[];self.s.scopeFrame.connect(received.append);self.s.flush_scope()
        self.assertEqual(received,[None]);self.assertEqual(self.s.scope_state,'scope_stale')
        self.s.disconnect_radio();self.assertEqual(self.s.pending,('set_scope_output',False));self.s.civ_reply(b'\xfb')
        self.assertIsNone(self.s.transport);self.assertFalse(self.s.scope_timer.isActive())
        self.s.online=True;self.s.config['_test_only']=True;self.s.enable_scope();self.assertFalse(self.s.scope_requested)
    def test_rejected_scope_option_stops_owned_output_and_905_tunes_above_10ghz(self):
        self.s.enable_scope();self.s.civ_reply(b'\xfb');APP.processEvents();self.s.civ_reply(b'\xfb');APP.processEvents()
        self.assertTrue(self.s.scope_output_enabled);self.s.set_scope_option('mode',1);self.s.civ_reply(b'\xfa');APP.processEvents()
        self.assertEqual(self.s.pending,('set_scope_output',False));self.s.civ_reply(b'\xfb');self.assertFalse(self.s.scope_output_enabled)
        self.assertTrue(self.s.online);self.s.config['model']='IC-905'
        self.assertEqual(self.s.encode(('set_frequency',10240000000)),bytes.fromhex('05000000400201'))


class FakeFtdi:
    inventories=['SERIAL-A'];opens=[];closes=0;fail=False
    def __init__(self,path):pass
    def inventory(self):return list(self.inventories)
    def open(self,serial):self.opens.append(serial)
    def read(self,size):
        if self.fail:raise OSError('unplugged')
        return ft_frame() if size==4096 else b'\xff'
    def close(self):type(self).closes+=1


class Ft710WorkerTests(unittest.TestCase):
    def setUp(self):FakeFtdi.inventories=['SERIAL-A'];FakeFtdi.opens=[];FakeFtdi.closes=0;FakeFtdi.fail=False;self.workers=[]
    def tearDown(self):
        for w in self.workers:w.stop();self.assertTrue(w.wait(1500));w.deleteLater()
        APP.sendPostedEvents(None,QEvent.DeferredDelete);APP.processEvents()
    def worker(self,**config):
        w=Ft710Scope(config,device_factory=FakeFtdi);self.workers.append(w);return w
    def test_real_frames_are_throttled_and_worker_closes_on_stop(self):
        w=self.worker();frames=[];w.frameReady.connect(frames.append);w.start();QTest.qWait(260);w.stop();self.assertTrue(w.wait(1500));APP.processEvents()
        self.assertGreaterEqual(len(frames),1);self.assertLessEqual(len(frames),4);self.assertEqual(FakeFtdi.opens,['SERIAL-A']);self.assertEqual(FakeFtdi.closes,1)
    def test_ambiguous_or_multi_profile_device_is_never_opened(self):
        for config in ({'_ft710_count':2},{'scope_device_serial':'WRONG'}):
            w=self.worker(**config);w.start();self.assertTrue(w.wait(1500));self.assertEqual(FakeFtdi.opens,[])
    def test_inventory_does_not_open_hardware_and_retains_explicit_serials(self):
        FakeFtdi.inventories=['SERIAL-A','SERIAL-B'];w=self.worker(_inventory_only=True);found=[];w.inventoryReady.connect(found.append)
        w.start();self.assertTrue(w.wait(1500));APP.processEvents();self.assertEqual(found,[['SERIAL-A','SERIAL-B']]);self.assertEqual(FakeFtdi.opens,[])
    def test_bundled_dlls_and_notices_verify_and_modified_file_is_rejected(self):
        from tools.verify_scope import verify_ftdi
        verify_ftdi(ROOT/'runtime/ftdi')
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(ROOT/'runtime/ftdi',Path(d)/'ftdi');(Path(d)/'ftdi/ftd2xx.dll').write_bytes(b'wrong DLL')
            with self.assertRaises(ValueError):verify_ftdi(Path(d)/'ftdi')
    def test_two_profiles_cannot_claim_same_device_and_unplug_releases(self):
        a=self.worker(scope_device_serial='SERIAL-A');a.start();QTest.qWait(60)
        b=self.worker(scope_device_serial='SERIAL-A');b.start();self.assertTrue(b.wait(1500));self.assertEqual(b.detail,'scope_device_busy')
        FakeFtdi.fail=True;self.assertTrue(a.wait(1500));self.assertIn('unplugged',a.detail)
        FakeFtdi.fail=False;c=self.worker();c.start();QTest.qWait(50);c.stop();self.assertTrue(c.wait(1500))


class ScopeWindowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.tmp.name)/'lang')
        self.store=Store(self.tmp.name);self.store.data['profiles'][0].update(model='IC-7300',enabled=True)
        self.w=MainWindow(self.store);self.w.show();APP.processEvents();self.ws=self.w.workspaces[0]
    def tearDown(self):
        for s in self.w.sessions:s.abort()
        self.w.close();self.w.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete);APP.processEvents();self.tmp.cleanup()
    def test_rf_survives_audio_stop_and_af_selection_replaces_data(self):
        s=self.w.sessions[0];s.online=True;s.config=dict(self.store.data['profiles'][0]);frame=ScopeFrame(7000000,7200000,bytes([50]*475),160)
        self.w.rf_scope_changed(0,frame);scope=self.ws.fields['scope'];self.assertTrue(scope.rf)
        self.w.audio_status(0,'audio_stopped');self.assertTrue(scope.rf);self.assertEqual(scope.span,200000)
        self.w.audio_states[0]='audio_running';self.w.spectrum_changed(0,np.linspace(0,24000,1025),np.full(1025,-30.),48000)
        self.assertTrue(scope.rf);self.w.select_scope_source(0,'af');self.assertFalse(scope.rf);self.assertEqual(scope.source_label,'AF')
    def test_history_resets_on_source_or_frequency_bounds_change_and_is_bounded(self):
        scope=AudioScope('#aadddd');frame=ScopeFrame(7000000,7100000,bytes([50]*475),160)
        for _ in range(120):scope.set_rf(frame)
        self.assertEqual(len(scope.history),100);self.assertEqual(tuple(scope.mapped()[[0,-1]]),(7000000,7100000))
        scope.set_rf(ScopeFrame(7100000,7200000,bytes([50]*475),160));self.assertEqual(len(scope.history),1)
        scope.set_data(np.arange(10),np.full(10,-20),48000);self.assertEqual(len(scope.history),1);self.assertFalse(scope.rf)
        scope.set_rf(ScopeFrame(7100000,7200000,b'',160,out_of_range=True));self.assertFalse(scope.history);self.assertIsNone(scope.levels)
        scope.deleteLater()
    def test_scope_controls_fit_single_and_triple_and_labels_indicate_actual_source(self):
        for view in ('single','triple'):
            self.w.change_view(view);APP.processEvents();ws=self.w.workspaces[0];bar=ws.fields['scope_width']
            self.assertEqual(ws.docks['scope'].height(),172)
            for button in bar.findChildren(__import__('PySide6.QtWidgets',fromlist=['QPushButton']).QPushButton):
                if not button.isHidden():self.assertTrue(bar.rect().contains(button.geometry()),button.text())
        self.w.sessions[0].online=True;self.w.sessions[0].config=dict(self.store.data['profiles'][0])
        frame=ScopeFrame(7000000,7200000,bytes([50]*475),160,mode=1)
        self.w.rf_scope_changed(0,frame);bar=self.w.workspaces[0].fields['scope_width'];APP.processEvents()
        self.assertTrue(all(not b.isEnabled() for b in bar.buttons() if not b.isHidden()))
        self.assertTrue(all(b.isEnabled() for b in bar.follows.buttons()))
    def test_rf_click_tunes_using_reported_bounds_and_source_preference_survives_save(self):
        s=self.w.sessions[0];s.online=True;s.config=dict(self.store.data['profiles'][0]);self.w.rf_scope_changed(0,ScopeFrame(8000000,8200000,bytes([50]*475),160))
        scope=self.ws.fields['scope']
        with patch.object(s,'command',return_value=True) as command:
            QTest.mouseClick(scope,__import__('PySide6.QtCore',fromlist=['Qt']).Qt.LeftButton,pos=scope.rect().center())
            self.assertEqual(command.call_args.args[0],'frequency');self.assertLess(abs(command.call_args.args[1]-8100000),1000)
        self.w.select_scope_source(0,'af');self.w.save();self.assertEqual(Store(self.tmp.name).data['profiles'][0]['scope_source'],'af')
    def test_connection_colour_and_left_bounds_right_scroll(self):
        button=self.w.target_buttons.button(0);self.assertIn('#efb46c',button.styleSheet())
        self.w.sessions[0].online=True;self.w.update_target_buttons();self.assertIn('#75e2db',button.styleSheet())
        ws=self.ws;dock=ws.docks['frequency'];ws.move_panel('frequency',QPoint(9999,9999))
        self.assertTrue(ws.left_canvas.rect().contains(dock.geometry()))
        before=dock.geometry();ws.resize_panel('frequency',9000,9000);self.assertTrue(ws.left_canvas.rect().contains(dock.geometry()))
        self.w.resize(782,1);APP.processEvents();self.assertGreaterEqual(ws.left_canvas.height(),712)
        for key,d in ws.docks.items():
            if ws.regions[key]=='left' and not d.isHidden():self.assertTrue(ws.left_canvas.rect().contains(d.geometry()),key)
        ws.move_panel_global('frequency',ws.right_canvas.mapToGlobal(QPoint(2200,2200)));self.assertEqual(ws.regions['frequency'],'right');APP.processEvents()
        self.assertGreater(ws.right_scroll.verticalScrollBar().maximum(),0)
    def test_ft710_settings_inventory_selects_exact_serial_without_opening_device(self):
        self.store.data['profiles'][0].update(model='FT-710',backend='hamlib_dll')
        self.w.open_settings();dialog=self.w.settings;row=dialog.rows[0]
        from PySide6.QtWidgets import QPushButton
        scan=next(b for b in row['_ftdi_group'].findChildren(QPushButton) if b.text()==self.w.t('scope_devices_scan'))
        FakeFtdi.inventories=['SERIAL-A'];FakeFtdi.opens=[]
        reader=Ft710Scope
        with patch('psdock.ft710_scope.Ft710Scope',lambda config,parent:reader(config,parent,device_factory=FakeFtdi)):
            scan.click();QTest.qWait(80);APP.processEvents()
        self.assertEqual(dialog.capture()[0]['scope_device_serial'],'SERIAL-A');self.assertFalse(FakeFtdi.opens);self.assertFalse(self.w.ft_scope_workers)


if __name__=='__main__':unittest.main()
