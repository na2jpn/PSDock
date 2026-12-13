"""Exercise real Qt dialog/thread signals, not just updater utility functions."""
import os
from tools.qt_test_environment import qt_test_application
import hashlib,json,shutil,tempfile,time,unittest,zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QMainWindow,QDialog
from psdock import VERSION
from psdock.core import ROOT,Store,profile
from psdock.app import MainWindow,STYLE
from psdock.update_ui import UpdateDialog
from psdock import updater

APP=qt_test_application()
APP.setStyleSheet(STYLE)

def release(folder,version=None,files=None):
    version=version or '0.'+str(int(VERSION.split('.')[1])+1)
    files=files or {'PSDock.exe':b'NEW APP','runtime/updater.exe':b'NEW HELPER','lang/ja.json':b'{}'}
    manifest=dict(product='PSDock',version=version,kind='windows-full',schema=1,
                  files=[dict(path=n,sha256=hashlib.sha256(v).hexdigest()) for n,v in files.items()])
    archive=Path(folder)/'PSDock_WINDOWS.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for name,value in files.items():z.writestr('PSDock/'+name,value)
        z.writestr('PSDock/meta/release.json',json.dumps(manifest))
    return archive,manifest

def spin_until(condition,seconds=3):
    deadline=time.monotonic()+seconds
    while not condition() and time.monotonic()<deadline:APP.processEvents();time.sleep(.002)
    APP.processEvents()
    if not condition():raise AssertionError('Qt operation did not finish')

class Parent(QMainWindow):
    def __init__(self):
        super().__init__();self.store=SimpleNamespace(data={'language':'ja'});self.t=lambda key:key;self.saves=0;self.handoffs=0;self.launch=None;self.refuse=False
    def save(self):self.saves+=1;return True
    def close_for_update(self,launch,failed):
        self.handoffs+=1
        if self.refuse:failed('終了処理を完了できません');return True
        self.launch=launch;launch();self.close();return True

