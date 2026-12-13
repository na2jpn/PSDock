import sys
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from PySide6.QtCore import Qt,QTimer,QByteArray,QLockFile,QEvent
from PySide6.QtGui import QAction,QActionGroup,QKeySequence,QIcon
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,
    QPushButton,QButtonGroup,QStackedWidget,QScrollArea,QMessageBox,QDialog,QInputDialog)
from . import VERSION
from .fonts import FONT_FAMILY, load_fonts, prepare_font_environment
from .window_chrome import ThemedMainWindow
from .core import ROOT,Store,Translator,PARTS
from .workspace import Workspace
from .widgets import RigHeader,RigColumn
from .dialogs import Settings,Hub,ResetLayout
from .settings_ui import endpoint
from .radio import RadioSession
from .hamlib import LocalRigctld,ModelQuery
from .controls import PREVIEW_DEFAULTS
from .audio import AudioInput
from zoneinfo import ZoneInfo,available_timezones

STYLE='''
QMainWindow,QDialog,QWidget {background:#202a36;color:#dce4eb;font-family:"Noto Sans JP";font-size:12px;}
QMenuBar,QMenu,QTabWidget::pane {background:#263240;}
QMenu::item:selected {background:#4d667e;}
QPushButton,QComboBox,QLineEdit,QSpinBox,QDoubleSpinBox {background:#344354;border:1px solid #536579;border-radius:4px;padding:5px;}
QPushButton:hover {background:#43596e;} QPushButton:checked {background:#526f84;border:1px solid #aed8df;color:white;}
QPushButton:disabled,QLabel:disabled {color:#81909d;}
QPushButton[panelButton="true"] {padding:3px 7px;color:#a7b2bf;background:#293746;}
QPushButton[panelButton="true"]:checked {color:#75e2db;background:#31494f;border:1px solid #65b4bd;font-weight:700;}
QPushButton[panelButton="true"]:disabled {color:#677887;}
QSlider::groove:horizontal {height:5px;background:#101a26;border-radius:2px;}
QSlider::sub-page:horizontal {background:#7cabb8;} QSlider::handle:horizontal {width:15px;margin:-5px 0;background:#bed9de;border-radius:6px;}
QToolButton {background:transparent;border:0;padding:2px;}
QTabBar::tab {background:#2b3949;padding:8px 15px;border-bottom:2px solid transparent;}
QTabBar::tab:selected {background:#3a4c60;border-bottom:2px solid #9dc8d0;}
QMainWindow::separator {background:#1d2833;width:5px;height:5px;}
QMainWindow::separator:hover {background:#91b5c8;}
QGroupBox {border:1px solid #536579;border-radius:5px;margin-top:15px;padding:12px;}
QScrollArea {border:0;} QCheckBox {spacing:7px;} QStatusBar {background:#17222e;}
'''

