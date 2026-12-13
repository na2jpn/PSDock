"""Cancellable QProcess transport for each radio's own DLL worker."""
import json
import sys
from PySide6.QtCore import QObject,QProcess,QTimer,Signal,QByteArray
from .core import ROOT

class DllTransport(QObject):
    ready=Signal()
    readyRead=Signal()
    failed=Signal(str)
    stopped=Signal()
    def __init__(self,parent=None):
        super().__init__(parent);self.process=QProcess(self);self.completed=False;self.initialized=False;self.closing=False;self.buffer=bytearray();self.output=bytearray();self.tail=''
        self.kill_timer=QTimer(self);self.kill_timer.setSingleShot(True);self.kill_timer.timeout.connect(self.process.kill)
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.readyReadStandardError.connect(self.read_error)
        self.process.errorOccurred.connect(self.error)
        self.process.finished.connect(self.finished)
    def start(self,config):
        self.process.started.connect(lambda:self.process.write((json.dumps(config)+'\n').encode()))
        if getattr(sys,'frozen',False):
            self.process.start(str(ROOT/'runtime/hamlib-worker.exe'),[])
        else:
            self.process.setWorkingDirectory(str(ROOT));self.process.start(sys.executable,['-m','psdock.hamlib_worker'])
    def read_error(self):
        self.tail=(self.tail+bytes(self.process.readAllStandardError()).decode('utf-8','replace'))[-4000:]
    def read(self):
        self.buffer.extend(bytes(self.process.readAllStandardOutput()))
        if len(self.buffer)>65536:
            if not self.closing:self.failed.emit('Invalid Hamlib worker response')
            self.close();return
        if self.closing:return
        if not self.initialized:
            while b'\n' in self.buffer:
                line,_,rest=self.buffer.partition(b'\n');self.buffer[:]=rest
                if line.strip()==b'@READY':self.initialized=True;self.ready.emit();break
                if line.startswith(b'@ERROR '):
                    try:message=json.loads(line[7:])
                    except ValueError:message=line.decode('utf-8','replace')
                    self.failed.emit(str(message));return
        if self.initialized and self.buffer:
            self.output.extend(self.buffer);self.buffer.clear();self.readyRead.emit()
    def write(self,data):return self.process.write(data)
    def readAll(self):
        data=QByteArray(bytes(self.output));self.output.clear();return data
    def close(self):
        if self.closing:return
        self.closing=True
        if self.process.state()!=QProcess.NotRunning:
            if self.initialized:self.process.write(b'@QUIT\n');self.process.closeWriteChannel()
            else:self.process.kill()
            self.kill_timer.start(1500)
        else:QTimer.singleShot(0,self.complete)
    def error(self,code):
        if code==QProcess.FailedToStart:
            if not self.closing:self.failed.emit(self.process.errorString())
            self.close()
    def finished(self,code,status):
        self.kill_timer.stop();self.read_error()
        if not self.closing:self.failed.emit('Hamlib worker ended: '+self.tail.strip())
        self.complete()
    def complete(self):
        if self.completed:return
        self.completed=True;self.stopped.emit()