class DialogUpdate033Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.parent=Parent();self.d=UpdateDialog(self.parent)
        self.root_patch=patch('psdock.update_ui.ROOT',self.root);self.root_patch.start()
    def tearDown(self):
        if self.d.worker:self.d.reject();spin_until(lambda:self.d.worker is None)
        self.d.handoff_pending=False;self.d.reject();self.parent.close();self.root_patch.stop();APP.processEvents();self.tmp.cleanup()
    def select(self,archive):
        with patch('psdock.update_ui.QFileDialog.getOpenFileName',return_value=(str(archive),'')):self.d.choose.click()
    def test_select_and_cancel_does_not_validate_save_or_launch(self):
        archive,_=release(self.root)
        with patch('psdock.update_ui.stage_zip',side_effect=AssertionError('ZIP read before OK')):
            self.select(archive);self.assertIsNone(self.d.worker);self.assertEqual(self.parent.saves,0)
            self.assertTrue(self.d.go.isEnabled());self.assertEqual(self.d.path_label.text(),archive.name);self.d.cancel.click()
        self.assertEqual(self.parent.handoffs,0)
    def test_modal_select_ok_validates_and_automatically_launches_once(self):
        archive,_=release(self.root);finished=[];self.d.finished.connect(finished.append)
        # Real users open the modal updater from an already visible main window.
        self.parent.show();self.d.show();APP.processEvents()
        errors=[]
        def choose_ok():self.select(archive);self.d.go.click();self.d.go.click()
        with patch('sys.frozen',True,create=True),patch('psdock.update_ui.subprocess.Popen') as launch,patch('sys.excepthook',lambda *args:errors.append(args)):
            QTimer.singleShot(0,choose_ok);safety=QTimer();safety.setSingleShot(True);safety.timeout.connect(self.d.reject)
            self.d.finished.connect(safety.stop);safety.start(15000)
            result=self.d.exec();safety.stop()
        self.assertEqual(result,QDialog.Accepted,repr((self.d.status.text(),self.d.failure,errors,self.d.manifest)));self.assertEqual(finished,[QDialog.Accepted]);self.assertFalse(errors)
        self.assertEqual(self.parent.handoffs,1);self.assertEqual(launch.call_count,1);self.assertIsNone(self.d.worker)
        args,kwargs=launch.call_args;self.assertEqual(Path(args[0][0]).read_bytes(),b'NEW HELPER')
        self.assertEqual(kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'],'1')
        job=json.loads(Path(args[0][1]).read_text());self.assertEqual(Path(job['root']),self.root)
        self.assertTrue((Path(job['stage'])/'PSDock.exe').exists());self.assertTrue(self.d.handed_off)
        # Real helper owns the payload after handoff; the test removes its fixture.
        shutil.rmtree(self.d.work)
    def test_wrong_zip_reports_japanese_error_and_buttons_recover(self):
        archive=self.root/'SOURCE.zip'
        with zipfile.ZipFile(archive,'w') as z:z.writestr('main.py','SOURCE')
        self.select(archive);self.d.go.click();spin_until(lambda:self.d.worker is None)
        self.assertIn('Windows配布ZIP',self.d.status.text());self.assertTrue(self.d.choose.isEnabled());self.assertTrue(self.d.cancel.isEnabled())
        self.assertEqual(self.parent.handoffs,0);self.assertIsNone(self.d.work)
    def test_source_mode_validates_without_helper_or_parent_shutdown(self):
        archive,_=release(self.root);self.select(archive);self.d.go.click();spin_until(lambda:self.d.worker is None)
        self.assertIn('検証が完了',self.d.status.text());self.assertEqual(self.parent.handoffs,0)
        self.assertEqual(self.d.progress_bar.value(),100);self.assertTrue(self.d.cancel.isEnabled());self.assertIsNone(self.d.work)
    def test_cancel_running_worker_is_cooperative_and_does_not_apply(self):
        archive,_=release(self.root);self.select(archive);completed=[];self.d.finished.connect(completed.append)
        def slow(*args,**kwargs):
            while not kwargs['cancelled']():time.sleep(.002)
            raise updater.UpdateCancelled()
        with patch('psdock.update_ui.stage_zip',slow):
            self.d.go.click();self.assertIsNotNone(self.d.worker);self.d.cancel.click();spin_until(lambda:self.d.worker is None)
        self.assertEqual(completed,[QDialog.Rejected]);self.assertEqual(self.parent.handoffs,0);self.assertIsNone(self.d.work)
    def test_parent_refuses_shutdown_without_starting_helper(self):
        archive,_=release(self.root);self.parent.refuse=True;self.select(archive)
        with patch('sys.frozen',True,create=True),patch('psdock.update_ui.subprocess.Popen') as launch:
            self.d.go.click();spin_until(lambda:self.d.worker is None);launch.assert_not_called()
        self.assertIn('終了処理を完了できません',self.d.status.text());self.assertTrue(self.d.cancel.isEnabled());self.assertIsNone(self.d.work)

class UpdateTransaction033Tests(unittest.TestCase):
    def test_cancellable_byte_progress_and_partial_stage_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);archive,_=release(root,files={'PSDock.exe':b'x'*(3*1024*1024),'runtime/updater.exe':b'helper'})
            events=[]
            def progress(value):events.append(value)
            def cancel():return any(e['phase']=='prepare' and e['done']>=1024*1024 for e in events)
            with self.assertRaises(updater.UpdateCancelled):updater.stage_zip(archive,VERSION,root/'stage',root,progress,cancel)
            self.assertFalse((root/'stage').exists());self.assertTrue(any(0<e['done']<e['total'] for e in events))
            existing=root/'existing';existing.mkdir();(existing/'keep').write_text('keep')
            with self.assertRaises(FileExistsError):updater.stage_zip(archive,VERSION,existing,root)
            self.assertEqual((existing/'keep').read_text(),'keep')
    def test_bad_payload_never_becomes_ready_or_leaves_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);archive,manifest=release(root)
            manifest['files'][0]['sha256']='0'*64
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('PSDock/PSDock.exe',b'bad');z.writestr('PSDock/runtime/updater.exe',b'NEW HELPER');z.writestr('PSDock/lang/ja.json',b'{}');z.writestr('PSDock/meta/release.json',json.dumps(manifest))
            with self.assertRaises(updater.UpdateError) as error:updater.stage_zip(archive,VERSION,root/'stage',root)
            self.assertEqual(error.exception.code,'hash');self.assertFalse((root/'stage').exists())
    def test_same_version_repair_and_identical_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);archive,_=release(root,version=VERSION);installed=root/'installed';installed.mkdir()
            updater.stage_zip(archive,VERSION,root/'stage',installed);updater.apply(installed,root/'stage',root/'backup')
            with self.assertRaises(updater.UpdateError) as error:updater.stage_zip(archive,VERSION,root/'again',installed)
            self.assertEqual(error.exception.code,'identical');self.assertFalse((root/'again').exists())
    def test_helper_applies_and_restarts_preserving_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);installed=root/'app';installed.mkdir();(installed/'PSDock.exe').write_bytes(b'OLD');(installed/'config').mkdir();(installed/'config/settings.json').write_text('KEEP')
            archive,_=release(root);updater.stage_zip(archive,VERSION,root/'stage',installed)
            job=root/'job.json';job.write_text(json.dumps(dict(root=str(installed),stage=str(root/'stage'),backup=str(root/'backup'),pid=123,language='ja')))
            with patch('sys.argv',['updater',str(job)]),patch.object(updater,'wait_parent') as wait,patch.object(updater.subprocess,'Popen') as restart:
                self.assertEqual(updater.main(),0);wait.assert_called_once_with(123);restart.assert_called_once()
                self.assertEqual(restart.call_args.kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'],'1')
            self.assertEqual((installed/'PSDock.exe').read_bytes(),b'NEW APP');self.assertEqual((root/'backup/PSDock.exe').read_bytes(),b'OLD')
            self.assertEqual((installed/'config/settings.json').read_text(),'KEEP');self.assertFalse((root/'stage').exists())
            self.assertTrue(json.loads((installed/'var/update-result.json').read_text())['success'])
    def test_helper_wait_failure_never_applies_or_restarts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);job=root/'job.json';job.write_text(json.dumps(dict(root=str(root),stage=str(root/'stage'),backup=str(root/'backup'),pid=123)))
            with patch('sys.argv',['updater',str(job)]),patch('sys.platform','linux'),patch.object(updater,'wait_parent',side_effect=TimeoutError('still running')),patch.object(updater,'apply') as apply,patch.object(updater.subprocess,'Popen') as restart:
                self.assertEqual(updater.main(),1);apply.assert_not_called();restart.assert_not_called()
            self.assertFalse(json.loads((root/'var/update-result.json').read_text())['success'])