class MainWindow(ThemedMainWindow):
    def __init__(self,store=None,*,preview=False):
        super().__init__();load_fonts(QApplication.instance());self.store=store or Store();self.t=Translator(self.store.data.get('language','en'),self.store.root)
        # Samples are available only to the internal regression harness. Ignore
        # a persisted legacy preview flag so it cannot disable real connections.
        self.preview=bool(preview);self.store.data['ui_preview']=False;self.managers=[LocalRigctld(self) for _ in range(3)]
        self.sessions=[RadioSession(self) for _ in range(3)];self.audio_inputs=[AudioInput(self) for _ in range(3)];self.connection_states=['offline']*3;self.connection_errors=['']*3;self.audio_states=['audio_stopped']*3;self.guide_windows={};self.headers={};self.shutdown_pending=False
        self.rf_frames=[None]*3;self.af_frames=[None]*3;self.scope_states=['scope_af']*3;self.ft_scopes={};self.ft_scope_workers=[]
        for i,session in enumerate(self.sessions):
            session.inhibit=self.preview
            manager=self.managers[i]
            manager.ready.connect(lambda n=i:self.managed_ready(n))
            manager.failed.connect(lambda error,n=i:self.managed_failed(n,error))
            manager.stopped.connect(self.check_shutdown)
            session.stopped.connect(manager.stop)
            session.changed.connect(lambda state,n=i:self.radio_changed(n,state));session.status.connect(lambda state,n=i:self.radio_status(n,state));session.error.connect(lambda error,n=i:self.radio_error(n,error));session.stopped.connect(self.check_shutdown)
            session.scopeFrame.connect(lambda frame,n=i:self.rf_scope_changed(n,frame))
            session.scopeStatus.connect(lambda status,n=i:self.scope_status_changed(n,status))
            self.audio_inputs[i].spectrumReady.connect(lambda f,l,rate,n=i:self.spectrum_changed(n,f,l,rate));self.audio_inputs[i].status.connect(lambda state,n=i:self.audio_status(n,state))
        self.mic_inputs=[AudioInput(self,fft=False) for _ in range(3)];self.mic_levels=[0.0]*3;self.audio_attempts=[None]*3;self.mic_attempts=[None]*3
        for i,m in enumerate(self.mic_inputs):m.levelReady.connect(lambda level,n=i:self.mic_level_changed(n,level))
        from PySide6.QtMultimedia import QMediaDevices
        self.media_devices=QMediaDevices(self);self.media_devices.audioInputsChanged.connect(self.audio_devices_changed)
        self.workspaces=[];self.settings=None;self.hub=None;self.update_dialog=None;self.update_handoff=None;self.update_failure=None;self.setWindowTitle(f'PSDock v{VERSION} — Parallel Station Dock')
        self.setWindowIcon(QIcon(str(ROOT/'assets/psdock.ico')));self.resize(1450,960);self.setMinimumSize(700,500);self.build_menus();self.build_workspace()
        if self.store.data.get('geometry'):
            self.restoreGeometry(QByteArray.fromBase64(self.store.data['geometry'].encode()))
        self.ensure_on_screen(self)
        self.clock=QLabel();self.statusBar().addPermanentWidget(self.clock)
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.start(1000);self.tick()
        QApplication.instance().installEventFilter(self)
        if self.store.error:QTimer.singleShot(0,lambda:QMessageBox.warning(self,self.t('error'),self.t('load_error')+'\n'+self.store.error))

    def profile_label(self,index):return self.store.data['profiles'][index]['name'] or self.t('radio_number',n=index+1)
    def build_menus(self):
        self.menuBar().clear();t=self.t
        file=self.menuBar().addMenu(t('file'));save=file.addAction(t('save_settings'));save.setShortcut(QKeySequence.Save);save.triggered.connect(lambda:self.save(True))
        file.addAction(t('exit'),self.close);file.addSeparator();file.addAction(t('timezone'),self.set_timezone)
        settings=self.menuBar().addMenu(t('settings'));settings.addAction(t('radio_settings'),self.open_settings)
        self.layout_menu=self.menuBar().addMenu(t('layout'));self.layout_menu.aboutToShow.connect(self.fill_layout_menu)
        hub=self.menuBar().addMenu('COM'+t('hub'));hub.addAction(t('hub_feature'),self.open_hub)
        language=self.menuBar().addMenu('Language');group=QActionGroup(self);group.setExclusive(True)
        for code,title in [('ja','日本語'),('en','English')]:
            action=language.addAction(title);action.setCheckable(True);action.setChecked(self.store.data.get('language')==code);group.addAction(action)
            action.triggered.connect(lambda checked=False,c=code:self.set_language(c))
        help=self.menuBar().addMenu(t('help'))
        self._menu_actions=tuple(self.menuBar().actions())
        for key in ['setup','scope','shortcuts','capabilities']:
            help.addAction(t('guide.'+key),lambda checked=False,k=key:self.open_guide(k))
        help.addSeparator();update=help.addAction(t('update'));update.triggered.connect(self.open_update)
        help.addSeparator()
        help.addAction(t('history'),lambda:self.open_guide('history'))
        help.addAction(t('about'),self.open_about)

    def open_update(self):
        from .update_ui import UpdateDialog
        if self.update_dialog and self.update_dialog.isVisible():self.update_dialog.raise_();return
        self.update_dialog=UpdateDialog(self);self.update_dialog.exec()

    def close_for_update(self,launch,on_failure):
        if self.update_handoff:return False
        self.update_handoff=launch;self.update_failure=on_failure;self.close();return True

    def cancel_update_exit(self,message):
        callback=self.update_failure;self.update_handoff=None;self.update_failure=None;self.shutdown_pending=False
        if callback:callback(message)

    def open_about(self):
        from .update_ui import AboutDialog
        AboutDialog(self).exec()

    def fill_layout_menu(self):
        menu=self.layout_menu;menu.clear();t=self.t;views=QActionGroup(menu)
        for key in ['single','triple']:
            action=menu.addAction(t('view_'+key));action.setCheckable(True);action.setChecked(self.store.data['view']==key);views.addAction(action)
            action.triggered.connect(lambda checked=False,k=key:self.change_view(k))
        menu.addSeparator()
        snap=menu.addAction(t('grid_snap'));snap.setCheckable(True);snap.setChecked(self.store.data.get('grid_snap',True));snap.toggled.connect(lambda value:self.store.data.update(grid_snap=value))
        menu.addSeparator()
        for i,p in enumerate(self.store.data['profiles']):
            sub=menu.addMenu(self.profile_label(i));sub.setEnabled(p['enabled'] or self.preview)
            ws=next((w for w in self.workspaces if w.index==i),None)
            for key in PARTS:
                a=sub.addAction(t('part.'+key));a.setCheckable(True)
                if ws:a.setChecked(not ws.docks[key].isHidden())
                else:
                    mode=self.layout_key()
                    from .core import COMPACT,DEFAULT_VISIBLE
                    a.setChecked(key in p['layouts'].get(mode,{}).get('visible',COMPACT if self.store.data['view']=='triple' else (PARTS if self.preview else DEFAULT_VISIBLE)))
                a.toggled.connect(lambda value,n=i,k=key:self.toggle_part(n,k,value))
            sub.addSeparator();sub.addAction(t('show_all_parts'),lambda checked=False,n=i:self.show_all_parts(n));sub.addAction(t('reset_layout'),lambda checked=False,n=i:self.reset_layout(n))

    def build_workspace(self):
        old=self.takeCentralWidget()
        for ws in self.workspaces:ws.dispose()
        self.workspaces=[]
        if old:old.deleteLater()
        self.headers={}
        central=QWidget();root=QVBoxLayout(central);root.setContentsMargins(10,8,10,6);root.setSpacing(7)
        toolbar=QHBoxLayout();brand=QLabel('PSDock');brand.setStyleSheet('font-size:22px;font-weight:700;');toolbar.addWidget(brand)
        self.disconnect_selected=QPushButton(self.t('selected_disconnect'));self.connect_selected=QPushButton(self.t('selected_connect'))
        self.disconnect_selected.clicked.connect(lambda:self.disconnect_target(self.store.data['active']));self.connect_selected.clicked.connect(lambda:self.connect_target(self.store.data['active']))
        toolbar.addWidget(self.disconnect_selected);toolbar.addWidget(self.connect_selected)
        self.target_buttons=QButtonGroup(self)
        for i in range(3):
            b=QPushButton(self.profile_label(i));b.setCheckable(True);b.setProperty('panelButton',True);b.setToolTip(self.profile_label(i));self.target_buttons.addButton(b,i);b.clicked.connect(lambda checked=False,n=i:self.navigate_radio(n));toolbar.addWidget(b)
        self.triple_button=QPushButton(self.t('view_triple'));self.triple_button.setProperty('panelButton',True);self.triple_button.setCheckable(True);self.triple_button.clicked.connect(lambda:self.change_view('triple'));toolbar.addWidget(self.triple_button)
        toolbar.addStretch(1)
        if self.preview:toolbar.addWidget(QLabel(self.t('sample_short')))
        root.addLayout(toolbar)
        enabled=[p['enabled'] or self.preview for p in self.store.data['profiles']]
        if not any(enabled):self.store.data['view']='triple'
        active=self.store.data.get('active',0)
        if not isinstance(active,int) or not 0<=active<3 or not enabled[active]:
            active=next((i for i,value in enumerate(enabled) if value),0)
        self.store.data['active']=active
        if self.store.data['view']=='single':
            stack=QStackedWidget();stack.setObjectName('radio_pages');root.addWidget(stack,1);self.profile_stack=stack
            for i,p in enumerate(self.store.data['profiles']):
                page=QWidget();page_box=QVBoxLayout(page);page_box.setContentsMargins(0,0,0,0)
                if enabled[i]:
                    ws=Workspace(self,i);self.workspaces.append(ws);page_box.addWidget(ws)
                else:
                    label=QLabel(self.t('not_configured'));label.setAlignment(Qt.AlignCenter);page_box.addWidget(label)
                stack.addWidget(page)
            stack.setCurrentIndex(active)
        else:
            outer=QScrollArea();outer.setWidgetResizable(True);columns=QWidget();row=QHBoxLayout(columns);row.setContentsMargins(0,0,0,0);row.setSpacing(8)
            for i in self.store.data['order']:
                p=self.store.data['profiles'][i];col=RigColumn(i);col.moved.connect(self.move_rig);box=QVBoxLayout(col);box.setContentsMargins(0,0,0,0)
                header=RigHeader(i,self.profile_label(i)+' · '+self.t(self.connection_states[i]));header.setToolTip(self.t('rig_drag'));box.addWidget(header);self.headers[i]=header
                if p['enabled'] or self.preview:
                    ws=Workspace(self,i,True);ws.setMinimumWidth(335);self.workspaces.append(ws);individual=QScrollArea();individual.setWidgetResizable(True);individual.setWidget(ws);box.addWidget(individual,1)
                else:
                    empty=QLabel(self.t('not_configured'));empty.setAlignment(Qt.AlignCenter);box.addWidget(empty,1)
                col.setMinimumWidth(340);row.addWidget(col,1)
            outer.setWidget(columns);root.addWidget(outer,1)
        self.setCentralWidget(central);self.select_target(self.store.data['active'])
        for i in range(3):self.refresh_scope(i)
        self.update_fixed_minimum()
        QTimer.singleShot(0,self,self.reconcile_audio)

    def navigate_radio(self,index):
        self.select_view_tab(index+1)

    def select_view_tab(self,index):
        if index==0:
            if self.store.data['view']!='triple':self.change_view('triple')
            return
        if not 1<=index<=3:return
        profile=index-1
        if not self.preview and not self.store.data['profiles'][profile]['enabled']:return
        self.select_target(profile)
        if self.store.data['view']!='single':self.change_view('single')
        else:self.profile_stack.setCurrentIndex(profile)

    def eventFilter(self,obj,event):
        if event.type()==QEvent.MouseButtonPress:
            node=obj
            while node is not None:
                if isinstance(node,Workspace) and node.app is self:
                    self.select_target(node.index);break
                node=node.parent() if hasattr(node,'parent') else None
        return super().eventFilter(obj,event)
    def select_target(self,index):
        if not self.preview and not self.store.data['profiles'][index]['enabled']:return
        self.store.data['active']=index;self.update_target_buttons()
        self.chrome.set_theme(self.store.data['profiles'][index]['theme'])
        self.theme_line.set_theme(self.store.data['profiles'][index]['theme'])
    def update_fixed_minimum(self):
        if self.store.data.get('view')!='single':self.setMinimumSize(700,500);return
        layout=self.centralWidget().layout();margins=layout.contentsMargins()
        toolbar_height=layout.itemAt(0).sizeHint().height()
        overhead=self.menuWidget().sizeHint().height()+self.statusBar().sizeHint().height()+toolbar_height+margins.top()+margins.bottom()+layout.spacing()
        self.setMinimumSize(782,712+overhead)
    def update_target_buttons(self):
        if not hasattr(self,'target_buttons'):return
        self.target_buttons.setExclusive(False)
        for i,b in enumerate(self.target_buttons.buttons()):
            b.setEnabled(self.preview or self.store.data['profiles'][i]['enabled']);b.setChecked(i==self.store.data['active'] and self.store.data['view']=='single')
            connected=bool(self.preview_values(i).get('connected')) if self.preview else self.sessions[i].online and not self.sessions[i].closing
            color,base,border=('#75e2db','#31494f','#65b4bd') if connected else ('#efb46c','#4a392b','#be8853')
            b.setStyleSheet(f'QPushButton {{color:{color};}} QPushButton:checked {{color:{color};background:{base};border:1px solid {border};font-weight:700;}} QPushButton:disabled {{color:#677887;}}')
        self.target_buttons.setExclusive(True)
        self.triple_button.setChecked(self.store.data['view']=='triple')
        i=self.store.data['active'];s=self.sessions[i];busy=bool(s.transport or s.workers or self.managers[i].process)
        if self.preview:busy=bool(self.preview_values(i).get('connected'))
        available=self.preview or self.store.data['profiles'][i]['enabled']
        self.connect_selected.setEnabled(available and not busy);self.disconnect_selected.setEnabled(available and busy and not s.closing)
        for b in (self.connect_selected,self.disconnect_selected):b.setToolTip(self.profile_label(i))
    def connect_target(self,index):
        if self.preview:
            self.preview_values(index)['connected']=True;self.sync_radios(index);self.update_target_buttons();return
        s=self.sessions[index]
        if not s.transport and not s.workers and not self.managers[index].process:self.connect_radio(index)
        self.update_target_buttons()
    def disconnect_target(self,index):
        if self.preview:
            self.preview_values(index)['connected']=False;self.sync_radios(index);self.update_target_buttons();return
        s=self.sessions[index]
        if s.transport:s.disconnect_radio()
        elif self.managers[index].process:self.managers[index].stop()
        self.update_target_buttons()
    def audio_devices_changed(self):
        self.audio_attempts=[None]*3;self.mic_attempts=[None]*3;self.reconcile_audio()
    def reconcile_audio(self):
        if self.shutdown_pending:return
        for i,p in enumerate(self.store.data['profiles']):
            enabled=p['enabled'] and not self.preview
            desired=(p.get('audio_in_id',''),p.get('audio_channel',0)) if enabled else ('',0)
            if self.audio_attempts[i]!=desired:
                self.audio_attempts[i]=desired
                if desired[0]:self.audio_inputs[i].start(*desired)
                else:self.audio_inputs[i].stop()
            # This is a PC microphone level monitor only; it never routes audio or keys PTT.
            mic=(p.get('mic_device_id',''),0) if enabled else ('',0)
            if self.mic_attempts[i]!=mic:
                self.mic_attempts[i]=mic;self.mic_levels[i]=0
                if mic[0]:self.mic_inputs[i].start(*mic)
                else:self.mic_inputs[i].stop()
    def mic_level_changed(self,index,level):self.mic_levels[index]=level
    def collect(self):
        for ws in self.workspaces:
            ws.p['layouts'][ws.layout_key()]=ws.snapshot()
        for key,window in self.guide_windows.items():
            if window.isVisible():self.store.data.setdefault('guide_geometry',{})[key]=bytes(window.saveGeometry().toBase64()).decode()
        self.store.data['geometry']=bytes(self.saveGeometry().toBase64()).decode()
    def save(self,notify=False):
        self.collect()
        try:self.store.save()
        except OSError as exc:QMessageBox.warning(self,self.t('error'),self.t('save_failed')+'\n'+str(exc));return False
        if notify:self.statusBar().showMessage(self.t('saved'),5000)
        return True
    def commit_profiles(self,profiles):
        self.collect();old=self.store.data['profiles']
        keys=['rigctld_path','rigctld_mode','hamlib_model','hamlib_ptt','stop_bits','dtr_state','rts_state','hamlib_civ_override','enabled','backend','port','baud','address','rigctld_host','rigctld_port','model','allow_tx','tx_timeout','poll_ms','ftdi_directory','scope_device_serial']
        for i,(before,after) in enumerate(zip(old,profiles)):
            if (self.sessions[i].transport or self.sessions[i].workers or self.managers[i].process) and any(before.get(k)!=after.get(k) for k in keys):
                QMessageBox.warning(self,self.t('error'),self.t('disconnect_before_edit'));return False
            if self.audio_inputs[i].source and any(before.get(k)!=after.get(k) for k in ['audio_in_id','audio_channel']):
                self.audio_inputs[i].stop()
        for source,destination in zip(old,profiles):destination['layouts']=deepcopy(source['layouts'])
        self.store.data['profiles']=profiles
        try:self.store.save()
        except OSError as exc:
            self.store.data['profiles']=old;QMessageBox.warning(self,self.t('error'),str(exc));return False
        self.build_workspace();return True
    def preview_values(self,index):
        p=self.store.data['profiles'][index]
        for key,value in PREVIEW_DEFAULTS.items():
            p['preview_values'].setdefault(key,(p[key] if key in ('frequency','mode','step') else value))
        return p['preview_values']
    def layout_key(self):return ('preview_' if self.preview else '')+('compact' if self.store.data['view']=='triple' else 'single')
    def set_preview(self,value):
        if value==self.preview:return
        if any(s.transport or s.workers for s in self.sessions) or any(m.process for m in self.managers):
            self.statusBar().showMessage(self.t('preview_disconnect'),10000);return
        if value:
            for audio in self.audio_inputs+self.mic_inputs:audio.stop()
        self.audio_attempts=[None]*3;self.mic_attempts=[None]*3
        self.collect();self.preview=bool(value);self.store.data['ui_preview']=self.preview
        for session in self.sessions:session.inhibit=self.preview
        if self.settings:self.settings.close()
        self.build_workspace()
    def show_all_parts(self,index):
        for key in PARTS:self.toggle_part(index,key,True)
    def change_view(self,key):
        self.collect();self.store.data['view']=key;self.build_workspace()
    def move_rig(self,src,dst):
        if src==dst:return
        self.collect();order=self.store.data['order'];a,b=order.index(src),order.index(dst);order[a],order[b]=order[b],order[a];self.build_workspace()
    def sync_radios(self,index):
        for ws in self.workspaces:
            if ws.index==index:ws.sync()
    def toggle_part(self,index,key,value):
        ws=next((w for w in self.workspaces if w.index==index),None)
        if ws:
            ws.docks[key].setVisible(value)
            if value:ws.docks[key].raise_()
            return
        from .core import COMPACT,DEFAULT_VISIBLE
        p=self.store.data['profiles'][index];mode=self.layout_key()
        layout=p['layouts'].setdefault(mode,{});visible=layout.setdefault('visible',list(COMPACT if self.store.data['view']=='triple' else (PARTS if self.preview else DEFAULT_VISIBLE)))
        if value and key not in visible:visible.append(key)
        elif not value and key in visible:visible.remove(key)
    def reset_layout(self,index):
        if ResetLayout(self,index).exec()!=QDialog.Accepted:return
        self.collect();mode=self.layout_key()
        self.store.data['profiles'][index]['layouts'].pop(mode,None);self.build_workspace()
    def open_settings(self):
        if self.settings and self.settings.isVisible():self.settings.raise_();self.settings.activateWindow();return
        self.settings=Settings(self);self.settings.show()
    def open_hub(self):
        if self.hub and self.hub.isVisible():self.hub.raise_();self.hub.activateWindow();return
        self.hub=Hub(self);self.hub.show()
    def set_language(self,code):
        for guide in self.guide_windows.values():guide.close()
        if self.settings and self.settings.isVisible():self.settings.close()
        if self.hub and self.hub.isVisible():self.hub.close()
        self.collect();self.store.data['language']=code;self.t=Translator(code,self.store.root);self.build_menus();self.build_workspace()
        self.statusBar().showMessage(self.t('demo_status'))
    def set_timezone(self):
        values=['Asia/Tokyo','UTC']+sorted(available_timezones()-{'Asia/Tokyo','UTC'});current=self.store.data.get('timezone','Asia/Tokyo')
        value,ok=QInputDialog.getItem(self,self.t('timezone'),self.t('timezone'),values,values.index(current) if current in values else 0,False)
        if ok:self.store.data['timezone']=value;self.tick()
    def tick(self):
        utc=datetime.now(timezone.utc)
        try:local=utc.astimezone(ZoneInfo(self.store.data.get('timezone','Asia/Tokyo')))
        except (ValueError,KeyError):local=utc
        self.clock.setText((local.tzname()+' '+local.strftime('%H:%M')+'   ' if self.store.data.get('timezone')!='UTC' else '')+'UTC '+utc.strftime('%H:%M'))
        for ws in self.workspaces:ws.update_runtime()
        self.update_target_buttons()
    def open_guide(self,key):
        from .guides import GuideWindow,HistoryWindow
        window=self.guide_windows.get(key)
        if window and window.isVisible():window.raise_();window.activateWindow();return
        window=(HistoryWindow(self) if key=='history' else GuideWindow(self,key));self.guide_windows[key]=window;window.show()
    def connect_radio(self,index):
        if self.preview:
            state=self.preview_values(index);state['connected']=not state.get('connected',False);self.sync_radios(index);return
        s=self.sessions[index];p=self.store.data['profiles'][index];manager=self.managers[index]
        if manager.process and not s.transport:manager.stop();self.radio_status(index,'offline');return
        if s.transport:s.disconnect_radio();return
        if p['backend'] in ('civ','hamlib_dll') and not p['port']:
            self.radio_error(index,self.t('invalid_port'));self.open_settings();return
        target=endpoint(p)
        if s.workers:self.radio_error(index,self.t('worker_stopping'));return
        for j,other in enumerate(self.sessions):
            if j==index:continue
            if other.workers and not other.transport:self.radio_error(index,self.t('worker_stopping'));return
            if other.transport and (target==endpoint(other.config) or p['port']=='AUTO' or other.config.get('port')=='AUTO'):
                self.radio_error(index,self.t('duplicate_port'));return
        # Include managed servers' serial ports and pending startups in conflict checks.
        for j,m in enumerate(self.managers):
            if j==index:continue
            q=m.config if m.process else self.sessions[j].config if self.sessions[j].transport else None
            if q and ((p.get('port') and q.get('port','').casefold()==p['port'].casefold()) or (p['backend']=='hamlib' and q.get('backend')=='hamlib' and q.get('rigctld_port')==p['rigctld_port'] and q.get('rigctld_host') in ('localhost','127.0.0.1') and p.get('rigctld_host') in ('localhost','127.0.0.1'))):
                self.radio_error(index,self.t('duplicate_port'));return
        self.connection_errors[index]=''
        if p['backend']=='hamlib' and p.get('rigctld_mode')=='managed':
            self.radio_status(index,'connecting');manager.start(p)
        else:s.connect_radio(p)
    def managed_ready(self,index):
        if self.preview or self.shutdown_pending:self.managers[index].stop();return
        p=dict(self.store.data['profiles'][index]);p['rigctld_host']='127.0.0.1';self.sessions[index].connect_radio(p)
    def managed_failed(self,index,error):
        session=self.sessions[index]
        if session.transport:session.fail(error)
        else:self.radio_error(index,error);self.radio_status(index,'error')
    def radio_status(self,index,status):
        self.connection_states[index]=status
        if status=='online':self.start_scope(index)
        elif status in ('offline','error'):
            self.stop_ft_scope(index);self.rf_frames[index]=None;self.scope_states[index]='scope_af';self.refresh_scope(index)
        self.update_target_buttons()
        if index in self.headers:self.headers[index].setText(self.profile_label(index)+' · '+self.t(status))
        for ws in self.workspaces:
            if ws.index==index:ws.update_runtime()
    def radio_error(self,index,error):
        self.connection_errors[index]=error
        from pathlib import Path
        import json
        try:
            path=self.store.root/'var/diagnostics.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
            if path.exists() and path.stat().st_size>1_000_000:
                for n in [2,1]:
                    old=path.with_suffix('.'+str(n)+'.jsonl')
                    if old.exists():old.replace(path.with_suffix('.'+str(n+1)+'.jsonl'))
                path.replace(path.with_suffix('.1.jsonl'))
            with path.open('a',encoding='utf-8') as stream:stream.write(json.dumps({'time':datetime.now(timezone.utc).isoformat(),'profile':index+1,'error':error},ensure_ascii=False)+'\n')
        except OSError:pass
        if hasattr(self,'clock'):self.statusBar().showMessage(self.profile_label(index)+': '+error,15000)
        for ws in self.workspaces:
            if ws.index==index:ws.update_runtime()
    def radio_changed(self,index,state):
        if self.preview:return
        p=self.store.data['profiles'][index]
        if 'frequency' in state:p['frequency']=int(state['frequency'])
        if 'mode' in state:p['mode']=state['mode']
        self.sync_radios(index)
    def spectrum_changed(self,index,freqs,levels,rate):
        if self.preview:return
        self.af_frames[index]=(freqs,levels,rate)
        for ws in self.workspaces:
            if ws.index==index and self.rf_frames[index] is None:
                scope=ws.fields['scope'];scope.span=ws.p.get('scope_span',10000);scope.center=ws.p.get('scope_center',scope.frequency)
                scope.set_data(freqs,levels,rate);self.configure_scope_controls(ws)
    def select_scope_source(self,index,source):
        if source not in ('auto','af'):return
        self.store.data['profiles'][index]['scope_source']=source
        self.rf_frames[index]=None
        if not self.preview:
            if source=='af':
                self.sessions[index].enable_scope(False);self.stop_ft_scope(index);self.scope_states[index]='scope_af'
            else:self.start_scope(index)
        self.refresh_scope(index)
    def start_scope(self,index):
        if self.preview or self.shutdown_pending:return
        from .rf_scope import scope_kind
        session=self.sessions[index];profile=self.store.data['profiles'][index]
        if not session.online or profile.get('scope_source')=='af':return
        kind=scope_kind(session.config)
        if kind=='civ':session.enable_scope(True)
        elif kind=='ft710' and index not in self.ft_scopes:
            from .ft710_scope import Ft710Scope
            config=dict(profile);config['_ft710_count']=sum(p.get('enabled') and p.get('model')=='FT-710' for p in self.store.data['profiles'])
            worker=Ft710Scope(config,self);self.ft_scopes[index]=worker;self.ft_scope_workers.append(worker)
            worker.frameReady.connect(lambda frame,n=index,w=worker:self.rf_scope_changed(n,frame) if self.ft_scopes.get(n) is w else None)
            worker.stateReady.connect(lambda state,n=index,w=worker:self.scope_status_changed(n,state) if self.ft_scopes.get(n) is w else None)
            worker.finished.connect(lambda n=index,w=worker:self.ft_scope_finished(n,w));worker.start()
    def stop_ft_scope(self,index):
        worker=self.ft_scopes.pop(index,None)
        if worker:worker.stop()
    def ft_scope_finished(self,index,worker):
        if self.ft_scopes.get(index) is worker:self.ft_scopes.pop(index,None)
        if worker in self.ft_scope_workers:self.ft_scope_workers.remove(worker)
        worker.deleteLater();self.check_shutdown()
    def scope_status_changed(self,index,status):
        self.scope_states[index]=status
        for ws in self.workspaces:
            if ws.index==index:self.configure_scope_controls(ws)
    def rf_scope_changed(self,index,frame):
        if self.preview:return
        if not self.sessions[index].online or self.sessions[index].closing or self.store.data['profiles'][index].get('scope_source')=='af':frame=None
        self.rf_frames[index]=frame;self.refresh_scope(index)
    def refresh_scope(self,index):
        if self.preview:return
        for ws in self.workspaces:
            if ws.index!=index:continue
            scope=ws.fields['scope'];frame=self.rf_frames[index]
            if frame is not None:scope.set_rf(frame)
            else:
                scope.clear();scope.span=ws.p.get('scope_span',10000);scope.center=ws.p.get('scope_center',scope.frequency)
                if self.af_frames[index] is not None and self.audio_states[index]=='audio_running':scope.set_data(*self.af_frames[index])
            self.configure_scope_controls(ws)
    def configure_scope_controls(self,ws):
        from .rf_scope import scope_kind
        scope=ws.fields['scope'];frame=self.rf_frames[ws.index] if not self.preview else None
        capable=scope_kind(ws.p)!='af';source=ws.p.get('scope_source','auto');source='af' if source=='af' else 'auto'
        rf=scope.rf;mode=('follow' if frame.mode==0 else 'fixed') if rf and frame is not None else ('follow' if scope.follow else 'fixed')
        # FT-710 currently mirrors CENTER; no unverified CAT scope-setting writes.
        adjustable=not rf or scope_kind(ws.p)=='civ'
        ws.fields['scope_width'].configure(rf,capable or self.preview,source,mode,round(scope.span),adjustable,not rf or frame is None or frame.mode in (0,2))
        detail=self.scope_states[ws.index]
        placeholder='scope_no_audio'
        if source=='auto' and capable and self.sessions[ws.index].online:placeholder='scope_wait_short' if detail=='scope_waiting' else 'scope_missing_short'
        scope.empty_label=self.t('scope_outside' if frame is not None and frame.out_of_range else placeholder)
        scope.source_label='RF' if rf else 'AF'
        scope.setToolTip(self.t('scope_rf_help' if rf else 'scope_af')+'\n'+self.t(detail))
    def audio_status(self,index,status):
        self.audio_states[index]=status
        if status!='audio_running':self.af_frames[index]=None
        for ws in self.workspaces:
            if ws.index==index:
                if not self.preview and status!='audio_running' and self.rf_frames[index] is None:ws.fields['scope'].clear()
                ws.update_runtime()
    def toggle_audio(self,index):
        if self.preview:
            state=self.preview_values(index);state['scope_sample_running']=not state.get('scope_sample_running',True)
            for ws in self.workspaces:
                if ws.index==index:ws.update_sample_scope()
            self.sync_radios(index);return
        a=self.audio_inputs[index];p=self.store.data['profiles'][index]
        if a.source:a.stop()
        else:a.start(p.get('audio_in_id',''),p.get('audio_channel',0))
    def active_queries(self):return [q for q in self.findChildren(ModelQuery) if q.process]
    def settings_busy(self):
        return any(s.transport or s.workers for s in self.findChildren(RadioSession) if s not in self.sessions)
    def check_shutdown(self):
        if self.shutdown_pending and not self.ft_scope_workers and not any(s.transport or s.workers for s in self.sessions) and not any(m.process for m in self.managers) and not self.active_queries() and not self.settings_busy():
            if any(s.owned_tx or s.tx_requested for s in self.sessions):
                self.shutdown_pending=False
                self.cancel_update_exit(self.t('ptt_uncertain'))
                QTimer.singleShot(0,lambda:QMessageBox.warning(self,'PSDock',self.t('ptt_uncertain')))
            else:QTimer.singleShot(0,self.close)
    @staticmethod
    def ensure_on_screen(window):
        if not any(s.availableGeometry().intersects(window.frameGeometry()) for s in QApplication.screens()):
            area=QApplication.primaryScreen().availableGeometry();window.resize(min(window.width(),area.width()),min(window.height(),area.height()));window.move(area.topLeft())
    def closeEvent(self,event):
        if self.update_dialog and self.update_dialog.worker:
            self.update_dialog.reject();event.ignore();return
        if self.ft_scope_workers or any(s.transport or s.workers for s in self.sessions) or any(m.process for m in self.managers) or self.active_queries() or self.settings_busy():
            if not self.shutdown_pending and not self.save():
                self.cancel_update_exit(self.t('save_failed'));event.ignore();return
            self.shutdown_pending=True;event.ignore()
            for i in list(self.ft_scopes):self.stop_ft_scope(i)
            if self.settings and self.settings.tester:
                self.settings.tester.stopped.connect(self.check_shutdown)
                self.settings.tester.abort()
            for query in self.active_queries():query.cancel()
            for s,m in zip(self.sessions,self.managers):
                if s.transport:s.disconnect_radio()
                else:m.stop()
            self.check_shutdown();return
        if not self.save():
            if self.update_handoff:
                self.cancel_update_exit(self.t('save_failed'));event.ignore();return
            if QMessageBox.question(self,self.t('exit'),self.t('exit_without_save'))!=QMessageBox.Yes:event.ignore();return
        if self.update_handoff:
            if any(s.owned_tx or s.tx_requested for s in self.sessions):
                self.cancel_update_exit(self.t('ptt_uncertain'));event.ignore();return
            try:self.update_handoff()
            except Exception as error:
                self.shutdown_pending=False;self.cancel_update_exit(error);event.ignore();return
            self.update_handoff=None;self.update_failure=None
        self.timer.stop()
        for a in self.audio_inputs+self.mic_inputs:a.stop()
        QApplication.instance().removeEventFilter(self)
        for window in self.guide_windows.values():window.close()
        for ws in self.workspaces:ws.dispose()
        for dialog in [self.settings,self.hub]:
            if dialog:dialog.close()
        event.accept()

