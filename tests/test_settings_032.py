import os
from tools.qt_test_environment import qt_test_application
import json,shutil,tempfile,time,unittest,tarfile,re
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication,QLabel,QGroupBox
from psdock.core import ROOT,Store,THEMES
from psdock.app import MainWindow,STYLE
from psdock.settings_ui import endpoint
from psdock.radio import RadioSession,MODEL_ADDRESSES
from psdock.hamlib_dll import MODELS,FUNCTIONS,library_path
from tools.verify_hamlib import verify

APP=qt_test_application()
APP.setStyleSheet(STYLE)

class Settings032Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.tmp.name)/'lang')
        self.store=Store(self.tmp.name);self.w=MainWindow(self.store);self.w.show();APP.processEvents()
    def tearDown(self):
        self.w.close()
        end=time.monotonic()+2
        while self.w.isVisible() and time.monotonic()<end:APP.processEvents();time.sleep(.005)
        APP.processEvents();self.tmp.cleanup()
    def test_psrtty_profile_and_six_inner_tabs_with_grouped_help(self):
        self.w.open_settings();d=self.w.settings
        self.assertEqual(d.tabs.count(),3)
        labels=['基本設定','無線機','音声入力・マイク','音声出力・スピーカー','外部接続','高度な設定']
        for tabs in d.inner_tabs:self.assertEqual([tabs.tabText(i) for i in range(tabs.count())],labels)
        self.assertGreaterEqual(len(d.findChildren(QGroupBox)),24)
        r=d.rows[0];r['model'].setCurrentText('IC-7100');self.assertEqual(r['address'].text(),'88')
        r['model'].setCurrentText('FT-891');self.assertEqual(r['backend'].currentData(),'hamlib_dll')
        self.assertIn('別接続',r['_model_note'].text());self.assertFalse(r['rigctld_path'].isEnabled())
        self.assertEqual(d.capture()[0]['hamlib_model'],1036)
        self.assertFalse(r['_connect'].isEnabled());d.reject()
    def test_missing_serial_and_four_audio_endpoints_keep_stable_ids(self):
        p=self.store.data['profiles'][0]
        p.update(port='COM89',audio_in='Radio RX',audio_in_id='rx',audio_out='Radio TX',audio_out_id='tx',
                 mic_device='Desk mic',mic_device_id='mic',speaker_device='Desk speaker',speaker_device_id='speaker')
        with patch('psdock.settings_ui.devices',return_value=[]),patch('psdock.settings_ui.serial_inventory',return_value=[]):self.w.open_settings()
        d=self.w.settings;r=d.rows[0];self.assertIn('未検出',r['port'].currentText());self.assertEqual(r['port'].currentData(),'COM89')
        for key,identity in [('audio_in','rx'),('audio_out','tx'),('mic_device','mic'),('speaker_device','speaker')]:
            self.assertEqual(r[key].currentData(),identity);self.assertIn('未検出',r[key].currentText())
        d.commit();saved=Store(self.tmp.name).data['profiles'][0]
        self.assertEqual(saved['port'],'COM89')
        self.assertEqual([saved[k+'_id'] for k in ('audio_in','audio_out','mic_device','speaker_device')],['rx','tx','mic','speaker'])
    def test_cancel_discards_every_setting_without_save_or_connection(self):
        before=deepcopy(self.store.data);self.w.open_settings();d=self.w.settings
        d.rows[0]['model'].setCurrentText('FTDX10');d.rows[0]['name'].setText('Discard me');d.rows[0]['allow_tx'].setChecked(True)
        with patch.object(self.w,'connect_radio') as connect,patch.object(self.store,'save') as save:
            d.reject();connect.assert_not_called();save.assert_not_called()
        self.assertEqual(self.store.data,before)
    def test_receive_only_test_then_save_and_connect_and_invalidation(self):
        self.store.data['profiles'][0].update(model='IC-7300',port='COM9',allow_tx=True)
        self.w.open_settings();d=self.w.settings;r=d.rows[0];configs=[]
        def receive(session,config):
            configs.append(config);session.changed.emit({'frequency':14074000});session.status.emit('online')
        other=self.w.sessions[1];other.config=dict(self.store.data['profiles'][1],backend='hamlib_dll',port='COM8')
        with patch.object(other,'transport',object()),patch.object(other,'workers',[object()]),patch.object(RadioSession,'connect_radio',receive):d.test_connection(0)
        APP.processEvents();self.assertTrue(r['_connect'].isEnabled());self.assertFalse(configs[0]['allow_tx']);self.assertTrue(configs[0]['_test_only'])
        r['address'].setText('95');self.assertFalse(r['_connect'].isEnabled())
        r['address'].setText('94')
        with patch.object(RadioSession,'connect_radio',receive):d.test_connection(0)
        APP.processEvents()
        with patch.object(self.w,'connect_radio') as connect:
            d.commit(connect_index=0);APP.processEvents();connect.assert_called_once_with(0)
        self.assertTrue(Store(self.tmp.name).data['profiles'][0]['allow_tx'])
    def test_same_serial_rejected_across_dll_and_civ_and_hamlib_auto_rejected(self):
        self.w.open_settings();d=self.w.settings
        d.rows[0]['model'].setCurrentText('IC-7300');d.rows[0]['port'].setCurrentText('COM4')
        d.rows[1]['enabled'].setChecked(True);d.rows[1]['model'].setCurrentText('FT-891');d.rows[1]['port'].setCurrentText('COM4')
        with self.assertRaises(ValueError):d.validate(d.capture())
        d.rows[1]['port'].setCurrentText('AUTO')
        with self.assertRaisesRegex(ValueError,'AUTO'):d.validate(d.capture(),1)
        self.assertEqual(endpoint({'backend':'hamlib','rigctld_mode':'external','rigctld_host':'localhost','rigctld_port':4532}),('tcp','127.0.0.1',4532))
    def test_part_names_use_theme_accent_without_horizontal_heading_rules(self):
        ws=self.w.workspaces[0];title=ws.docks['frequency'].titleBarWidget();label=title.findChild(QLabel,'part_name_frequency')
        self.assertEqual(label.palette().color(QPalette.WindowText).name(),THEMES[ws.p['theme']][1])
        self.assertIn('border-top:0',title.styleSheet());self.assertIn('border-bottom:0',title.styleSheet())
        self.assertGreaterEqual(title.minimumHeight(),38)
    @unittest.skipIf(os.name=='nt','Linux failure-path check; Windows DLL opens a real COM port')
    def test_dll_startup_error_reaps_worker_and_keeps_ui_responsive(self):
        p=dict(self.store.data['profiles'][0],model='FT-891',backend='hamlib_dll',port='COM99')
        session=self.w.sessions[0];errors=[];session.error.connect(errors.append);session.connect_radio(p)
        ticks=[];timer=QTimer();timer.setInterval(5);timer.timeout.connect(lambda:ticks.append(1));timer.start()
        end=time.monotonic()+3
        while session.workers and time.monotonic()<end:APP.processEvents();time.sleep(.005)
        timer.stop();self.assertTrue(errors);self.assertTrue(ticks);self.assertFalse(session.workers);self.assertIsNone(session.transport)
        self.assertFalse(session.owned_tx)

