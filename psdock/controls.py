"""UI control definitions. Preview values never enter RadioSession.state."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor,QPainter,QPen
from PySide6.QtWidgets import QWidget,QLabel,QPushButton,QComboBox,QSlider,QSpinBox,QHBoxLayout,QVBoxLayout,QLineEdit,QFrame

PREVIEW_DEFAULTS=dict(frequency=7100000,mode='LSB',step=100,af=50,rf_gain=70,sql=10,rf_power=25,
    ptt=False,s_meter=-12,pwr_w=4.2,swr=1.2,alc=.25,preamp=0,agc=1,cw_pitch=700,rit_offset=0,xit_offset=0)

# (name, label, kind, data): percent / numeric units are explicit.
SPECS={
 'tune':[('tune','TUNE','action',None),('tuner','TUNER','toggle',None),('antenna','ANT','combo',[('1',1),('2',2),('3',3),('4',4)])],
 'monitor':[('monitor','MONI','toggle',None),('monitor_level','MONI','percent',None)],
 'breakin':[('breakin','BK-IN','combo',[('OFF',0),('SEMI',1),('FULL',2)])],
 'rx':[('ip_plus','IP+','toggle',None),('preamp','P.AMP','combo',[('OFF',0),('1',1),('2',2)]),('attenuator','ATT','choice',None),('agc','AGC','combo',[('FAST',1),('MID',2),('SLOW',3)])],
 'noise':[('nb','NB','toggle',None),('nb_level','NB','percent',None),('nr','NR','toggle',None),('nr_level','NR','percent',None)],
 'tx':[('comp','COMP','toggle',None),('comp_level','COMP','percent',None),('tbw','TBW','combo',[('WIDE','wide'),('MID','mid'),('NAR','narrow')])],
 'levels':[('af','AF','percent',None),('rf_gain','RF GAIN','percent',None),('sql','SQL','percent',None),('rf_power','RF POWER','percent',None),('cw_pitch','CW PITCH','number',(300,1000,' Hz'))],
 'filter':[('filter','FILTER','combo',[('FIL1',1),('FIL2',2),('FIL3',3)]),('bandwidth','WIDTH','number',(50,12000,' Hz')),('filter_set','SET','action',None)],
 'notch':[('notch','NOTCH','combo',[('OFF','off'),('MN','mn'),('AN','an')]),('notch_freq','MN','number',(0,5000,' Hz'))],
 'rit':[('rit','RIT','toggle',None),('rit_offset','RIT','number',(-9999,9999,' Hz')),('xit','ΔTX','toggle',None),('xit_offset','ΔTX','number',(-9999,9999,' Hz')),('rit_clear','CLEAR','action',None)],
 'vfo':[('split','SPLIT','toggle',None),('duplex','DUP','combo',[('OFF','off'),('+','+'),('−','-')]),('vfo','VFO','combo',[('A','VFOA'),('B','VFOB')]),('vfo_copy','A=B','action',None)],
 'tone':[('tone','TONE','toggle',None),('tone_freq','TONE','number',(600,2541,' ×0.1 Hz')),('dtcs','DTCS','toggle',None),('dtcs_code','DTCS','number',(0,777,'')),('vsc','VSC','toggle',None)],
}


def make_controls(ws,key,box):
    from .panel_controls import ChoiceButtons,NumberControl
    from .model_caps import facts,choice_options
    from PySide6.QtWidgets import QSizePolicy
    specs=[('ptt','PTT','toggle',None)] if key=='ptt' else list(SPECS[key])
    if ws.p.get('model')=='IC-7300':
        specs=[s for s in specs if s[0] not in ('filter_set','xit_offset','duplex','dtcs','dtcs_code','vsc','antenna')]
        specs=[(n,l,'percent',None) if n=='notch_freq' else (n,l,k,d) for n,l,k,d in specs]
    if key=='noise' and ws.p.get('model') in ('TS-590SG','TS-890S'):
        specs=[(n,l,'combo',[('OFF',0),('NR1',1),('NR2',2)]) if n=='nr' else (n,l,k,d) for n,l,k,d in specs]
        if 'NB2' in facts(ws.p).get('set_funcs',[]):specs.insert(2,('nb2','NB2','toggle',None))
    for name,label,kind,data in specs:
        if key=='vfo' and name=='vfo':
            separator=QFrame();separator.setObjectName('vfo_separator');separator.setFrameShape(QFrame.HLine);separator.setFixedHeight(1)
            separator.setStyleSheet('background:#536579;border:0;');box.addWidget(separator);ws.fields['vfo_separator']=separator
        container=QWidget();row=QHBoxLayout(container);row.setContentsMargins(0,0,0,0);row.setSpacing(4);box.addWidget(container)
        if kind in ('toggle','action'):
            widget=QPushButton(label);widget.setProperty('panelButton',True);widget.setCheckable(kind=='toggle');widget.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed);widget.setMinimumWidth(56);widget.setFixedHeight(27);row.addWidget(widget);row.addStretch(1)
            widget.clicked.connect(lambda checked=False,n=name,k=kind:ws.control_changed(n,checked if k=='toggle' else True))
        elif kind in ('combo','choice'):
            title=QLabel(label);title.setFixedWidth(35 if key=='rx' else 45)
            if key=='rx':
                title.ensurePolished();font=title.font();font.setStretch(100);title.setFont(font)
            row.addWidget(title)
            options=choice_options(ws.p,name,preview=ws.preview) if name in ('preamp','attenuator','agc') else data
            if name=='antenna':options=[('ANT'+str(i),i) for i in facts(ws.p).get('antennas',[])]
            widget=ChoiceButtons(options or [],compact_row=(key=='rx'));row.addWidget(widget,1);widget.changed.connect(lambda value,n=name:ws.control_changed(n,value))
        else:
            title=QLabel(label);title.setFixedWidth(65);row.addWidget(title)
            lo,hi,unit=(0,100,'%') if kind=='percent' else data
            widget=NumberControl(lo,hi,' Hz' if name=='tone_freq' else unit)
            if name=='tone_freq':widget.display_scale=.1
            row.addWidget(widget,1);widget.changed.connect(lambda value,n=name:ws.control_changed(n,value))
            ws.fields['level_'+name]=(widget.slider,widget.label)
        widget.setObjectName('control_'+name);ws.fields.setdefault('radio_controls',[]).append((widget,name));ws.control_kinds[name]=kind
        if name=='ptt':ws.fields['ptt']=widget
    unavailable=QLabel(ws.t('unsupported_short'));unavailable.setWordWrap(True);unavailable.hide();box.addWidget(unavailable);ws.fields['unavailable_'+key]=unavailable
    box.addStretch(1)


class SkimmerSample(QWidget):
    """Small static sample: vertical RF axis and RX marker. No decoder."""
    def __init__(self,ws,kind):
        super().__init__();self.ws=ws;self.kind=kind;self.setMinimumSize(260,180)
    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),QColor('#0b141e'));p.setPen(QColor('#b5cedc'))
        if not self.ws.preview or not self.ws.values().get(self.kind+'_sample_enabled',True):p.drawText(10,30,self.ws.t('no_decoder'));return
        p.drawText(8,20,self.ws.t('sample_short'))
        hz=self.ws.values()['frequency'];h=self.height();p.setPen(QPen(QColor('#405769'),1));p.drawLine(88,30,88,h-12)
        for j,(call,text) in enumerate([('TEST-A','CQ TEST'),('TEST-B','SAMPLE'),('TEST-C','DEMO')]):
            y=55+j*45;p.setPen(QColor('#97c9a5'));p.drawText(4,y,f'{(hz+(1-j)*400)/1e6:.4f}');p.drawText(98,y,call+'  '+text)
        p.setPen(QPen(QColor('#f3d18a'),2));p.drawLine(0,100,self.width(),100);p.drawText(self.width()-30,94,'RX')


def make_preview_media(ws,key,box):
    from PySide6.QtWidgets import QTextBrowser
    label=QLabel(ws.t('sample_short') if ws.preview else ws.t('pending'));label.setWordWrap(True);box.addWidget(label)
    if key in ('cw','rtty'):
        box.addWidget(SkimmerSample(ws,key))
    elif key=='ft8':
        area=QTextBrowser();area.setMinimumSize(260,160);ws.fields['ft8_sample']=area;area.setPlainText('SAMPLE / TEST DATA\n12:00  -10  0.2  1200  CQ TEST-A AA00\n12:00   -8  0.1  1800  CQ TEST-B BB00' if ws.preview else ws.t('ft8_preview'));box.addWidget(area)
    else:
        sensor=QLabel(ws.t('dstar_sample') if ws.preview else ws.t('dstar_idle'));sensor.setWordWrap(True);box.addWidget(sensor);ws.fields['dstar_sample']=sensor
        msg=QLineEdit();msg.setPlaceholderText(ws.t('sample_message'));box.addWidget(msg)
        msg.setText(str(ws.values().get('dstar_message','')));msg.textChanged.connect(lambda v:ws.control_changed('dstar_message',v));msg.setEnabled(ws.preview)
        ws.fields.setdefault('radio_controls',[]).append((msg,'dstar_message'));ws.control_kinds['dstar_message']='text'
    row=QHBoxLayout();box.addLayout(row)
    for name,title in [('sample_run',ws.t('preview_run')),('sample_clear',ws.t('preview_clear'))]:
        b=QPushButton(title);b.setEnabled(ws.preview);row.addWidget(b)
        b.clicked.connect(lambda checked=False,n=name,k=key,l=label:sample_action(ws,k,n,l))
    row.addStretch(1)


def sample_action(ws,key,name,label):
    if not ws.preview:return
    enabled=name=='sample_run';ws.control_changed(key+'_sample_enabled',enabled)
    if key=='ft8':ws.fields['ft8_sample'].setPlainText('SAMPLE / TEST DATA\n12:00 -10 0.2 1200 CQ TEST-A AA00\n12:00  -8 0.1 1800 CQ TEST-B BB00' if enabled else '')
    if key=='dstar':ws.fields['dstar_sample'].setText(ws.t('dstar_sample') if enabled else ws.t('sample_short'))
    for sample in ws.findChildren(SkimmerSample):sample.update()
    label.setText(ws.t('sample_only')+' / '+ws.t('preview_run' if name=='sample_run' else 'preview_clear'))
