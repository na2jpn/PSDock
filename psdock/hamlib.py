"""Bounded, cancellable Hamlib tools and owned local server lifecycle.
QProcess owns only the process it started. Never sends shutdown commands to TCP.
"""
from pathlib import Path
import re
from PySide6.QtCore import QObject, Signal, QProcess, QTimer
from PySide6.QtNetwork import QTcpServer, QTcpSocket, QHostAddress


def parse_models(text):
    rows=[]
    for line in text.splitlines():
        match=re.match(r'^\s*(\d+)\s+(.+)$', line)
        if match:
            rows.append((int(match[1]), match[2].strip()))
    if not rows: raise ValueError('No models in rigctld -l output')
    return rows


def server_arguments(config):
    if config.get('rigctld_host') not in ('127.0.0.1','localhost'):
        raise ValueError('Managed rigctld must use 127.0.0.1 / localhost')
    if int(config.get('hamlib_model',0))<=0: raise ValueError('Select a model from rigctld -l')
    if not config.get('port'): raise ValueError('Radio serial port is required')
    if config.get('stop_bits','default') not in ('default','1','2'):raise ValueError('Invalid stop bits')
    if config.get('hamlib_ptt','NONE') not in ('NONE','RIG'):raise ValueError('Only NONE or CAT RIG PTT is allowed')
    args=['-m',str(config['hamlib_model']),'-r',config['port'],'-s',str(config['baud']),
          '-T','127.0.0.1','-t',str(config['rigctld_port']),'-P',config.get('hamlib_ptt','NONE')]
    conf=[]
    if config.get('stop_bits','default')!='default':conf.append('stop_bits='+config['stop_bits'])
    # Leave modem lines at backend defaults unless explicitly chosen by user.
    for key in ('dtr_state','rts_state'):
        value=config.get(key,'default')
        if value not in ('default','ON','OFF'):raise ValueError('Invalid modem line state')
        if value!='default':conf.append(key+'='+value)
    if conf:args+=['-C',','.join(conf)]
    if config.get('hamlib_civ_override'):
        from .models import manufacturer
        if manufacturer(config.get('model',''))!='ICOM':raise ValueError('CI-V override is for ICOM only')
        if not re.fullmatch('[0-9a-fA-F]{2}',config.get('address','')):raise ValueError('Invalid CI-V address')
        args+=['-c','0x'+config['address']]
    return args


class ModelQuery(QObject):
    ready=Signal(object)
    failed=Signal(str)
    busy=Signal(bool)
    def __init__(self,parent=None):
        super().__init__(parent);self.process=None;self.output=bytearray();self.cancelled=False
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.expired)
    def start(self,path):
        if self.process:return False
        self.cancelled=False;self.output.clear();p=QProcess(self);self.process=p
        p.setProcessChannelMode(QProcess.MergedChannels);p.readyReadStandardOutput.connect(lambda proc=p:self.read() if self.process is proc else None)
        p.errorOccurred.connect(lambda code,proc=p:self.failure(proc.errorString()) if self.process is proc and code==QProcess.FailedToStart else None)
        p.finished.connect(lambda code,status,proc=p:self.finished(code,status) if self.process is proc else None);self.busy.emit(True);p.start(path,['-l']);self.timer.start(8000);return True
    def read(self):
        if not self.process:return
        self.output.extend(bytes(self.process.readAllStandardOutput()))
        if len(self.output)>2_000_000:self.failure('rigctld model list exceeded size limit')
    def expired(self):self.failure('rigctld -l timed out')
    def failure(self,message):
        if not self.process:return
        self.failed.emit(message);self.cancel()
    def cancel(self):
        self.cancelled=True;self.timer.stop()
        if self.process:
            if self.process.state()==QProcess.NotRunning:
                proc=self.process;QTimer.singleShot(0,lambda:self.finished(-1,QProcess.CrashExit) if self.process is proc else None)
            else:self.process.kill()
    def finished(self,code,status):
        self.read();self.timer.stop();p=self.process;self.process=None
        if p:
            p.blockSignals(True)
            p.readyReadStandardOutput.disconnect();p.errorOccurred.disconnect();p.finished.disconnect()
            p.setParent(None);p.deleteLater()
        self.busy.emit(False)
        if self.cancelled:return
        if code or status!=QProcess.NormalExit:self.failed.emit('rigctld -l failed');return
        try:self.ready.emit(parse_models(self.output.decode('utf-8',errors='replace')))
        except ValueError as e:self.failed.emit(str(e))