class UpdateShutdown033Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.tmp.name)/'lang');self.w=MainWindow(Store(self.tmp.name));self.w.show();APP.processEvents()
    def tearDown(self):
        for session in self.w.sessions:session.owned_tx=False;session.tx_requested=False;session.abort()
        self.w.close();APP.processEvents();self.tmp.cleanup()
    def test_handoff_waits_for_owned_ptt_off_and_disconnect(self):
        from test_radio import Transport
        from psdock.radio import CivParser
        session=self.w.sessions[0];session.parser=CivParser(0x94);session.config=profile(0);session.config.update(allow_tx=True);session.online=True;session.owned_tx=True;session.state={'ptt':True}
        transport=Transport(session);transport.tx=True;session.transport=transport;calls=[];failures=[]
        def launch():
            self.assertFalse(session.owned_tx);self.assertIsNone(session.transport);self.assertFalse(transport.tx);calls.append('launch')
        self.w.close_for_update(launch,failures.append);self.assertFalse(calls)
        spin_until(lambda:not self.w.isVisible());self.assertEqual(calls,['launch']);self.assertFalse(failures)
    def test_uncertain_ptt_or_save_failure_prevents_handoff(self):
        calls=[];failures=[];self.w.sessions[0].owned_tx=True
        self.w.close_for_update(lambda:calls.append('launch'),failures.append)
        self.assertTrue(self.w.isVisible());self.assertFalse(calls);self.assertTrue(failures);self.assertFalse(self.w.shutdown_pending)
        self.w.sessions[0].owned_tx=False;failures.clear()
        with patch.object(self.w,'save',return_value=False):self.w.close_for_update(lambda:calls.append('launch'),failures.append)
        self.assertTrue(self.w.isVisible());self.assertFalse(calls);self.assertTrue(failures);self.assertFalse(self.w.shutdown_pending)
    def test_helper_launch_failure_leaves_parent_usable(self):
        failures=[]
        def failed_launch():raise OSError('helper blocked')
        self.w.close_for_update(failed_launch,failures.append)
        self.assertTrue(self.w.isVisible());self.assertTrue(self.w.timer.isActive());self.assertIsNone(self.w.update_handoff);self.assertEqual(str(failures[0]),'helper blocked')
    def test_dialog_to_parent_exit_to_real_file_update_and_restart_request(self):
        root=Path(self.tmp.name);(root/'PSDock.exe').write_bytes(b'OLD APP')
        self.w.store.data['profiles'][0]['name']='Keep this profile';archive,_=release(root)
        dialog=UpdateDialog(self.w);self.w.update_dialog=dialog
        def choose_ok():dialog.choose.click();dialog.go.click()
        with patch('sys.frozen',True,create=True),patch('psdock.update_ui.ROOT',root),patch('psdock.update_ui.QFileDialog.getOpenFileName',return_value=(str(archive),'')),patch('psdock.update_ui.subprocess.Popen') as launch:
            QTimer.singleShot(0,choose_ok);safety=QTimer();safety.setSingleShot(True);safety.timeout.connect(dialog.reject);safety.start(3000)
            self.assertEqual(dialog.exec(),QDialog.Accepted);safety.stop();launch.assert_called_once()
            job_path=Path(launch.call_args.args[0][1])
        self.assertFalse(self.w.isVisible());self.assertIsNone(self.w.update_handoff)
        before=(root/'config/settings.json').read_bytes()
        with patch('sys.argv',['updater',str(job_path)]),patch.object(updater,'wait_parent'),patch.object(updater.subprocess,'Popen') as restart:
            self.assertEqual(updater.main(),0);restart.assert_called_once()
        self.assertEqual((root/'PSDock.exe').read_bytes(),b'NEW APP');self.assertEqual((root/'config/settings.json').read_bytes(),before)
        result=json.loads((root/'var/update-result.json').read_text());self.assertTrue(result['success'])
        job=json.loads(job_path.read_text());self.assertEqual((Path(job['backup'])/'PSDock.exe').read_bytes(),b'OLD APP')
        shutil.rmtree(dialog.work)