class Bundle032Tests(unittest.TestCase):
    def test_unconfigured_031_hamlib_migrates_but_explicit_tcp_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(tmp)
            store.data['profiles'][0].update(model='FT-891',backend='hamlib')
            store.data['profiles'][1].update(model='FTDX10',backend='hamlib',hamlib_model=1042,rigctld_host='192.0.2.10')
            store.save();loaded=Store(tmp).data['profiles']
            self.assertEqual(loaded[0]['backend'],'hamlib_dll');self.assertEqual(loaded[0]['hamlib_model'],1036)
            self.assertEqual(loaded[1]['backend'],'hamlib');self.assertEqual(loaded[1]['rigctld_host'],'192.0.2.10')
    def test_auto_civ_without_ports_fails_without_open_or_transmit(self):
        from psdock.core import profile
        p=profile(0);p.update(model='IC-7300',port='AUTO',baud='AUTO');s=RadioSession();errors=[];s.error.connect(errors.append)
        with patch('psdock.radio.serial_inventory',return_value=[]):s.connect_radio(p)
        self.assertTrue(errors);self.assertIsNone(s.transport);self.assertFalse(s.tx_requested)
    def test_bundle_hashes_and_pinned_header_model_and_function_ids(self):
        verify()
        with tarfile.open(ROOT/'runtime/hamlib/hamlib-4.7.2.tar.gz') as source:
            models=source.extractfile('hamlib-4.7.2/include/hamlib/riglist.h').read().decode()
            header=source.extractfile('hamlib-4.7.2/include/hamlib/rig.h').read().decode()
        names={'FT-891':'FT891','FT-710':'FT710','FT-991':'FT991','FTX-1 Field':'FTX1','TS-590SG':'TS590SG','TS-890S':'TS890S','TS-990S':'TS990S'}
        for name,symbol in names.items():
            family,number=re.search(r'#define RIG_MODEL_'+symbol+r' RIG_MAKE_MODEL\(RIG_(\w+), (\d+)\)',models).groups()
            family_id=int(re.search(r'#define RIG_'+family+r' (\d+)',models)[1]);self.assertEqual(MODELS[name],family_id*1000+int(number))
        enum=header.split('enum rig_function_e {',1)[1].split('};',1)[0]
        entries=re.findall(r'RIG_FUNCTION_(\w+)',enum)
        for name,value in FUNCTIONS.items():self.assertEqual(entries.index(name.upper()),value)
    def test_worker_frozen_path_resolves_same_replaceable_dll(self):
        with patch('sys.frozen',True,create=True),patch('sys.executable','/app/runtime/hamlib-worker.exe'),patch('psdock.core.ROOT',Path('/app/runtime')):
            self.assertEqual(library_path(),Path('/app/runtime/hamlib/libhamlib-4.dll'))
    def test_release_packaging_preserves_user_data_and_excludes_it_from_zip(self):
        from tools import build
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('lang','docs','assets'):(root/name).mkdir()
            shutil.copy2(ROOT/'LICENSE',root/'LICENSE')
            shutil.copytree(ROOT/'assets/fonts',root/'assets/fonts')
            shutil.copytree(ROOT/'runtime/hamlib',root/'runtime/hamlib',copy_function=shutil.copy2)
            shutil.copytree(ROOT/'runtime/ftdi',root/'runtime/ftdi',copy_function=shutil.copy2)
            user=root/'release/PSDock/config/settings.json';user.parent.mkdir(parents=True);user.write_text('USER SETTINGS')
            def fake_build(args,**kwargs):
                name=args[args.index('--name')+1];destination=Path(args[args.index('--distpath')+1])
                if name=='PSDock':destination=destination/'PSDock'
                destination.mkdir(parents=True,exist_ok=True);(destination/(name+'.exe')).write_bytes(b'BUILD FIXTURE')
            with patch.object(build,'ROOT',root),patch.object(build.sys,'platform','win32'),patch.object(build.subprocess,'run',fake_build),patch.object(build,'collect_licenses'):
                build.main()
            self.assertEqual(user.read_text(),'USER SETTINGS')
            self.assertTrue((root/'release/PSDock/runtime/hamlib/libhamlib-4.dll').is_file())
            from psdock import VERSION
            archive=root/f'release/PSDock_{VERSION}_WINDOWS.zip';self.assertTrue(archive.is_file())
            with zipfile.ZipFile(archive) as z:
                self.assertFalse(any('/config/' in name for name in z.namelist()))
                self.assertEqual(z.read('PSDock/docs/LICENSE.txt'),(ROOT/'LICENSE').read_bytes())
                self.assertIn('PSDock/runtime/hamlib-worker.exe',z.namelist());self.assertIsNone(z.testzip())
                for name in ('NotoSansJP-Regular.otf','NotoSansJP-Bold.otf','OFL.txt','NOTICE.txt','manifest.json'):
                    self.assertEqual(z.read('PSDock/assets/fonts/'+name),(ROOT/'assets/fonts'/name).read_bytes())
                for name in ('LibFT4222-64.dll','ftd2xx.dll','LibFT4222.h','ftd2xx.h','python-ft4222-LICENSE.txt','bundle.json'):
                    self.assertEqual(z.read('PSDock/runtime/ftdi/'+name),(ROOT/'runtime/ftdi'/name).read_bytes())
