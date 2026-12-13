import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from PySide6.QtCore import Qt,QThread,Signal,Slot,QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QPushButton,QFileDialog,QMessageBox,
    QTextBrowser,QDialogButtonBox,QHBoxLayout,QProgressBar)
from . import VERSION
from .core import ROOT
from .updater import stage_zip,UpdateError,UpdateCancelled,write_json


from .window_chrome import ThemedDialog as QDialog

def update_error(error,en=False):
    code=getattr(error,'code','')
    messages={
        'release_zip':('Windows配布ZIPを選択してください。ソースZIP・差分ZIPは更新には使えません。','Select a Windows release ZIP. Source and patch ZIPs cannot update this application.'),
        'older':('選択したZIPは現在より古い版のため更新できません。','The selected ZIP is older than the installed version.'),
        'identical':('同じ版・同じ内容です。更新は必要ありません。','The same version and contents are already installed. No update is needed.'),
        'hash':('ZIPの内容が検証情報と一致しません。ZIPを取得し直してください。','ZIP verification failed. Download or build the ZIP again.'),
    }
    if code in messages:return messages[code][int(en)]
    if isinstance(error,OSError):heading='ファイルを読み書きできません。空き容量・保存先・アクセス権を確認してください。' if not en else 'Unable to access files. Check disk space, location and permissions.'
    else:heading='更新の準備に失敗しました。PSDockのWindows配布ZIPか確認してください。' if not en else 'Update preparation failed. Check that this is a PSDock Windows release ZIP.'
    return heading+'\n'+str(error)


class Prepare(QThread):
    prepared=Signal(object)
    failed=Signal(object)
    cancelled=Signal()
    progress=Signal(object)
    def __init__(self,archive,folder,root,parent=None):
        super().__init__(parent);self.args=(archive,VERSION,folder,root)
    def run(self):
        try:
            result=stage_zip(*self.args,progress=self.progress.emit,cancelled=self.isInterruptionRequested)
            self.prepared.emit(result)
        except UpdateCancelled:self.cancelled.emit()
        except Exception as error:self.failed.emit(error)


class UpdateDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent);self.worker=None;self.archive=None;self.work=None;self.manifest=None;self.failure=None
        self.cancel_requested=False;self.handoff_pending=False;self.handed_off=False
        self.setWindowTitle(parent.t('update'));self.resize(620,230)
        self.en=parent.store.data.get('language')=='en';box=QVBoxLayout(self)
        box.addWidget(QLabel(f'PSDock v{VERSION}'))
        note=QLabel('Choose a Windows release ZIP, then press OK to update and restart automatically. Settings, layouts and logs are preserved.' if self.en else 'Windows配布ZIPを選び、OKを押すと更新して自動再起動します。設定・配置・ログは引き継ぎます。')
        note.setWordWrap(True);box.addWidget(note)
        row=QHBoxLayout();self.path_label=QLabel('No ZIP selected' if self.en else 'ZIPが選択されていません');self.path_label.setWordWrap(True);self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse);row.addWidget(self.path_label,1)
        self.choose=QPushButton('Select ZIP…' if self.en else 'ZIPを選択…');self.choose.clicked.connect(self.select);row.addWidget(self.choose);box.addLayout(row)
        self.status=QLabel('');self.status.setWordWrap(True);box.addWidget(self.status)
        self.progress_bar=QProgressBar();self.progress_bar.setRange(0,100);self.progress_bar.hide();box.addWidget(self.progress_bar);box.addStretch()
        buttons=QDialogButtonBox();self.go=buttons.addButton('OK',QDialogButtonBox.AcceptRole);self.go.setEnabled(False)
        self.cancel=buttons.addButton('Cancel' if self.en else 'キャンセル',QDialogButtonBox.RejectRole)
        self.go.setDefault(True);self.choose.setAutoDefault(False);self.cancel.setAutoDefault(False)
        buttons.accepted.connect(self.start);buttons.rejected.connect(self.reject);box.addWidget(buttons)
        if not getattr(sys,'frozen',False):self.status.setText('Source mode: OK validates the ZIP only. Updates require the Windows build.' if self.en else 'ソース起動ではOKでZIPの検証のみ行います。実際の更新はWindowsビルド版で行ってください。')
    def select(self):
        archive,_=QFileDialog.getOpenFileName(self,'PSDock ZIP','','ZIP (*.zip)')
        if not archive:return
        # Selection is cheap: all verification/extraction starts only after OK.
        self.archive=Path(archive);self.path_label.setText(self.archive.name);self.path_label.setToolTip(str(self.archive))
        if getattr(sys,'frozen',False):self.status.setText('Press OK to update and restart.' if self.en else 'OKを押すと更新して再起動します。')
        else:self.status.setText('Press OK to validate only (source mode).' if self.en else 'OKでZIPを検証します。ソース起動のため更新は実行しません。')
        self.progress_bar.hide();self.go.setEnabled(True)
    def cleanup(self):
        if self.work and not self.handed_off:shutil.rmtree(self.work,ignore_errors=True)
        self.work=None
    def start(self):
        if self.worker or self.handoff_pending or not self.archive:return
        if not self.parent().save():return
        self.cleanup();self.cancel_requested=False;self.manifest=None;self.failure=None
        self.choose.setEnabled(False);self.go.setEnabled(False);self.cancel.setEnabled(True)
        self.status.setText('Checking update ZIP…' if self.en else '更新ZIPを確認しています…');self.progress_bar.show();self.progress_bar.setRange(0,0)
        try:
            self.work=Path(tempfile.mkdtemp(prefix='PSDock-update-'));self.stage=self.work/'payload'
            worker=Prepare(self.archive,self.stage,ROOT,self);self.worker=worker
            worker.prepared.connect(self.on_prepared);worker.failed.connect(self.on_failed);worker.cancelled.connect(self.on_cancelled)
            worker.progress.connect(self.on_progress)
            # QDialog.finished(int) must remain the inherited Qt signal.
            worker.finished.connect(self.on_prepare_finished);worker.start()
        except Exception as error:
            if self.worker:self.worker.deleteLater();self.worker=None
            self.failure=error;self.reset_after_error()
    @Slot(object)
    def on_progress(self,value):
        if self.cancel_requested:return
        phase=value['phase'];done=value['done'];total=value['total']
        names={'validate':('ZIPを確認しています','Checking ZIP'),'prepare':('更新ファイルを検証・準備しています','Verifying and preparing files'),
               'compare':('現在のファイルと比較しています','Comparing installed files'),'ready':('更新の準備が完了しました','Update preparation complete')}
        self.status.setText(names.get(phase,names['validate'])[int(self.en)]+('…' if phase!='ready' else ''))
        if total:self.progress_bar.setRange(0,100);self.progress_bar.setValue(min(100,round(done*100/total)))
        else:self.progress_bar.setRange(0,0)
    @Slot(object)
    def on_prepared(self,manifest):self.manifest=manifest
    @Slot(object)
    def on_failed(self,error):self.failure=error
    @Slot()
    def on_cancelled(self):self.cancel_requested=True
    @Slot()
    def on_prepare_finished(self):
        worker=self.worker;self.worker=None
        if worker:worker.deleteLater()
        if self.cancel_requested:
            self.cleanup();super().reject();return
        if self.failure:self.reset_after_error();return
        if not self.manifest:
            self.failure=RuntimeError('Update preparation ended without a result');self.reset_after_error();return
        self.progress_bar.setRange(0,100);self.progress_bar.setValue(100)
        if not getattr(sys,'frozen',False):
            self.status.setText(f"{VERSION} → {self.manifest['version']}\n"+('ZIP validation completed. Apply from the Windows build.' if self.en else 'ZIPの検証が完了しました。更新の実行はWindowsビルド版で行ってください。'))
            self.cleanup();self.choose.setEnabled(True);self.go.setEnabled(True);return
        self.begin_handoff()
    def reset_after_error(self):
        self.handoff_pending=False;self.cleanup();self.progress_bar.hide()
        self.status.setText(update_error(self.failure,self.en));self.choose.setEnabled(True);self.go.setEnabled(bool(self.archive));self.cancel.setEnabled(True)
    def begin_handoff(self):
        try:
            # Use the verified incoming helper, including its own fixes.
            helper=self.work/'updater.exe';shutil.copy2(self.stage/'runtime/updater.exe',helper)
            backup=ROOT/'bak/update-safety'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            self.job=self.work/'job.json';write_json(self.job,dict(root=str(ROOT),stage=str(self.stage),backup=str(backup),pid=os.getpid(),language='en' if self.en else 'ja'))
            self.helper=helper;self.handoff_pending=True;self.cancel.setEnabled(False)
            self.status.setText(f"{VERSION} → {self.manifest['version']}\n"+('Closing PSDock. The update and restart will run automatically.' if self.en else 'PSDockを終了しています。この後、自動で更新して再起動します。'))
            if not self.parent().close_for_update(self.launch_helper,self.handoff_failed):raise RuntimeError('Another update is already pending')
        except Exception as error:self.handoff_failed(error)
    def handoff_failed(self,error):
        self.failure=error if isinstance(error,Exception) else RuntimeError(str(error));self.reset_after_error()
    def launch_helper(self):
        # Called by MainWindow only after save and radio/PTT shutdown succeed.
        environment=dict(os.environ);environment['PYINSTALLER_RESET_ENVIRONMENT']='1'
        subprocess.Popen([str(self.helper),str(self.job)],cwd=self.work,env=environment)
        self.handed_off=True;self.handoff_pending=False;self.accept()
    def reject(self):
        if self.handoff_pending:return
        if self.worker:
            self.cancel_requested=True;self.worker.requestInterruption();self.cancel.setEnabled(False)
            self.status.setText('Cancelling…' if self.en else '取り消しています…');return
        self.cleanup();super().reject()
    def closeEvent(self,event):
        if self.worker or self.handoff_pending:self.reject();event.ignore()
        else:self.reject();event.accept()

class AboutDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent);self.setWindowTitle(parent.t('about'));self.resize(720,650);box=QVBoxLayout(self)
        icon=QLabel();icon.setPixmap(QPixmap(str(ROOT/'assets/psdock.png')).scaled(128,128,Qt.KeepAspectRatio,Qt.SmoothTransformation));icon.setAlignment(Qt.AlignCenter);box.addWidget(icon)
        body=QTextBrowser();body.setOpenExternalLinks(True);box.addWidget(body)
        en=parent.store.data.get('language')=='en'
        description=('PSDock (Parallel Station Dock), developed by H.Tanaka (AKIHABARA-GIKEN/PS Ham-ware), combines remote control of up to three radios with customizable docking panels. Its goals include sharing each radio control port through up to nine virtual ports, CW/RTTY/FT8 skimmers, and D-STAR/SSTV/ATV transmission and reception. Available capabilities depend on the radio and connection. Basic radio control, radio spectrum/waterfall on supported models, audio FFT and local media preparation are implemented in this version. Skimmers and RF media decoding/transmission are pending.' if en else 'PSDock（Parallel Station Dock）は、H.Tanaka（AKIHABARA-GIKEN/PS Ham-ware）が開発する、PCから最大3台の無線機を同時・並行して操作できるリモートコントロールソフトウェアです。自由に配置・組み替えができるドッキング式操作パネルを備えています。<p>COMポートの管理により、無線機の制御用ポートを1台につき最大9ポートへ分配して共用する機能、CW・RTTY・FT8の各スキマー、D-STAR・SSTV・ATVの送受信を統合する、無線運用の基幹ソフトウェアを目指しています。</p><p>利用できる機能は無線機の仕様や接続方法によって異なります。新しい機種では、より多くの機能を活用できる場合があります。</p><p>本版はCI-V・Hamlibによる基本制御、対応機種の本体スコープ・ウォーターフォール、PC受信音声FFT、画像準備・映像入力に対応しています。COM中継・スキマー・画像映像の無線送受信は未実装です。</p>')
        license_path=ROOT/'docs/LICENSE.txt' if getattr(sys, 'frozen', False) else ROOT/'LICENSE'
        license_url=QUrl.fromLocalFile(str(license_path)).toString()
        body.setHtml(f'<h2>PSDock v{VERSION}</h2><b>Parallel Station Dock</b><p>H.Tanaka（AKIHABARA-GIKEN/PS Ham-ware）</p><p><a href="{license_url}">GNU General Public License v3.0</a> (GPL-3.0-only)</p><p>{description}</p><hr><h3>第三者ソフトウェア / Third-party software</h3><p>Python / PySide6・Qt / shiboken6 / PyInstaller</p><p>'+ (ROOT/'docs/THIRD_PARTY.md').read_text(encoding='utf-8').replace('\n','<br>')+'<hr><h3>利用条件 / Distribution terms</h3>'+ (ROOT/'docs/DISTRIBUTION_TERMS.txt').read_text(encoding='utf-8').replace('\n','<br>'))
        body.append('<h3>Noto Sans JP</h3><p>Copyright 2014-2021 Adobe (http://www.adobe.com/)</p><p>SIL Open Font License 1.1 — <a href="'+QUrl.fromLocalFile(str(ROOT/'assets/fonts/OFL.txt')).toString()+'">'+('Read bundled font license' if en else '同梱フォントのライセンス本文')+'</a></p>')
        body.append('<h3>FTDI LibFT4222 / D2XX</h3><p>Copyright 2001-2015 / 2001-2021 Future Technology Devices International Limited</p><p><a href="'+QUrl.fromLocalFile(str(ROOT/'runtime/ftdi/FTDI_NOTICES.txt')).toString()+'">'+('Bundled FTDI notices' if en else '同梱FTDIライブラリーの利用条件・著作権表示')+'</a></p>')
        thanks=QPushButton('Special Thanks');thanks.clicked.connect(lambda:QMessageBox.information(self,'Special Thanks','PS Ham-wareをご利用・検証・応援いただいている皆様に感謝します。\nThank you to everyone using, testing and supporting PS Ham-ware.'));box.addWidget(thanks)
        close=QDialogButtonBox(QDialogButtonBox.Close);close.rejected.connect(self.reject);box.addWidget(close)
