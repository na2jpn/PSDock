"""Nonblocking per-radio command queue. No automatic transmit or reconnect."""
from collections import deque
from copy import deepcopy
import time
from PySide6.QtCore import QObject,Signal,QTimer,QIODevice
from PySide6.QtSerialPort import QSerialPort,QSerialPortInfo
from PySide6.QtNetwork import QTcpSocket

MODES={0:'LSB',1:'USB',2:'AM',3:'CW',4:'RTTY',5:'FM',7:'CW-R',8:'RTTY-R',0x17:'DV'}
MODE_CODES={v:k for k,v in MODES.items()}
HAMLIB_MODES={'USB-D':'PKTUSB','CW-R':'CWR','RTTY-R':'RTTYR','DV':'DSTAR'}
HAMLIB_MODES_REVERSE={v:k for k,v in HAMLIB_MODES.items()}
MODEL_ADDRESSES={'IC-705':'A4','IC-7300':'94','IC-7610':'98','IC-905':'AC','IC-9700':'A2','IC-7100':'88','IC-7200':'76','IC-7300MK2':'B6','IC-7410':'80','IC-7600':'7A','IC-7760':'B2','IC-7851':'8E','IC-9100':'7C'}
LEVELS={'af':b'\x14\x01','rf_gain':b'\x14\x02','sql':b'\x14\x03','rf_power':b'\x14\x0a','nr_level':b'\x14\x06','nb_level':b'\x14\x12','comp_level':b'\x14\x0e','monitor_level':b'\x14\x15','cw_pitch':b'\x14\x09'}
FUNCTIONS={'preamp':b'\x16\x02','nb':b'\x16\x22','nr':b'\x16\x40','agc':b'\x16\x12','monitor':b'\x16\x45','comp':b'\x16\x44','breakin':b'\x16\x47','an':b'\x16\x41','mn':b'\x16\x48'}

# Percent levels in Hamlib are normalized 0..1. CWPITCH/NOTCHF are Hz.
HAM_LEVELS={'af':('AF',100),'rf_gain':('RF',100),'sql':('SQL',100),'rf_power':('RFPOWER',100),
 'nr_level':('NR',100),'nb_level':('NB',100),'monitor_level':('MONITOR_GAIN',100),
 'comp_level':('COMP',100),'cw_pitch':('CWPITCH',1),'notch_freq':('NOTCHF',1),
 'attenuator':('ATT',1),'preamp':('PREAMP',1),'agc':('AGC',1)}
HAM_FUNCS={'nb':'NB','nb2':'NB2','nr':'NR','monitor':'MON','comp':'COMP','tuner':'TUNER','rit':'RIT','xit':'XIT','vsc':'VSC','ip_plus':'AIP','tone':'TONE'}
CAP_QUERIES={'get_levels':'get_level ?','set_levels':'set_level ?', 'get_funcs':'get_func ?', 'set_funcs':'set_func ?', 'modes':'set_mode ?', 'caps':'dump_caps'}

def parse_caps(lines):
    caps={}
    for line in lines:
        if ':' in line:
            key,value=line.split(':',1);caps[key.strip().lower()]=value.strip()
    return caps

def bcd_encode(value,size):
    text=f'{int(value):0{size*2}d}'
    if len(text)>size*2 or int(value)<0:raise ValueError('BCD overflow')
    return bytes(int(text[i:i+2],16) for i in range(0,len(text),2))[::-1]
def bcd_decode(raw):
    if any(b>>4>9 or b&15>9 for b in raw):raise ValueError('Invalid BCD')
    return int(''.join(f'{b:02x}' for b in raw[::-1]))
def bcd_level(value):return bcd_encode(value,2)[::-1]

def serial_inventory():
    return [(p.portName(),p.description(),p.manufacturer()) for p in QSerialPortInfo.availablePorts()]

class CivParser:
    def __init__(self,address):self.address=address;self.buffer=bytearray()
    def feed(self,raw):
        self.buffer.extend(raw);out=[]
        while True:
            start=self.buffer.find(b'\xfe\xfe')
            if start<0:
                self.buffer[:]=self.buffer[-1:] if self.buffer.endswith(b'\xfe') else b'';break
            del self.buffer[:start]
            end=self.buffer.find(0xfd,2)
            if end<0:
                if len(self.buffer)>4096:self.buffer.clear()
                break
            packet=bytes(self.buffer[2:end]);del self.buffer[:end+1]
            if len(packet)>=3 and packet[1]==self.address and packet[0] in (0xe0,0x00):out.append(packet[2:])
        return out