def main():
    prepare_font_environment()
    app=QApplication(sys.argv);app.setApplicationName('PSDock');app.setApplicationVersion(VERSION)
    try:load_fonts(app)
    except (OSError,ValueError,RuntimeError) as error:
        QMessageBox.critical(None,'PSDock',str(error)+'\nExtract the complete PSDock ZIP again.');return 1
    app.setStyleSheet(STYLE)
    store=Store()
    try:(store.root/'var').mkdir(parents=True,exist_ok=True)
    except OSError as exc:QMessageBox.critical(None,'PSDock',str(exc));return 1
    lock=QLockFile(str(store.root/'var'/'psdock.lock'))
    if not lock.tryLock(0):QMessageBox.warning(None,'PSDock','PSDock is already running.');return 1
    from .updater import recover
    try:
        recovered=recover(store.root)
        if recovered:QMessageBox.information(None,'PSDock','中断された更新を復元しました。 / Interrupted update restored.')
    except (OSError,ValueError,KeyError) as exc:
        QMessageBox.critical(None,'PSDock','更新の復元に失敗しました。 / Recovery failed: '+str(exc));return 1
    window=MainWindow(store);window.show()
    result=store.root/'var/update-result.json'
    if result.exists():
        import json
        try:
            data=json.loads(result.read_text(encoding='utf-8'))
            QTimer.singleShot(0,lambda:QMessageBox.information(window,'PSDock',('更新完了 / Update completed\n' if data['success'] else '更新失敗 / Update failed\n')+data['message']))
            result.unlink()
        except (OSError,ValueError,KeyError):pass
    return app.exec()
