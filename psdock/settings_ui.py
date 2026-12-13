"""PSRTTY settings structure adapted to three independent PSDock radios."""
from copy import deepcopy
import re
from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QTabWidget,QWidget,QFormLayout,
    QCheckBox,QLineEdit,QComboBox,QPushButton,QLabel,QDialogButtonBox,QColorDialog,QMessageBox,
    QGroupBox,QScrollArea,QSpinBox)
from .core import THEMES
from .radio import RadioSession,serial_inventory,MODEL_ADDRESSES
from .models import CATALOG,manufacturer
from .hamlib_dll import MODELS
from .hamlib import ModelQuery,server_arguments
from .audio import devices

CONNECTION_KEYS=('model','backend','port','baud','address','stop_bits','dtr_state','rts_state',
                 'hamlib_model','rigctld_mode','rigctld_path','rigctld_host','rigctld_port')

from .window_chrome import ThemedDialog as QDialog

def endpoint(p):
    if p.get('backend')=='hamlib' and p.get('rigctld_mode')!='managed':
        host=p.get('rigctld_host','127.0.0.1').lower();host='127.0.0.1' if host=='localhost' else host
        return ('tcp',host,p.get('rigctld_port',4532))
    return ('serial',p.get('port','').casefold())

class Settings(QDialog):
    def __init__(self,app):
        super().__init__(app);self.app=app;self.t=t=app.t;self.rows=[];self.inner_tabs=[];self.queries=[]
        self.working=deepcopy(app.store.data['profiles']);self.tested={};self.tester=None;self.test_index=None;self.test_success=False
        self.setWindowTitle(t('radio_settings'));self.resize(850,735)
        root=QVBoxLayout(self);root.addWidget(self.help(t('settings_note')))
        self.tabs=QTabWidget();root.addWidget(self.tabs,1)
        self.tabs.setCurrentIndex(app.store.data.get('active',0))
        for i,p in enumerate(self.working):
            page=QWidget();outer=QVBoxLayout(page);outer.setContentsMargins(6,6,6,6);inner=QTabWidget();outer.addWidget(inner)
            self.tabs.addTab(page,app.profile_label(i));self.inner_tabs.append(inner);f={};self.rows.append(f)
            self.basic(inner,f,p);self.radio(inner,f,p,i);self.audio(inner,f,p,'mic');self.audio(inner,f,p,'speaker')
            self.external(inner,p);self.advanced(inner,f,p,i)
            self.model_changed(i,initial=True)
            for key in CONNECTION_KEYS:
                field=f.get(key)
                if isinstance(field,QComboBox):field.currentTextChanged.connect(lambda _,n=i:self.invalidate(n))
                elif isinstance(field,QLineEdit):field.textChanged.connect(lambda _,n=i:self.invalidate(n))
                elif isinstance(field,QSpinBox):field.valueChanged.connect(lambda _,n=i:self.invalidate(n))
        self.tabs.setCurrentIndex(app.store.data.get('active',0))
        buttons=QDialogButtonBox();buttons.addButton(t('save'),QDialogButtonBox.AcceptRole);buttons.addButton(t('cancel'),QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self.commit);buttons.rejected.connect(self.reject);root.addWidget(buttons)
    def help(self,text):
        label=QLabel(text);label.setWordWrap(True);label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setStyleSheet('color:#aebdca;background:transparent;');return label
    def tab(self,inner,key):
        scroll=QScrollArea();scroll.setWidgetResizable(True);page=QWidget();layout=QVBoxLayout(page);layout.setSpacing(12)
        scroll.setWidget(page);inner.addTab(scroll,self.t(key));return layout
    def group(self,layout,key):
        group=QGroupBox(self.t(key));form=QFormLayout(group);form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.setHorizontalSpacing(16);form.setVerticalSpacing(10);layout.addWidget(group);return form
    def combo(self,items,value):
        c=QComboBox()
        for label,data in items:c.addItem(label,data)
        c.setCurrentIndex(max(0,c.findData(value)));return c
    def basic(self,inner,f,p):
        box=self.tab(inner,'settings_basic');form=self.group(box,'profile_settings')
        f['enabled']=QCheckBox(self.t('enabled'));f['enabled'].setChecked(p['enabled']);form.addRow(f['enabled'])
        f['name']=QLineEdit(p['name']);form.addRow(self.t('profile_name'),f['name'])
        form.addRow(self.help(self.t('profile_help')))
        form=self.group(box,'display_settings');f['theme']=self.combo([(self.t('theme.'+k),k) for k in THEMES],p['theme']);form.addRow(self.t('theme'),f['theme'])
        color=QPushButton(p['frequency_color']);f['frequency_color']=color;form.addRow(self.t('frequency_color'),color)
        sample=QLabel('014.074.000');sample.setMinimumHeight(60);sample.setAlignment(Qt.AlignCenter);form.addRow(sample)
        def render():sample.setStyleSheet(f'background:#080f15;color:{color.text()};font:28px "Noto Sans JP";padding:8px;')
        def choose():
            c=QColorDialog.getColor(QColor(color.text()),self,self.t('frequency_color'))
            if c.isValid():color.setText(c.name());render()
        color.clicked.connect(choose);render();reset=QPushButton(self.t('default_color'));reset.clicked.connect(lambda:(color.setText('#a9ded8'),render()));form.addRow(reset)
        box.addStretch()
    def radio(self,inner,f,p,index):
        box=self.tab(inner,'radio');form=self.group(box,'radio_connection')
        model=QComboBox();model.addItem(self.t('model_select'),'')
        for brand,names in CATALOG.items():
            model.addItem('── '+brand+' ──',None);model.model().item(model.count()-1).setEnabled(False)
            for name in names:model.addItem(name,name)
        if p['model'] and model.findData(p['model'])<0:model.addItem(p['model'],p['model'])
        model.setCurrentIndex(max(0,model.findData(p['model'])));f['model']=model;form.addRow(self.t('model'),model)
        port=QComboBox();port.setEditable(True);f['port']=port;self.fill_ports(port,p['port'])
        row=QHBoxLayout();row.addWidget(port,1);refresh=QPushButton(self.t('refresh_ports'));row.addWidget(refresh)
        refresh.clicked.connect(lambda:self.fill_ports(port,port.currentData() or port.currentText()));form.addRow(self.t('port'),row)
        baud=QComboBox();baud.addItems(['AUTO','4800','9600','19200','38400','57600','115200']);baud.setCurrentText(str(p['baud']));f['baud']=baud;form.addRow(self.t('baud'),baud)
        form.addRow(self.help(self.t('serial_help')))
        f['_backend_note']=self.help('');form.addRow(f['_backend_note'])
        form=self.group(box,'radio_specific')
        address=QLineEdit(p['address']);address.setMaxLength(2);f['address']=address;f['_address_label']=QLabel(self.t('address'));form.addRow(f['_address_label'],address)
        stop=self.combo([(self.t('backend_default'),'default'),('1','1'),('2','2')],p.get('stop_bits','default'));f['stop_bits']=stop;form.addRow(self.t('stop_bits'),stop)
        f['_ptt_note']=self.help('');form.addRow(self.t('ptt_method'),f['_ptt_note'])
        note=self.help('');f['_model_note']=note;form.addRow(note)
        f['option_1200']=QCheckBox(self.t('option_1200'));f['option_1200'].setChecked(p.get('option_1200',False));form.addRow(f['option_1200'])
        f['option_10g']=QCheckBox(self.t('option_10g'));f['option_10g'].setChecked(p.get('option_10g',False));form.addRow(f['option_10g'])
        def show_options():
            f['option_1200'].setVisible(model.currentData()=='IC-9100');f['option_10g'].setVisible(model.currentData()=='IC-905')
        model.currentIndexChanged.connect(show_options);show_options()
        form=self.group(box,'connection_check')
        row=QHBoxLayout();test=QPushButton(self.t('test'));test.clicked.connect(lambda:self.test_connection(index));row.addWidget(test)
        connect=QPushButton(self.t('save_connect'));connect.setEnabled(False);connect.clicked.connect(lambda:self.commit(connect_index=index));row.addWidget(connect)
        f['_connect']=connect;f['_test']=test;form.addRow(row)
        result=self.help(self.t('test_help'));f['_result']=result;form.addRow(result)
        box.addStretch();model.currentIndexChanged.connect(lambda _:self.model_changed(index))
    def fill_ports(self,combo,current):
        combo.blockSignals(True);combo.clear();combo.addItem('AUTO','AUTO');combo.addItem(self.t('select_port'),'')
        for port,description,_ in serial_inventory():combo.addItem(port+(' — '+description if description else ''),port)
        idx=combo.findData(current)
        if idx<0:combo.addItem(current+' — '+self.t('missing_port'),current);idx=combo.count()-1
        combo.setCurrentIndex(idx);combo.blockSignals(False)
    def audio(self,inner,f,p,side):
        key='audio_mic' if side=='mic' else 'audio_speaker';box=self.tab(inner,key);form=self.group(box,key)
        form.addRow(self.help(self.t('mic_route' if side=='mic' else 'speaker_route')))
        fields=[('mic_device','input','pc_mic'),('audio_out','output','radio_playback')] if side=='mic' else [('audio_in','input','radio_capture'),('speaker_device','output','pc_speaker')]
        for name,direction,label in fields:
            combo=QComboBox();combo.addItem(self.t('select_device'),'')
            for identity,description in devices(direction):combo.addItem(description,identity)
            identity=p.get(name+'_id','');idx=combo.findData(identity)
            if idx<0:combo.addItem(self.t('missing_device')+' / '+p.get(name,''),identity);idx=combo.count()-1
            combo.setCurrentIndex(idx);f[name]=combo;form.addRow(self.t(label),combo)
        if side=='speaker':
            channel=QSpinBox();channel.setRange(0,7);channel.setValue(p.get('audio_channel',0));f['audio_channel']=channel;form.addRow(self.t('audio_channel'),channel)
        form.addRow(self.help(self.t('audio_pending')))
        if side=='mic':form.addRow(self.help(self.t('radio_source_help')))
        if p.get('model')=='FT-891':form.addRow(self.help(self.t('ft891_audio')))
        box.addStretch()
    def external(self,inner,p):
        box=self.tab(inner,'external_connection');form=self.group(box,'hub_feature')
        form.addRow(self.help(self.t('hub_pending')));form.addRow(self.t('planned_ports'),QLabel(' / '.join(p.get('hub_ports',[])) or '—'))
        form.addRow(self.help(self.t('external_help')));box.addStretch()
    def advanced(self,inner,f,p,index):
        box=self.tab(inner,'advanced_settings');form=self.group(box,'operation_settings')
        f['allow_tx']=QCheckBox(self.t('allow_tx'));f['allow_tx'].setChecked(p.get('allow_tx',False));form.addRow(f['allow_tx'])
        for key,lo,hi,step,suffix in [('tx_timeout',10,600,10,' s'),('poll_ms',100,3000,100,' ms')]:
            spin=QSpinBox();spin.setRange(lo,hi);spin.setSingleStep(step);spin.setSuffix(suffix);spin.setValue(p[key]);f[key]=spin;form.addRow(self.t('poll_interval' if key=='poll_ms' else key),spin)
        for key in ('dtr_state','rts_state'):
            f[key]=self.combo([(self.t('backend_default'),'default'),('OFF','OFF'),('ON','ON')],p.get(key,'default'));form.addRow(key.upper(),f[key])
        form.addRow(self.help(self.t('modem_help')))
        form=self.group(box,'scope_ft710_settings')
        f['_ftdi_group']=form.parentWidget()
        f['ftdi_directory']=QLineEdit(p.get('ftdi_directory',''));form.addRow(self.t('ftdi_directory'),f['ftdi_directory'])
        serial=QComboBox();serial.setEditable(True);saved=p.get('scope_device_serial','');serial.addItem(saved,saved)
        f['scope_device_serial']=serial;form.addRow(self.t('scope_device_serial'),serial)
        scan=QPushButton(self.t('scope_devices_scan'));message=self.help('');form.addRow(scan);form.addRow(message)
        def list_scope_devices():
            from .ft710_scope import Ft710Scope
            from shiboken6 import isValid
            worker=Ft710Scope({'ftdi_directory':f['ftdi_directory'].text().strip(),'_inventory_only':True},self.app)
            self.app.ft_scope_workers.append(worker);scan.setEnabled(False)
            def show_devices(values):
                if not isValid(serial) or not isValid(message):return
                current=serial.currentText().strip();serial.clear();serial.addItem('','')
                for value in values:serial.addItem(value,value)
                serial.setEditText(current if current else values[0] if len(values)==1 else '')
                message.setText(self.t('scope_devices_count',n=len(values)))
            worker.inventoryReady.connect(show_devices)
            worker.stateReady.connect(lambda state:message.setText(self.t(state)) if isValid(message) else None)
            worker.finished.connect(lambda:scan.setEnabled(True) if isValid(scan) else None)
            worker.finished.connect(lambda w=worker:self.app.ft_scope_finished(-1,w));worker.start()
        scan.clicked.connect(list_scope_devices)
        form.addRow(self.help(self.t('scope_ft710_help')))
        form=self.group(box,'legacy_hamlib')
        backend=self.combo([(self.t('auto_backend'),'civ'),(self.t('bundled_hamlib'),'hamlib_dll'),(self.t('legacy_hamlib'),'hamlib')],p['backend']);f['backend']=backend;form.addRow(self.t('backend'),backend)
        form.addRow(self.help(self.t('legacy_help')))
        f['rigctld_mode']=self.combo([(self.t('ham_external'),'external'),(self.t('ham_managed'),'managed')],p.get('rigctld_mode','external'));form.addRow(self.t('ham_mode'),f['rigctld_mode'])
        f['rigctld_host']=QLineEdit(p.get('rigctld_host','127.0.0.1'));form.addRow(self.t('rigctld_host'),f['rigctld_host'])
        port=QSpinBox();port.setRange(1,65535);port.setValue(p.get('rigctld_port',4532+index*2));f['rigctld_port']=port;form.addRow(self.t('rigctld_port'),port)
        f['rigctld_path']=QLineEdit(p.get('rigctld_path',''));form.addRow('rigctld.exe',f['rigctld_path'])
        model=QComboBox();model.addItem(self.t('ham_model_select'),0)
        if p.get('hamlib_model'):model.addItem(p.get('hamlib_model_label','') or str(p['hamlib_model']),p['hamlib_model']);model.setCurrentIndex(1)
        f['hamlib_model']=model;form.addRow(self.t('ham_model'),model)
        query=ModelQuery(self);self.queries.append(query);query.busy.connect(lambda _:self.app.check_shutdown());fetch=QPushButton(self.t('ham_list'));form.addRow(fetch)
        fetch.clicked.connect(lambda:query.start(f['rigctld_path'].text()));query.ready.connect(lambda rows:self.load_models(model,rows));query.failed.connect(lambda message:self.message(message))
        f['hamlib_ptt']=self.combo([('NONE','NONE'),('CAT / RIG','RIG')],p.get('hamlib_ptt','NONE'));form.addRow(self.t('ham_ptt'),f['hamlib_ptt'])
        backend.currentIndexChanged.connect(lambda _:self.backend_changed(index));box.addStretch()
    def load_models(self,combo,rows):
        current=combo.currentData();combo.clear()
        for identity,label in rows:combo.addItem(str(identity)+' '+label,identity)
        combo.setCurrentIndex(max(0,combo.findData(current)))
    def model_changed(self,index,initial=False):
        f=self.rows[index];name=f['model'].currentData() or '';civ=manufacturer(name)=='ICOM'
        # Preserve an explicitly saved compatibility connection until the model changes.
        if not initial or f['backend'].currentData()!='hamlib':
            f['backend'].setCurrentIndex(f['backend'].findData('civ' if civ or not name else 'hamlib_dll'))
        if not initial and name in MODEL_ADDRESSES:f['address'].setText(MODEL_ADDRESSES[name])
        f['_address_label'].setVisible(civ);f['address'].setVisible(civ)
        f['_ptt_note'].setText('CI-V / CAT' if civ else 'Hamlib / CAT')
        f['_model_note'].setText(self.t('model_planned')+('\n'+self.t('ft891_audio') if name=='FT-891' else '')+'\n'+self.t('civ_model_help' if civ else 'ham_model_help'))
        f['_ftdi_group'].setVisible(name=='FT-710')
        self.backend_changed(index)
    def backend_changed(self,index):
        f=self.rows[index];backend=f['backend'].currentData();name=f['model'].currentData() or ''
        if backend!='hamlib':
            expected='civ' if manufacturer(name)=='ICOM' or not name else 'hamlib_dll'
            if backend!=expected:
                f['backend'].setCurrentIndex(f['backend'].findData(expected));return
        f['_backend_note'].setText(self.t('bundled_hamlib')+' 4.7.2' if backend=='hamlib_dll' else ('ICOM CI-V' if backend=='civ' else self.t('legacy_help')))
        for key in ('rigctld_mode','rigctld_host','rigctld_port','rigctld_path','hamlib_model','hamlib_ptt'):f[key].setEnabled(backend=='hamlib')
        self.invalidate(index)
    def invalidate(self,index):
        self.tested.pop(index,None)
        if index<len(self.rows) and '_connect' in self.rows[index]:self.rows[index]['_connect'].setEnabled(False)
    def capture(self):
        profiles=deepcopy(self.working)
        for p,f in zip(profiles,self.rows):
            for key,field in f.items():
                if key.startswith('_'):continue
                if isinstance(field,QCheckBox):value=field.isChecked()
                elif isinstance(field,QComboBox):
                    value=field.currentData()
                    if key=='baud':value=field.currentText();value=value if value=='AUTO' else int(value)
                    if key=='port':value=field.currentData() if field.currentIndex()>=0 and field.currentText()==field.itemText(field.currentIndex()) else field.currentText().strip()
                    if key=='scope_device_serial':value=field.currentText().strip()
                    if key in ('audio_in','audio_out','mic_device','speaker_device'):
                        p[key+'_id']=value or '';value=(p.get(key,'') if str(value or '')==p.get(key+'_id') and self.t('missing_device')+' / ' in field.currentText() else field.currentText()) if value else ''
                    if key=='hamlib_model':p['hamlib_model_label']=field.currentText()
                elif isinstance(field,QSpinBox):value=field.value()
                else:value=field.text().strip()
                p[key]=value
            p['port']=p['port'].upper();p['address']=p['address'].upper()
            if p['backend']=='hamlib_dll':p['hamlib_model']=MODELS.get(p['model'],0);p['hamlib_model_label']=p['model']
        return profiles
    def validate(self,profiles,connect_index=None):
        used=set()
        for i,p in enumerate(profiles):
            if p['backend']=='civ' and not re.fullmatch('[0-9A-F]{2}',p['address']):raise ValueError(self.t('invalid_address'))
            if p['port'] and p['port']!='AUTO' and not re.fullmatch('COM[1-9][0-9]*',p['port']):raise ValueError(self.t('invalid_port'))
            e=endpoint(p)
            if p['enabled'] and (e[0]=='tcp' or (p['port'] and p['port']!='AUTO')):
                if e in used:raise ValueError(self.t('duplicate_port'))
                used.add(e)
            if connect_index==i:
                if not p['enabled']:raise ValueError(self.t('enable_before_connect'))
                if not p['model']:raise ValueError(self.t('model_select'))
                if p['backend']=='hamlib_dll':
                    if p['model'] not in MODELS:raise ValueError(self.t('model_select'))
                    if p['port'] in ('','AUTO') or p['baud']=='AUTO':raise ValueError(self.t('ham_explicit_serial'))
                elif p['backend']=='civ' and not p['port']:raise ValueError(self.t('invalid_port'))
                elif p['backend']=='hamlib' and p.get('rigctld_mode')=='managed':server_arguments(p)
    def message(self,message):QMessageBox.warning(self,self.t('error'),str(message))
    def fingerprint(self,p):return tuple(p.get(k) for k in CONNECTION_KEYS)
    def test_connection(self,index):
        if self.app.preview:self.message(self.t('preview_safe'));return
        if self.tester and (self.tester.transport or self.tester.workers):return
        try:profiles=self.capture();self.validate(profiles,index)
        except ValueError as exc:self.message(exc);return
        p=profiles[index];f=self.rows[index]
        if p['backend']=='hamlib' and p.get('rigctld_mode')=='managed':self.message(self.t('ham_test_managed'));return
        if any((s.workers and not s.transport) or (s.transport and (i==index or endpoint(s.config)==endpoint(p) or p['port']=='AUTO')) for i,s in enumerate(self.app.sessions)):
            self.message(self.t('already_connected'));return
        self.invalidate(index);self.test_index=index;self.test_success=False;self.test_fingerprint=self.fingerprint(p)
        p['allow_tx']=False;p['_test_only']=True;self.tester=RadioSession(self);self.tester.config=deepcopy(p)
        self.tester.changed.connect(self.test_changed);self.tester.error.connect(lambda text:f['_result'].setText(text))
        self.tester.stopped.connect(self.test_stopped);self.tester.stopped.connect(self.app.check_shutdown);self.tester.status.connect(self.test_status)
        f['_result'].setText(self.t('connecting'));f['_test'].setEnabled(False);self.tester.connect_radio(p)
    def test_changed(self,state):
        if 'frequency' in state:self.rows[self.test_index]['_result'].setText(self.t('test_ok')+f" / {state['frequency']/1e6:.6f} MHz")
    def test_status(self,status):
        if status=='online':self.test_success=True;QTimer.singleShot(0,self.tester.abort)
    def test_stopped(self):
        if not self.tester or self.tester.workers:return
        i=self.test_index;f=self.rows[i];f['_test'].setEnabled(True)
        if self.test_success and self.fingerprint(self.capture()[i])==self.test_fingerprint:
            self.tested[i]=self.test_fingerprint;f['_connect'].setEnabled(True)
    def commit(self,connect_index=None):
        if self.tester and (self.tester.transport or self.tester.workers):self.message(self.t('test_running'));return
        try:
            profiles=self.capture();self.validate(profiles,connect_index)
            if connect_index is not None and self.tested.get(connect_index)!=self.fingerprint(profiles[connect_index]):raise ValueError(self.t('test_help'))
        except ValueError as exc:self.message(exc);return
        if self.app.commit_profiles(profiles):
            self.accept()
            if connect_index is not None:QTimer.singleShot(0,lambda:self.app.connect_radio(connect_index))
    def done(self,result):
        self.test_success=False
        for q in self.queries:q.cancel()
        if self.tester:self.tester.abort()
        super().done(result)