class RadioSession(QObject):
    changed=Signal(object)
    status=Signal(str)
    error=Signal(str)
    stopped=Signal()
    scopeFrame=Signal(object)
    scopeStatus=Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent);self.transport=None;self.queue=deque();self.pending=None;self.buffer=bytearray();self.lines=[]
        self.workers=[];self.inhibit=False;self.capabilities={};self.target_frequency=None;self.state={};self.online=False;self.connecting=False;self.closing=False;self.owned_tx=False;self.tx_requested=False;self.failures=0;self.poll_index=0;self.unsupported=set();self.control_errors={};self.retry_after={};self.tune_requested=False;self.config={}
        self.deadline=QTimer(self);self.deadline.setSingleShot(True);self.deadline.timeout.connect(self.timeout)
        self.poller=QTimer(self);self.poller.timeout.connect(self.poll)
        self.watchdog=QTimer(self);self.watchdog.setSingleShot(True);self.watchdog.timeout.connect(lambda:self.set_ptt(False))
        self.scope_parser=None;self.scope_requested=False;self.scope_output_enabled=False;self.scope_state='scope_af';self.scope_latest=None;self.scope_last=0
        self.scope_timer=QTimer(self);self.scope_timer.setInterval(100);self.scope_timer.timeout.connect(self.flush_scope)
    def scope_status(self,value):
        if value!=self.scope_state:self.scope_state=value;self.scopeStatus.emit(value)
    def enable_scope(self,enabled=True):
        from .rf_scope import scope_kind,CivScopeAssembler
        enabled=bool(enabled and self.online and not self.closing and not self.inhibit and not self.config.get('_test_only') and scope_kind(self.config)=='civ')
        if enabled==self.scope_requested and not (not enabled and self.scope_output_enabled):return
        self.scope_requested=enabled;self.scope_latest=None;self.scope_last=0
        self.queue=deque(j for j in self.queue if not j[0].startswith('set_scope_'))
        if enabled:
            self.scope_parser=CivScopeAssembler(self.config['model']);self.scope_last=time.monotonic();self.scope_timer.start();self.scope_status('scope_waiting')
            self.queue.extend([('set_scope_on',True),('set_scope_output',True)])
        else:
            self.scope_timer.stop();self.scope_parser=None;self.scopeFrame.emit(None);self.scope_status('scope_af')
            if self.transport and self.online:self.queue.append(('set_scope_output',False))
        self.pump()
    def set_scope_option(self,key,value):
        from .rf_scope import RF_WIDTHS
        if not self.scope_requested or not self.online or self.closing:return False
        if key=='span' and value not in RF_WIDTHS:return False
        if key=='mode' and value not in (0,1):return False
        if key not in ('span','mode'):return False
        name='set_scope_'+key;self.queue=deque(j for j in self.queue if j[0]!=name)
        # Keep all writes and status/safety checks ordered. Pass only trailing
        # routine polls, never the in-flight command or another user action.
        protected={'ptt','frequency','mode'}
        if self.tune_requested or self.owned_tx:protected.add('tuner')
        pos=len(self.queue)
        while pos and not self.queue[pos-1][0].startswith('set_') and self.queue[pos-1][0] not in protected:
            pos-=1
        self.queue.insert(pos,(name,value));self.pump();return True
    def flush_scope(self):
        if not self.scope_requested:return
        if self.scope_latest is not None:
            frame=self.scope_latest;self.scope_latest=None
            self.scope_status('scope_outside' if frame.out_of_range else 'scope_rf');self.scopeFrame.emit(frame)
        elif self.scope_last and time.monotonic()-self.scope_last>2 and self.scope_state!='scope_stale':
            self.scope_parser.clear();self.scope_status('scope_stale');self.scopeFrame.emit(None)
    def scope_failed(self):
        self.scope_requested=False;self.scope_timer.stop();self.scope_latest=None;self.scope_parser=None
        self.queue=deque(j for j in self.queue if not j[0].startswith('set_scope_'))
        self.scope_status('scope_failed');self.scopeFrame.emit(None)
    def connect_radio(self,config):
        if self.inhibit or self.transport or self.workers:return
        self.scope_failed();self.scope_status('scope_af')
        self.capabilities={}
        self.config=deepcopy(config);self.target_frequency=None;self.buffer.clear();self.lines=[];self.state={};self.unsupported.clear();self.control_errors.clear();self.retry_after.clear();self.tune_requested=False;self.queue.clear();self.pending=None;self.failures=0;self.closing=False;self.online=False;self.connecting=True;self.civ_scanning=False;self.tx_requested=False;self.owned_tx=False
        self.status.emit('connecting');self.deadline.start(3000)
        if config['backend']=='civ':
            self.parser=CivParser(int(config['address'],16))
            ports=[n for n,_,_ in serial_inventory()] if config.get('port')=='AUTO' else [config.get('port','')]
            speeds=[115200,57600,38400,19200,9600,4800] if config.get('baud')=='AUTO' else [int(config['baud'])]
            self.civ_scanning=config.get('port')=='AUTO' or config.get('baud')=='AUTO'
            self.civ_candidates=deque((p,b) for p in ports for b in speeds);self.civ_scan_until=time.monotonic()+8
            self.civ_next()
        elif config['backend']=='hamlib_dll':
            from .hamlib_transport import DllTransport
            worker=DllTransport(self);self.workers.append(worker);self.transport=worker
            worker.ready.connect(self.begin);worker.readyRead.connect(self.read);worker.failed.connect(self.fail)
            worker.stopped.connect(lambda w=worker:self.worker_stopped(w));self.deadline.start(10000);worker.start(config)
        else:
            sock=QTcpSocket(self);self.transport=sock;sock.connected.connect(self.begin);sock.readyRead.connect(self.read);sock.errorOccurred.connect(lambda ignored:self.fail(sock.errorString()));sock.disconnected.connect(self.lost)
            sock.connectToHost(config.get('rigctld_host','127.0.0.1'),int(config.get('rigctld_port',4532)))
    def civ_next(self):
        if not self.connecting:return
        self.deadline.stop();self.queue.clear();self.pending=None
        if self.transport:
            old=self.transport;self.transport=None;old.blockSignals(True);old.close();old.deleteLater()
        if not self.civ_candidates or time.monotonic()>=self.civ_scan_until:self.fail('CI-V frequency query failed; verify COM / baud / address');return
        name,baud=self.civ_candidates.popleft();port=QSerialPort(self);self.transport=port;self.parser.buffer.clear()
        port.setPortName(name);port.setBaudRate(baud);port.setDataBits(QSerialPort.Data8);port.setParity(QSerialPort.NoParity)
        port.setStopBits(QSerialPort.TwoStop if self.config.get('stop_bits')=='2' else QSerialPort.OneStop);port.setFlowControl(QSerialPort.NoFlowControl)
        if not port.open(QIODevice.ReadWrite):
            if self.civ_scanning:QTimer.singleShot(0,self.civ_next)
            else:self.fail(port.errorString())
            return
        port.setDataTerminalReady(self.config.get('dtr_state')=='ON');port.setRequestToSend(self.config.get('rts_state')=='ON')
        self.state.update(detected_port=name,detected_baud=baud)
        port.readyRead.connect(self.read);port.errorOccurred.connect(self.serial_error);self.begin()
    def begin(self):
        self.deadline.stop();self.request('frequency')
        if self.config.get('_test_only'):return
        if self.config['backend']!='civ':
            for key in CAP_QUERIES:self.request(key)
        self.request('mode')
        if not getattr(self,'civ_scanning',False):self.request('ptt')
        self.pump()
    def serial_error(self,code):
        if code in (QSerialPort.ResourceError,QSerialPort.DeviceNotFoundError,QSerialPort.PermissionError) and self.transport:
            if self.connecting and getattr(self,'civ_scanning',False):QTimer.singleShot(0,self.civ_next)
            else:self.fail(self.transport.errorString())
    def lost(self):
        if self.transport:self.fail('Connection lost')
    def fail(self,message):
        uncertain=self.owned_tx or self.tx_requested
        self.abort();self.error.emit(message+(' / PTT OFF not confirmed; check radio' if uncertain else ''));self.status.emit('error')
    def abort(self):
        self.scope_requested=False;self.scope_output_enabled=False;self.scope_timer.stop();self.scope_latest=None;self.scope_parser=None;self.scope_last=0;self.scope_status('scope_af');self.scopeFrame.emit(None)
        self.deadline.stop();self.poller.stop();self.watchdog.stop();self.queue.clear();self.pending=None;self.online=False;self.connecting=False;self.closing=False
        t=self.transport;self.transport=None
        if t:
            if t in self.workers:t.close()
            else:t.blockSignals(True);t.close();t.deleteLater()
        self.state={};self.changed.emit({});self.stopped.emit()
    def worker_stopped(self,worker):
        if worker in self.workers:self.workers.remove(worker)
        worker.deleteLater();self.stopped.emit()
    def disconnect_radio(self):
        if not self.transport:return
        self.closing=True;self.poller.stop();self.watchdog.stop();self.queue.clear()
        if self.tune_requested:self.command('tuner',0)
        if self.owned_tx or self.tx_requested:
            self.command('ptt',False);self.deadline.start(1500)
        elif self.scope_requested or self.scope_output_enabled:
            self.queue.append(('set_scope_output',False));self.pump()
        else:self.abort();self.status.emit('offline')
    def timeout(self):
        if self.pending and self.pending[0].startswith('set_scope_') and not (self.owned_tx or self.tx_requested):
            if self.closing:self.abort();self.status.emit('offline');return
            self.scope_failed();self.finish(False);return
        if self.connecting and getattr(self,'civ_scanning',False):self.civ_next();return
        if (self.owned_tx or self.tx_requested) and not self.closing:
            self.error.emit('Response timeout; attempting PTT OFF');self.pending=None;self.queue.clear();self.closing=True;self.poller.stop()
            if self.tune_requested:self.command('tuner',0)
            self.command('ptt',False);return
        self.fail('Radio response timeout / response ownership lost')
    def request(self,key):
        if key=='notch' and self.config.get('model')=='IC-7300':
            self.request('an');self.request('mn');return
        if self.inhibit or key in self.unsupported:return
        if not any(j[0]==key for j in self.queue) and not (self.pending and self.pending[0]==key):
            self.queue.append((key,None))
        self.pump()
    def command(self,key,value):
        if self.inhibit or (not self.online and not self.closing):return False
        stopping=(key=='ptt' and not value and (self.owned_tx or self.tx_requested)) or (
            key=='tuner' and not value and self.tune_requested)
        if not self.closing and not stopping and not self.supports(key,True):return False
        if key in ('ptt','tune') and value and (self.closing or self.config.get('_test_only')
                or not self.config.get('allow_tx') or self.state.get('ptt') is not False):
            return False
        if len(self.queue)>48 and not stopping:
            self.error.emit('Command queue full');return False
        if key=='mode' and self.config.get('backend')!='civ' and HAMLIB_MODES.get(value,value) not in self.capabilities.get('modes',set()):return False
        if key=='tune':
            if self.tx_requested or self.owned_tx:return False
            self.tune_requested=True;self.owned_tx=True;self.tx_requested=True;self.watchdog.start(min(60,int(self.config.get('tx_timeout',180)))*1000)
        if key=='notch' and self.config.get('backend')=='civ' and self.config.get('model')=='IC-7300':
            # Disable the other notch first; both states are read back afterwards.
            sequence=[('an',False),('mn',False)] if value=='off' else [('an',False),('mn',True)] if value=='mn' else [('mn',False),('an',True)]
            return all(self.command(k,v) for k,v in sequence)
        if key in ('filter','bandwidth') and 'mode' not in self.state:
            self.error.emit('Read mode before changing filter');self.request('mode');return False
        # Last requested tuning/level value supersedes queued values.
        self.queue=deque(j for j in self.queue if j[0]!='set_'+key)
        if key=='frequency':self.target_frequency=int(value)
        job=('set_'+key,value)
        if key=='ptt' and not value:self.queue.appendleft(job)
        else:self.queue.append(job)
        self.pump();return True
    def set_ptt(self,value):
        if self.inhibit:return False
        if value and (not self.config.get('allow_tx') or not self.online or self.state.get('ptt') is not False or not self.supports('ptt',True)):return False
        if value and (self.tx_requested or self.owned_tx or self.closing):return False
        if not value and self.tune_requested:
            # Cancel unsent starts before command() has a chance to pump them.
            queued=any(job[0]=='set_tune' for job in self.queue)
            self.queue=deque(job for job in self.queue if job[0]!='set_tune')
            if queued:
                self.tune_requested=False
            else:
                self.command('tuner',0)
        self.tx_requested=bool(value)
        if value:
            self.owned_tx=True;self.watchdog.start(int(self.config.get('tx_timeout',180))*1000)
        else:self.watchdog.stop()
        accepted=self.command('ptt',bool(value))
        if not accepted and value:self.owned_tx=False;self.tx_requested=False;self.watchdog.stop()
        return accepted
    def physical(self,key,profile=None):
        from .model_caps import facts
        profile=profile or self.config;f=facts(profile)
        if profile.get('model')=='IC-7300':
            from .civ7300 import READABLE,WRITABLE
            if key in set(READABLE)|WRITABLE:return True
            if key in ('dtcs','dtcs_code','duplex','vsc','antenna','filter_set'):return False
            if key=='notch_freq':return True
        if key in HAM_LEVELS:return HAM_LEVELS[key][0] in f.get('set_levels',[]) or HAM_LEVELS[key][0] in f.get('get_levels',[])
        if key in HAM_FUNCS:return HAM_FUNCS[key] in f.get('set_funcs',[]) or HAM_FUNCS[key] in f.get('get_funcs',[])
        if key in ('an','mn'):return ('ANF' if key=='an' else 'MN') in f.get('set_funcs',[])
        if key=='breakin':return 'SBKIN' in f.get('set_funcs',[])
        if key=='tune':return bool(f.get('tune'))
        if key=='antenna':return bool(f.get('antenna'))
        return key in ('ptt','frequency','mode','filter','bandwidth','vfo','vfo_copy','split','rit_clear','notch')
    def control_status(self,key):
        if not self.physical(key):return 'unsupported_short'
        if key in self.control_errors or 'set_'+key in self.control_errors:return 'control_read_failed'
        if not self.supports(key,True) and not self.supports(key,False):return 'control_pending'
        return 'control_waiting' if key not in self.state else ''
    def supports(self,key,setting=True):
        if self.inhibit:return False
        if key=='ptt' and setting and (self.owned_tx or self.tx_requested):return True
        if key in self.unsupported or (setting and 'set_'+key in self.unsupported):return False
        if self.config.get('backend')=='civ':
            from .model_caps import facts
            f=facts(self.config)
            if self.config.get('model')=='IC-7300':
                from .civ7300 import READABLE,WRITABLE
                if key in (WRITABLE if setting else READABLE):return True
                if key=='filter' and not setting:return True
            if key in ('frequency','mode','ptt','s_meter'):return True
            if key=='attenuator':return bool(f.get('attenuator'))
            if key in LEVELS:
                token=HAM_LEVELS.get(key,('',0))[0];return token in f.get('set_levels' if setting else 'get_levels',[])
            if key in FUNCTIONS:
                token={'preamp':'PREAMP','agc':'AGC','an':'ANF','mn':'MN','breakin':'SBKIN'}.get(key,HAM_FUNCS.get(key,''))
                return token in f.get(('set_levels' if setting else 'get_levels') if key in ('preamp','agc') else ('set_funcs' if setting else 'get_funcs'),[])
            if key in ('pwr_raw','swr_raw','alc_raw'):return bool(f.get({'pwr_raw':'power_cal','swr_raw':'swr_cal','alc_raw':'alc_cal'}[key])) and not setting
            return False
        if key in ('frequency','mode'):return True
        if key=='ptt':
            # PTT OFF remains available for PSDock-owned TX safety.
            return bool(self.owned_tx or self.tx_requested) or self.capabilities.get('caps',{}).get('can set ptt','').lower() in ('y','yes','1')
        group=('set_' if setting else 'get_')
        if key in HAM_LEVELS:
            # PREAMP dB list differs from Icom's numbered stages; UI only enables after list discovery.
            return HAM_LEVELS[key][0] in self.capabilities.get(group+'levels',set())
        if key in HAM_FUNCS:return HAM_FUNCS[key] in self.capabilities.get(group+'funcs',set())
        if key in ('rit_offset','xit_offset'):
            name='rit' if key=='rit_offset' else 'xit'
            return self.capabilities.get('caps',{}).get('can '+('set ' if setting else 'get ')+name,'').lower() in ('y','yes','1')
        return False

    def readable_controls(self):
        keys=list(LEVELS)+list(FUNCTIONS)+['attenuator'] if self.config.get('backend')=='civ' else list(HAM_LEVELS)+list(HAM_FUNCS)+['rit_offset','xit_offset']
        if self.config.get('backend')=='civ' and self.config.get('model')=='IC-7300':
            from .civ7300 import READABLE
            keys+=READABLE
        return [k for k in dict.fromkeys(keys) if self.supports(k,False) and k not in ('mode',) and not (k=='bandwidth' and self.state.get('mode')=='FM')]
    def refresh_controls(self):
        if not self.online or self.closing:return
        meters=['s_meter','pwr_raw','swr_raw','alc_raw'] if self.config.get('backend')=='civ' else ['s_meter','swr','alc','pwr_w']
        for key in meters+self.readable_controls():
            if self.supports(key,False) or self.config.get('backend')!='civ' and key in meters:self.request(key)
    def poll(self):
        if not self.online or self.closing or self.queue or self.pending:return
        for key,when in list(self.retry_after.items()):
            if time.monotonic()>=when:self.unsupported.discard(key);del self.retry_after[key]
        for key in ['frequency','mode','ptt','s_meter']:self.request(key)
        if self.config['backend']=='civ':
            for key in ('pwr_raw','swr_raw','alc_raw'):
                if self.supports(key,False):self.request(key)
        else:
            for key in ('swr','alc','pwr_w'):self.request(key)
        if self.tune_requested:self.request('tuner')
        extras=self.readable_controls()
        for _ in range(min(6,len(extras))):
            self.request(extras[self.poll_index%len(extras)]);self.poll_index+=1
    def encode(self,job):
        key,value=job;setting=key.startswith('set_');key=key[4:] if setting else key
        if self.config['backend']=='civ':
            if key.startswith('scope_'):
                prefixes={'scope_on':b'\x27\x10','scope_output':b'\x27\x11','scope_mode':b'\x27\x14','scope_span':b'\x27\x15'}
                if key=='scope_span':return prefixes[key]+b'\x00'+bcd_encode(int(value)//2,5)
                return prefixes[key]+(b'\x00' if key=='scope_mode' else b'')+bytes([int(value)])
            if self.config.get('model')=='IC-7300':
                from .civ7300 import encode
                result=encode(key,value,setting,self.state)
                if result is not None:return result
            if key=='mode' and setting and value not in MODE_CODES:raise ValueError('Unsupported CI-V mode')
            if key=='frequency':return (b'\x05'+bcd_encode(value,6 if self.config.get('model')=='IC-905' and int(value)>=10_000_000_000 else 5)) if setting else b'\x03'
            if key=='mode':return b'\x06'+bytes([MODE_CODES[value]]) if setting else b'\x04'
            if key=='ptt':return b'\x1c\x00'+(bytes([int(value)]) if setting else b'')
            if key=='s_meter':return b'\x15\x02'
            if key=='attenuator':return b'\x11'+(bytes([((int(value)//10)<<4)|(int(value)%10)]) if setting else b'')
            if key in ['pwr_raw','swr_raw','alc_raw']:return b'\x15'+bytes([{'pwr_raw':0x11,'swr_raw':0x12,'alc_raw':0x13}[key]])
            if key in LEVELS:
                if key=='cw_pitch' and setting:
                    from .model_caps import facts
                    lo,hi=facts(self.config).get('cw_pitch',[300,900]);value=(value-lo)*100/(hi-lo)
                return LEVELS[key]+(bcd_level(round(max(0,min(100,value))*255/100)) if setting else b'')
            if key in FUNCTIONS:return FUNCTIONS[key]+(bytes([value]) if setting else b'')
            raise ValueError('Unsupported CI-V operation')
        if key in CAP_QUERIES:return ('+\\'+CAP_QUERIES[key]+'\n').encode()
        if key in HAM_LEVELS:
            token,scale=HAM_LEVELS[key]
            return ('+\\set_level '+token+' '+str(value/scale if scale!=1 else int(value))+'\n').encode() if setting else ('+\\get_level '+token+'\n').encode()
        if key in HAM_FUNCS:
            token=HAM_FUNCS[key]
            return ('+\\set_func '+token+' '+str(int(value))+'\n').encode() if setting else ('+\\get_func '+token+'\n').encode()
        if key in ('rit_offset','xit_offset'):
            cmd='rit' if key=='rit_offset' else 'xit'
            return ('+\\'+('set_' if setting else 'get_')+cmd+(' '+str(int(value)) if setting else '')+'\n').encode()
        names={'frequency':('get_freq','set_freq'),'mode':('get_mode','set_mode'),'ptt':('get_ptt','set_ptt'),'s_meter':('get_level STRENGTH',None),'swr':('get_level SWR',None),'alc':('get_level ALC',None),'pwr_w':('get_level RFPOWER_METER_WATTS',None)}
        get,setter=names[key]
        if not setting:return ('+\\'+get+'\n').encode()
        if key=='mode':value=HAMLIB_MODES.get(value,str(value))+' 0'
        if key=='ptt':value=int(value)
        return ('+\\'+setter+' '+str(value)+'\n').encode()
    def pump(self):
        if self.inhibit or self.pending or not self.queue or not self.transport:return
        self.pending=self.queue.popleft()
        if self.pending[0] in ('set_tune','set_ptt') and self.pending[1] and (
                self.closing or self.config.get('_test_only') or not self.config.get('allow_tx') or
                not self.tx_requested or not self.owned_tx or
                not self.watchdog.isActive() or self.state.get('ptt') is not False):
            # Do not act on stale permission, an expired timer or external TX.
            self.pending=None;self.owned_tx=False;self.tx_requested=False
            self.tune_requested=False;self.watchdog.stop()
            self.error.emit('PTT/TUNE cancelled: check radio state')
            QTimer.singleShot(0,self.pump);return
        try:payload=self.encode(self.pending)
        except (ValueError,KeyError) as e:
            if self.pending[0]=='set_frequency':self.target_frequency=None
            self.error.emit(str(e));self.pending=None;QTimer.singleShot(0,self.pump);return
        if self.config['backend']=='civ':payload=b'\xfe\xfe'+bytes([int(self.config['address'],16),0xe0])+payload+b'\xfd'
        if self.pending==('set_scope_output',True):self.scope_output_enabled=True
        self.lines=[];self.transport.write(payload);self.deadline.start(300 if self.connecting and getattr(self,'civ_scanning',False) else 1500)
    def read(self):
        if not self.transport:return
        raw=bytes(self.transport.readAll())
        if self.config['backend']=='civ':
            for payload in self.parser.feed(raw):self.civ_reply(payload)
        else:
            self.buffer.extend(raw)
            if len(self.buffer)>65536:self.fail('Invalid rigctld response');return
            while b'\n' in self.buffer:
                line,_,rest=self.buffer.partition(b'\n');self.buffer[:]=rest;line=line.decode('ascii',errors='replace').strip();self.lines.append(line)
                if line.startswith('RPRT '):self.hamlib_reply(self.lines);self.lines=[]
    def publish(self,key,value):
        if key=='frequency' and self.target_frequency is not None and not any(j[0]=='set_frequency' for j in self.queue) and not (self.pending and self.pending[0]=='set_frequency'):self.target_frequency=None
        if key=='mode' and value=='FM':self.state.pop('bandwidth',None)
        self.control_errors.pop(key,None);self.control_errors.pop('set_'+key,None);self.unsupported.discard(key);self.unsupported.discard('set_'+key);self.state[key]=value;self.state['updated']=time.monotonic();self.changed.emit(dict(self.state))
        if key=='frequency' and self.connecting:
            scanning=getattr(self,'civ_scanning',False);self.civ_scanning=False
            self.connecting=False;self.online=True
            if scanning and not self.config.get('_test_only'):self.request('ptt')
            self.status.emit('online');self.poller.start(max(100,int(self.config.get('poll_ms',750))))
            if self.config.get('backend')=='civ' and self.config.get('model')=='IC-7300':QTimer.singleShot(0,self.refresh_controls)
    def finish(self,ok=True):
        self.deadline.stop();job=self.pending;self.pending=None
        if ok:self.failures=0
        if job and job[0].startswith('set_scope_'):
            if job==('set_scope_output',False) and ok:self.scope_output_enabled=False
            if not ok:
                self.scope_failed()
                if self.scope_output_enabled and job!=('set_scope_output',False) and not self.closing:
                    self.queue.appendleft(('set_scope_output',False))
            if self.closing and job==('set_scope_output',False) and not (self.owned_tx or self.tx_requested):
                self.abort();self.status.emit('offline');return
            QTimer.singleShot(0,self.pump);return
        if job and job[0].startswith('set_') and job[0]!='set_ptt':
            if not ok:
                if job[0]=='set_frequency':self.target_frequency=None
                self.error.emit('Radio command rejected: '+job[0])
            else:
                key=job[0][4:]
                if self.supports(key,False):self.request(key)
                if key in ('mode','filter','bandwidth','vfo','vfo_copy'):
                    for read in ('frequency','mode','bandwidth','other_frequency'):
                        if self.supports(read,False):self.request(read)
                if key in ('rit_offset','xit_offset','rit_clear'):self.request('rit_offset')
                if key in ('an','mn'):self.request('an');self.request('mn')
                if key=='tune':self.request('tuner');self.request('ptt')
                # CI-V has no query for the current A/B selection. Never invent its readback.
                if key in ('vfo','vfo_copy'):self.state.pop('vfo',None)
            if job[0]=='set_tune' and not ok:
                self.tune_requested=False;self.owned_tx=False;self.tx_requested=False;self.watchdog.stop()
        if job and job[0]=='set_ptt':
            if not ok and not job[1] and self.closing:self.fail('PTT OFF rejected');return
            if not ok:
                self.error.emit('PTT command rejected')
                if job[1]:
                    if self.config.get('backend')=='hamlib_dll':
                        self.closing=True;self.poller.stop();self.queue.clear();self.command('ptt',False);return
                    self.owned_tx=False;self.tx_requested=False;self.watchdog.stop()
            if not job[1] and ok:self.request('ptt')
            if job[1] and ok:self.request('ptt')
        QTimer.singleShot(0,self.pump)
    def start_pending(self):
        # A response to an earlier status read cannot complete a later request.
        def is_start(job):
            return bool(job and job[0] in ('set_tune','set_ptt') and job[1])
        return is_start(self.pending) or any(is_start(job) for job in self.queue)
    def ptt_feedback(self,value):
        self.publish('ptt',bool(value))
        if not value and not self.tune_requested and not self.start_pending():
            self.owned_tx=False;self.tx_requested=False;self.watchdog.stop()
            if self.closing:self.abort();self.status.emit('offline')
    def civ_reply(self,data):
        job=self.pending
        if data.startswith(b'\x27\x00'):
            # Unsolicited waveform packets never acknowledge a CAT request or reset its timeout.
            if self.scope_requested and self.scope_parser and not self.closing:
                frame=self.scope_parser.feed(data)
                if frame is not None and frame.receiver==0:self.scope_latest=frame;self.scope_last=time.monotonic()
            return
        if data==b'\xfa':
            if job and job[0].startswith('set_scope_'):
                self.finish(False);return
            if self.connecting:
                if getattr(self,'civ_scanning',False):QTimer.singleShot(0,self.civ_next)
                else:self.fail('Frequency query rejected')
                return
            if job:
                self.unsupported.add(job[0]);self.control_errors[job[0]]='CI-V NAK';self.retry_after[job[0]]=time.monotonic()+30
                if not job[0].startswith('set_'):self.state.pop(job[0],None)
                self.changed.emit(dict(self.state))
            self.finish(False);return
        if data==b'\xfb':
            if job and job[0].startswith('set_'):self.finish()
            return
        try:
            if self.config.get('model')=='IC-7300':
                from .civ7300 import decode
                values=decode(data,self.state)
                if values is not None:
                    for k,v in values.items():self.publish(k,v)
                    if values.get('tuner') in (0,1) and self.tune_requested and not self.start_pending():
                        self.tune_requested=False
                        if self.state.get('ptt') is False:self.ptt_feedback(False)
                    match=job and not job[0].startswith('set_') and (job[0] in values or job[0]=='notch' and data[:2]==b'\x16\x41')
                    if match:self.finish()
                    return
            key=None;value=None;cmd=data[0]
            if cmd in (0,3) and len(data) in (6,7):key='frequency';value=bcd_decode(data[1:])
            elif cmd in (1,4) and len(data)>=2:key='mode';value=MODES.get(data[1],'UNKNOWN')
            elif data[:2]==b'\x1c\x00' and len(data)==3:key='ptt';value=bool(data[2])
            elif cmd==0x11 and len(data)==2:key='attenuator';value=bcd_decode(data[1:])
            elif cmd==0x15 and len(data)==4:
                key={2:'s_meter',0x11:'pwr_raw',0x12:'swr_raw',0x13:'alc_raw'}.get(data[1]);value=bcd_decode(data[2:][::-1])
            else:
                for k,prefix in {**LEVELS,**FUNCTIONS}.items():
                    if data.startswith(prefix) and len(data)>len(prefix):
                        key=k;value=round(bcd_decode(data[2:][::-1])*100/255) if k in LEVELS else data[2];break
            if key:
                if key=='ptt':self.ptt_feedback(value)
                else:
                    if key=='cw_pitch':
                        from .model_caps import facts
                        lo,hi=facts(self.config).get('cw_pitch',[300,900]);value=round(lo+(hi-lo)*value/100)
                    if key=='mode' and len(data)>=3:self.publish('filter',data[2])
                    self.publish(key,value)
                    if key in ('an','mn') and 'an' in self.state and 'mn' in self.state:self.publish('notch','mn' if self.state['mn'] else 'an' if self.state['an'] else 'off')
                if job and not job[0].startswith('set_') and job[0]==key:self.finish()
        except (ValueError,IndexError):self.error.emit('Malformed CI-V response')
    def hamlib_reply(self,lines):
        if not self.pending:return
        key,value=self.pending;code=lines[-1]
        if code!='RPRT 0':
            if self.connecting:self.fail('Frequency query failed: '+code);return
            self.unsupported.add(key);self.control_errors[key]=code;self.retry_after[key]=time.monotonic()+30
            self.state.pop(key.removeprefix('set_'),None);self.changed.emit(dict(self.state))
            self.error.emit(code+' / '+key);self.finish(False);return
        if key in CAP_QUERIES:
            if key=='caps':self.capabilities['caps']=parse_caps(lines[1:-1])
            else:
                tokens=[]
                for line in lines[1:-1]:tokens.extend((line.split(':',1)[-1] if ':' in line else line).split())
                self.capabilities[key]=set(tokens)
            self.changed.emit(dict(self.state));self.finish()
            if key=='caps':QTimer.singleShot(0,self.refresh_controls)
            return
        if not key.startswith('set_'):
            vals=[line.split(':',1)[1].strip() for line in lines[1:-1] if ':' in line]
            if vals:
                try:
                    val=HAMLIB_MODES_REVERSE.get(vals[0],vals[0]) if key=='mode' else float(vals[0]);val=int(val) if key in ('frequency','ptt') else val
                    if key in HAM_LEVELS:val*=HAM_LEVELS[key][1]
                    if key in HAM_FUNCS:val=int(val) if key=='nr' else bool(val)
                    if key=='ptt':self.ptt_feedback(val)
                    else:self.publish(key,val)
                except ValueError:
                    self.state.pop(key,None);self.error.emit('Malformed rigctld value');self.finish(False);return
            else:
                self.state.pop(key,None);self.error.emit('Missing rigctld value: '+key);self.finish(False);return
        self.finish()