class LocalRigctld(QObject):
    ready=Signal()
    failed=Signal(str)
    stopped=Signal()
    def __init__(self,parent=None):
        super().__init__(parent);self.process=None;self.probe=None;self.starting=False;self.stopping=False;self.tail=''
        self.retry=QTimer(self);self.retry.setInterval(120);self.retry.timeout.connect(self.try_ready)
        self.deadline=QTimer(self);self.deadline.setSingleShot(True);self.deadline.timeout.connect(lambda:self.failure('rigctld startup timed out'))
        self.kill_timer=QTimer(self);self.kill_timer.setSingleShot(True);self.kill_timer.timeout.connect(self.kill)
    def start(self,config):
        if self.process:return False
        try:
            args=server_arguments(config);path=config.get('rigctld_path','')
            if not path or not Path(path).is_file():raise ValueError('Choose an installed rigctld executable')
            # Refuse an already listening endpoint before starting any process.
            guard=QTcpServer(self)
            if not guard.listen(QHostAddress.LocalHost,int(config['rigctld_port'])):
                guard.deleteLater();raise ValueError('Local TCP port is occupied / unavailable')
            guard.close();guard.deleteLater()
        except (ValueError,OSError) as e:self.failed.emit(str(e));return False
        self.config=dict(config);self.starting=True;self.stopping=False;self.tail='';p=QProcess(self);self.process=p
        p.setProcessChannelMode(QProcess.MergedChannels);p.readyReadStandardOutput.connect(lambda proc=p:self.read() if self.process is proc else None)
        p.started.connect(lambda proc=p:(self.retry.start(),self.try_ready()) if self.process is proc and self.starting else None)
        p.errorOccurred.connect(lambda code,proc=p:self.failure(proc.errorString()) if self.process is proc and code==QProcess.FailedToStart else None)
        p.finished.connect(lambda code,status,proc=p:self.finished(code,status) if self.process is proc else None);self.deadline.start(6000);p.start(path,args);return True
    def read(self):
        if self.process:self.tail=(self.tail+bytes(self.process.readAllStandardOutput()).decode('utf-8',errors='replace'))[-6000:]
    def try_ready(self):
        if not self.starting or self.probe or not self.process or self.process.state()!=QProcess.Running:return
        s=QTcpSocket(self);self.probe=s;s.connected.connect(self.connected)
        s.errorOccurred.connect(lambda ignored:self.clear_probe());s.connectToHost('127.0.0.1',int(self.config['rigctld_port']))
    def clear_probe(self):
        s=self.probe;self.probe=None
        if s:s.blockSignals(True);s.abort();s.deleteLater()
    def connected(self):
        self.clear_probe();self.starting=False;self.retry.stop();self.deadline.stop();self.ready.emit()
    def failure(self,message):
        if not self.stopping:self.failed.emit(message)
        self.stop()
    def stop(self):
        self.starting=False;self.stopping=True;self.retry.stop();self.deadline.stop();self.clear_probe()
        if self.process:
            if self.process.state()==QProcess.NotRunning:
                proc=self.process;QTimer.singleShot(0,lambda:self.finished(-1,QProcess.CrashExit) if self.process is proc else None)
            else:self.process.terminate();self.kill_timer.start(1200)
        else:self.stopped.emit()
    def kill(self):
        if self.process:self.process.kill()
    def finished(self,code,status):
        self.read();unexpected=not self.stopping;p=self.process;self.process=None
        self.retry.stop();self.deadline.stop();self.kill_timer.stop();self.clear_probe();self.starting=False
        if p:
            p.blockSignals(True)
            p.readyReadStandardOutput.disconnect();p.errorOccurred.disconnect();p.finished.disconnect();p.started.disconnect()
            p.setParent(None);p.deleteLater()
        if unexpected:self.failed.emit('rigctld exited: '+str(code)+' / '+self.tail[-1000:])
        self.stopped.emit()
