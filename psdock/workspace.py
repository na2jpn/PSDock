from PySide6.QtCore import Qt,QByteArray,QTimer,QPoint,QRect
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,QButtonGroup,QFrame,QDial,QSlider,QInputDialog,QDoubleSpinBox,QDialog,QFormLayout,QDialogButtonBox,QSpinBox,QLineEdit,QSizePolicy,QLayout)
from .core import PARTS,COMPACT,DEFAULT_VISIBLE,THEMES
from .widgets import Frequency,PartDock
from .tuning_dial import TuningDial
from .panel_layout import PanelCanvas,cell_size,CELL_W,CELL_H,GAP
from .panel_controls import ChoiceButtons,NumberControl
from .scope import AudioScope
from .radio import MODE_CODES,HAMLIB_MODES
from .controls import PREVIEW_DEFAULTS,SPECS,make_controls,make_preview_media
from .model_caps import BANDS,available_bands,available_modes,choice_options,meter_values,max_power,facts
from .meters import MeterPanel

from .window_chrome import ThemedDialog as QDialog

class Workspace(PanelCanvas):
    def __init__(self,app,index,compact=False):
        super().__init__();self.app=app;self.index=index;self.compact=compact;self.t=app.t;self.preview=app.preview;self.control_kinds={};self.disposing=False
        self.p=app.store.data['profiles'][index];self.docks={};self.fields={};self.syncing=False
        self.setObjectName('panel_canvas');self.setAttribute(Qt.WA_StyledBackground,True);self.setStyleSheet('QWidget#panel_canvas {background:#15202b;}')
        layout=self.p['layouts'].get(self.layout_key(),{});self.legacy_state=layout.get('legacy_state',layout.get('state',''))
        self.regions={k:('left' if k in ('scope','frequency','dial','band','mode','meter','rx','levels') else 'right') for k in PARTS}
        self.init_surfaces()
        visible=layout.get('visible',COMPACT if compact else (PARTS if self.preview else DEFAULT_VISIBLE))
        for key in PARTS:self.docks[key]=PartDock(key,self.make_body(key),self)
        self.sync()
        self.place_initial(visible)
        panels=layout.get('panels',{})
        for key,d in self.docks.items():
            saved=panels.get(key,{})
            rect=saved.get('rect')
            if isinstance(rect,list) and len(rect)==4 and all(isinstance(v,(int,float)) for v in rect):
                x,y,w,h=[max(0,min(30000,int(v))) for v in rect]
                if not compact:
                    region=saved.get('region')
                    if region not in ('left','right'):
                        region='left' if x+w<=3*CELL_W-GAP else 'right'
                        if region=='right':x=max(0,x-3*CELL_W)
                    self.set_region(key,region)
                d.setGeometry(x,y,max(80,w),max(40,h))
            d.setVisible(key in visible)
            if key in layout.get('folded',[]):d.collapse()
        for key,geo in layout.get('floating',{}).items():
            if key not in self.docks:continue
            d=self.docks[key];d.setFloating(True)
            if d.isFloating():
                d.restoreGeometry(QByteArray.fromBase64(geo.encode()));app.ensure_on_screen(d)
        order=layout.get('z_order',list(PARTS))
        for key in order:
            if key in self.docks and not self.docks[key].isFloating():self.docks[key].raise_()
        self.sync();self.update_extent()
        if self.preview:self.update_sample_scope()
        for d in self.docks.values():d.visibilityChanged.connect(lambda _:self.update_extent())
    def layout_key(self):return ('preview_' if self.preview else '')+('compact' if self.compact else 'single')
    def values(self):return self.app.preview_values(self.index) if self.preview else self.p
    def label(self):return self.app.profile_label(self.index)
    def band_values(self):return available_bands(self.p) if self.p.get('model') else (BANDS if self.preview else {})
    def mode_values(self):
        values=available_modes(self.p) or (['LSB','USB','CW','CW-R','RTTY','RTTY-R','AM','FM','DV','USB-D'] if self.preview else list(MODE_CODES))
        s=self.app.sessions[self.index]
        if s.online and not self.preview:
            values=[v for v in values if v in MODE_CODES or v=='USB-D' and self.p.get('model')=='IC-7300'] if self.p['backend']=='civ' else [v for v in values if HAMLIB_MODES.get(v,v) in s.capabilities.get('modes',set())]
        return values
    def update_sample_scope(self):
        if not self.preview:return
        import numpy as np
        scope=self.fields['scope'];scope.sample=True
        if not self.values().get('scope_sample_running',True):scope.clear();scope.empty_label=self.t('sample_short');return
        f=np.linspace(0,5000,256);v=-95+65*np.exp(-((f-1200)/80)**2)+45*np.exp(-((f-2200)/100)**2);scope.set_data(f,v,10000)
    def make_body(self,key):
        widget=QWidget();widget.setObjectName('part_body_'+key);widget.owner=self;box=QVBoxLayout(widget);box.setContentsMargins(6,3,6,14);box.setSpacing(2);box.setSizeConstraint(QLayout.SetNoConstraint)
        if key=='scope':
            scope=AudioScope(THEMES[self.p['theme']][1]);scope.empty_label=self.t('no_input');scope.setToolTip(self.t('scope_af'));scope.frequency=self.p['frequency'];scope.mode=self.p['mode'];scope.center=self.p.get('scope_center',scope.frequency);scope.follow=self.p.get('scope_mode')!='fixed';scope.span=self.p.get('scope_span',10000)
            scope.absoluteTune.connect(self.set_frequency);scope.stepped.connect(self.adjust);box.addWidget(scope,1);self.fields['scope']=scope
            from .scope_controls import ScopeControls
            controls=ScopeControls(self.t);self.fields['scope_width']=controls;self.fields['scope_follow']=controls.follows
            controls.sourceChanged.connect(lambda value:self.app.select_scope_source(self.index,value))
            def set_follow(value):
                if scope.rf:
                    self.app.sessions[self.index].set_scope_option('mode',0 if value=='follow' else 1)
                else:
                    scope.follow=value=='follow';scope.center=scope.frequency;self.p['scope_mode']=value;self.p['scope_center']=scope.center;scope.update()
            def set_span(value):
                if scope.rf:self.app.sessions[self.index].set_scope_option('span',value)
                else:scope.span=value;self.p['scope_span']=value;scope.update()
            controls.modeChanged.connect(set_follow);controls.widthChanged.connect(set_span);box.addWidget(controls)
        elif key=='frequency':
            display=QFrame();display.setObjectName('frequency_display');display.setStyleSheet('QFrame#frequency_display {background:#080f15;border-radius:4px;}');inside=QVBoxLayout(display);inside.setContentsMargins(6,4,6,4);inside.setSpacing(2)
            line=QHBoxLayout();self.fields['rx_badge']=QLabel('RX');self.fields['tx_badge']=QLabel('TX')
            for badge in [self.fields['rx_badge'],self.fields['tx_badge']]:badge.setAlignment(Qt.AlignCenter);badge.setFixedSize(42,27);line.addWidget(badge)
            line.addStretch();mode=QPushButton(self.p['mode']);mode.setProperty('panelButton',True);mode.setFixedWidth(65);mode.clicked.connect(self.choose_mode);line.addWidget(mode);self.fields['mode']=mode;inside.addLayout(line)
            freq=Frequency(self);freq.setAlignment(Qt.AlignCenter);freq.setStyleSheet(f'background:transparent;color:{self.p["frequency_color"]};border:0;');freq.setToolTip(self.t('freq_hint'));freq.clicked.connect(self.enter_frequency);inside.addWidget(freq,1);self.fields['frequency']=freq
            box.addWidget(display,1)
        elif key in ('band','mode'):
            values=self.band_values() if key=='band' else self.mode_values();choices=ChoiceButtons([(v,v) for v in values]);box.addWidget(choices);box.addStretch(1)
            choices.changed.connect((lambda b:self.set_frequency(self.band_values()[b])) if key=='band' else self.set_mode);self.fields['bands' if key=='band' else 'modes']=choices
            if key=='band' and not values:
                label=QLabel(self.t('model_select'));label.setWordWrap(True);box.insertWidget(0,label)
        elif key=='dial':
            row=QHBoxLayout();row.setContentsMargins(0,0,0,0);row.setSpacing(4);dial=TuningDial();dial.setObjectName('main_dial');dial.setMinimumSize(90,90);dial.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding);dial.setToolTip(self.t('dial_hint'));dial.stepped.connect(self.adjust);row.addWidget(dial,1);steps=QVBoxLayout();steps.setSpacing(2);self.fields['steps']=QButtonGroup(self)
            for value in [1,10,100,1000,10000]:
                b=QPushButton(f'{value}Hz' if value<1000 else f'{value//1000}kHz');b.setCheckable(True);b.setProperty('panelButton',True);b.setFixedSize(54,23);self.fields['steps'].addButton(b,value);b.clicked.connect(lambda checked=False,v=value:self.set_step(v));steps.addWidget(b)
            row.addLayout(steps);box.addLayout(row,1);self.fields['dial']=dial
        elif key=='meter':
            meters=MeterPanel();box.addWidget(meters,1);self.fields['meters']=meters
            meters.gauges['ALC'].setToolTip(self.t('alc_hint'))
        elif key=='connection':
            label=QLabel();label.setWordWrap(True);box.addWidget(label);self.fields['connection_status']=label
            connect=QPushButton(self.t('connect'));connect.setProperty('panelButton',True);connect.setSizePolicy(QSizePolicy.Maximum,QSizePolicy.Fixed);connect.clicked.connect(lambda:self.app.connect_radio(self.index));box.addWidget(connect);self.fields['connect']=connect
            error=QLabel();error.setWordWrap(True);error.setStyleSheet('color:#e8b69a');box.addWidget(error);self.fields['connection_error']=error;box.addStretch()
        elif key=='sstv':
            from .media_ui import ImagePanel
            panel=ImagePanel(self);box.addWidget(panel);self.fields['sstv_panel']=panel
        elif key=='atv':
            from .media_ui import VideoPanel
            panel=VideoPanel(self);box.addWidget(panel);self.fields['video_panel']=panel
        elif key in ['cw','ft8','rtty','dstar']:make_preview_media(self,key,box)
        elif key in ('audioin','audioout'):
            mic=key=='audioin'
            names=[('pc_mic','mic_device'),('radio_playback','audio_out')] if mic else [('radio_capture','audio_in'),('pc_speaker','speaker_device')]
            for label,setting in names:
                value=QLabel(self.t(label)+': '+(self.p.get(setting,'') or '—'));value.setWordWrap(True);box.addWidget(value)
            settings=QPushButton(self.t('audio_settings'));settings.setProperty('panelButton',True);settings.setSizePolicy(QSizePolicy.Maximum,QSizePolicy.Fixed);box.addWidget(settings);settings.setToolTip(self.t('audio_pending'))
            def open_audio(m=mic):
                self.app.open_settings();self.app.settings.tabs.setCurrentIndex(self.index);self.app.settings.inner_tabs[self.index].setCurrentIndex(2 if m else 3)
            settings.clicked.connect(open_audio);box.addStretch()
        elif key in SPECS or key=='ptt':
            make_controls(self,key,box)
            if key=='vfo' and self.p.get('model')=='IC-7300':
                other=QLabel('—');other.setToolTip(self.t('other_vfo'));box.insertWidget(max(0,box.count()-2),other);self.fields['other_frequency']=other
        for button in widget.findChildren(QPushButton):
            button.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed);button.setProperty('panelButton',True)
        return widget

    def control_changed(self,key,value):
        if self.syncing or value is None:return
        if self.preview:
            state=self.app.preview_values(self.index);state[key]=value
            if key=='rit_clear':state['rit_offset']=0;state['xit_offset']=0
            if key=='vfo_copy':state['vfo_b_frequency']=state['frequency']
            if key=='tune':state['tune_count']=state.get('tune_count',0)+1
            for group,specs in SPECS.items():
                if any(s[0]==key and s[2]=='action' for s in specs):self.app.statusBar().showMessage(self.t('sample_short')+' / '+key.upper()+' ✓',1500)
            self.app.sync_radios(self.index);return
        session=self.app.sessions[self.index]
        if key=='ptt':session.set_ptt(value)
        else:session.command(key,value)
    def set_frequency(self,value):
        value=max(1,min(99_999_999_999,int(value)));session=self.app.sessions[self.index]
        if self.preview:self.app.preview_values(self.index)['frequency']=value
        elif session.online:session.command('frequency',value)
        else:self.p['frequency']=value
        self.app.sync_radios(self.index)
    def adjust(self,count):
        current=self.values()['frequency'] if self.preview else (self.app.sessions[self.index].target_frequency or self.p['frequency'])
        self.set_frequency(current+count*self.values()['step'])
    def set_mode(self,value):
        session=self.app.sessions[self.index]
        if self.preview:self.app.preview_values(self.index)['mode']=value
        elif session.online:session.command('mode',value)
        else:self.p['mode']=value
        self.app.sync_radios(self.index)
    def set_step(self,value):
        self.values()['step']=value;self.app.sync_radios(self.index)
    def enter_frequency(self):
        dialog=QDialog(self);dialog.setWindowTitle(self.t('frequency_entry'));layout=QFormLayout(dialog);band=QComboBox();band.addItem(self.t('band_select'));entry_bands=self.band_values();band.addItems([b+' MHz' for b in entry_bands]);layout.addRow(self.t('part.band'),band)
        value=QDoubleSpinBox();value.setDecimals(6);value.setRange(.000001,99999.999999);value.setValue(self.values()['frequency']/1e6);value.setSuffix(' MHz');layout.addRow(self.t('frequency_mhz'),value)
        band.currentIndexChanged.connect(lambda i:value.setValue(list(entry_bands.values())[i-1]/1e6) if i>0 else None)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addRow(buttons)
        if dialog.exec()==QDialog.Accepted:self.set_frequency(round(value.value()*1e6))
    def choose_mode(self):
        dialog=QDialog(self,Qt.Popup);dialog.setWindowTitle(self.t('part.mode'));box=QVBoxLayout(dialog)
        choices=ChoiceButtons([(m,m) for m in self.mode_values()]);choices.setValue(self.values()['mode']);box.addWidget(choices)
        choices.changed.connect(lambda value:(self.set_mode(value),dialog.accept()))
        dialog.resize(260,120);dialog.move(self.fields['mode'].mapToGlobal(QPoint(0,self.fields['mode'].height())));self.app.ensure_on_screen(dialog);dialog.exec()
    def sync(self):
        data=self.values();hz=data['frequency'];self.fields['frequency'].setText(f'{hz//1000000:03d}.{hz//1000%1000:03d}.{hz%1000:03d}')
        self.fields['mode'].setText(data['mode']);self.fields['scope'].frequency=hz;self.fields['scope'].mode=data['mode'];self.fields['scope'].update()
        self.fields['modes'].setValue(data['mode'])
        for b in self.fields['steps'].buttons():b.setChecked(self.fields['steps'].id(b)==data['step'])
        current=next((b for b,fr in self.band_values().items() if abs(hz-fr)<(500000 if fr<30e6 else 4e6 if fr<500e6 else 60e6)),None)
        self.fields['bands'].setValue(current);self.update_runtime()
    def update_runtime(self):
        session=self.app.sessions[self.index];state=self.values() if self.preview else session.state
        status=self.app.connection_states[self.index];connected=session.online and not session.closing
        button=self.fields['connect'];button.setEnabled(True);button.setText(self.t('disconnect' if (state.get('connected') if self.preview else session.transport or self.app.managers[self.index].process) else 'connect'))
        self.fields['connection_status'].setText(self.t('sample_short')+' / '+self.t('online' if state.get('connected') else 'offline') if self.preview else self.t(status)+(' / '+self.p['model'] if self.p['model'] else ''));self.fields['connection_error'].setText('' if self.preview else self.app.connection_errors[self.index])
        valid=bool(state.get('connected')) if self.preview else connected and 'ptt' in state
        for key,on,color in [('rx_badge',valid and state.get('ptt') is False,'#70df9b'),('tx_badge',valid and state.get('ptt') is True,'#ff6262')]:
            self.fields[key].setStyleSheet(f'color:{color if on else "#8a949e"};border:1px solid {color if on else "#52606c"};border-radius:3px;font-size:17px;font-weight:700;background:#080f15;')
        scope=self.fields['scope']
        self.app.configure_scope_controls(self)
        self.syncing=True
        try:
            for widget,key in self.fields.get('radio_controls',[]):
                capable=session.supports(key,True);physical=self.physical_control(key)
                if isinstance(widget,ChoiceButtons) and key in ('preamp','attenuator','agc'):widget.setOptions(choice_options(self.p,key,session,self.preview))
                # Hide absent physical features and known unsupported backend commands.
                known=session.online and (session.capabilities or self.p['backend']=='civ')
                visible=self.preview or physical
                widget.parentWidget().setVisible(visible)
                enabled=self.preview or connected and capable
                if key=='bandwidth' and not self.preview and state.get('mode')=='FM':enabled=False
                if key in ('ptt','tune') and not self.preview:
                    busy=session.owned_tx or session.tx_requested
                    enabled=enabled and ((key=='ptt' and busy) or
                        (not busy and session.config.get('allow_tx',False) and state.get('ptt') is False))
                widget.setEnabled(enabled);widget.setToolTip(self.t('sample_only') if self.preview else self.t('offline') if not connected else self.t('vfo_write_only') if key=='vfo' and self.p.get('model')=='IC-7300' else self.t(session.control_status(key)) if session.control_status(key) else '')
                if connected and not self.preview and key in ('ptt','tune') and capable:
                    reason=('tx_busy' if busy and key=='tune' else '' if busy else
                            'tx_permission_hint' if not session.config.get('allow_tx') else
                            'ptt_unknown' if 'ptt' not in state else 'tx_busy' if state['ptt'] is not False else '')
                    widget.setToolTip(self.t(reason) if reason else '')
                    if key=='ptt':
                        widget.setText('PTT' if not reason else self.t(reason+'_short'))
                elif key=='ptt':widget.setText('PTT')
                kind=self.control_kinds[key];default=50 if kind=='percent' else False if kind=='toggle' else None
                value=state.get(key,default) if self.preview else state.get(key)
                if isinstance(widget,QPushButton) and widget.isCheckable():
                    widget.setChecked(bool(value) or key=='ptt' and not self.preview and session.tx_requested)
                    if key=='ptt':widget.setStyleSheet('QPushButton:checked {background:#542c2b;color:#ff6767;border-color:#f27d70;}' )
                elif isinstance(widget,ChoiceButtons):widget.setValue(value)
                elif isinstance(widget,NumberControl):
                    if key=='bandwidth' and self.p.get('model')=='IC-7300':
                        from .civ7300 import bandwidths
                        widths=bandwidths(state.get('mode',self.p['mode']))
                        if widths:
                            widget.slider.blockSignals(True);widget.slider.setRange(widths[0],widths[-1]);widget.slider.blockSignals(False)
                    widget.setValue(value)
                    if key in ('cw_pitch','rit_offset','xit_offset'):
                        f=facts(self.p);lo,hi=f.get('cw_pitch',[300,1000]) if key=='cw_pitch' else [-f.get('max_rit' if key=='rit_offset' else 'max_xit',9999),f.get('max_rit' if key=='rit_offset' else 'max_xit',9999)]
                        if hi>lo:widget.slider.setRange(lo,hi)
                elif isinstance(widget,QLineEdit) and not widget.hasFocus():widget.setText(str(value or ''))
            for group in list(SPECS)+['ptt']:
                note=self.fields.get('unavailable_'+group)
                if note:
                    body=self.docks[group].widget();shown=any(not widget.parentWidget().isHidden() for widget,key in self.fields.get('radio_controls',[]) if body.isAncestorOf(widget))
                    note.setVisible(not shown)
        finally:self.syncing=False
        if 'other_frequency' in self.fields:
            hz=state.get('other_frequency');self.fields['other_frequency'].setText('—' if hz is None else f'{hz/1e6:.6f} MHz')
        vals=meter_values(self.p,state,self.preview);gauges=self.fields['meters'].gauges
        gauges['S'].set_reading(vals['s_db']);gauges['PWR'].set_reading(vals['pwr_w'],max_power(self.p,state.get('frequency',self.p['frequency'])) or (100 if self.preview else None));gauges['SWR'].set_reading(vals['swr'])
        audio=(state.get('mic_level',0) if self.preview else self.app.mic_levels[self.index])
        gauges['ALC'].set_reading(vals['alc'],audio=audio)
        for b in self.fields['modes'].buttons():b.setVisible(b.property('choiceValue') in self.mode_values())
    def physical_control(self,key):
        return self.app.sessions[self.index].physical(key,self.p)
    def snapshot(self):
        if not self.fields['scope'].rf:self.p['scope_center']=self.fields['scope'].center
        panels={}
        for k,d in self.docks.items():
            r=d.docked_rect if d.isFloating() and d.docked_rect else d.geometry()
            if d.folded:r=QRect(r.topLeft(),d.expanded_size)
            panels[k]={'rect':[r.x(),r.y(),r.width(),r.height()],'region':self.regions.get(k,'right')}
        result=dict(format='canvas-035',panels=panels,visible=[k for k,d in self.docks.items() if not d.isHidden()],folded=[k for k,d in self.docks.items() if d.folded],floating={k:bytes(d.saveGeometry().toBase64()).decode() for k,d in self.docks.items() if d.isFloating()},z_order=[d.key for parent in ([self] if self.compact else [self.left_canvas,self.right_canvas]) for d in parent.children() if isinstance(d,PartDock) and not d.isFloating()])
        if self.legacy_state:result['legacy_state']=self.legacy_state
        return result
    def dispose(self):
        self.disposing=True
        if 'video_panel' in self.fields:self.fields['video_panel'].stop()
        for d in self.docks.values():d.hide()
