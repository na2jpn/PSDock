"""One explicitly selected audio input per radio; bounded 10 Hz FFT processing."""
import numpy as np
from PySide6.QtCore import QObject,Signal,QTimer,QIODevice
from PySide6.QtMultimedia import QMediaDevices,QAudioSource,QAudioFormat,QAudio


def devices(direction='input'):
    values=QMediaDevices.audioInputs() if direction=='input' else QMediaDevices.audioOutputs()
    return [(bytes(d.id()).hex(),d.description()) for d in values]

def decode_pcm(raw,fmt,channel=0):
    kind=fmt.sampleFormat();mapping={QAudioFormat.Int16:'<i2',QAudioFormat.Int32:'<i4',QAudioFormat.Float:'<f4',QAudioFormat.UInt8:'u1'}
    dtype=mapping.get(kind)
    if dtype is None:raise ValueError('Unsupported audio sample format')
    unit=np.dtype(dtype).itemsize*fmt.channelCount();raw=raw[:len(raw)//unit*unit]
    samples=np.frombuffer(raw,dtype=dtype).reshape(-1,fmt.channelCount())[:,min(channel,fmt.channelCount()-1)].astype(np.float32)
    if kind==QAudioFormat.UInt8:samples=(samples-128)/128
    elif kind==QAudioFormat.Int16:samples/=32768
    elif kind==QAudioFormat.Int32:samples/=2147483648
    return np.nan_to_num(samples,copy=False,nan=0,posinf=0,neginf=0)

def spectrum(samples,rate,size=2048):
    if len(samples)<size:return None
    x=np.asarray(samples[-size:],dtype=np.float32);x=x-np.mean(x);win=np.hanning(size)
    levels=20*np.log10(np.maximum(np.abs(np.fft.rfft(x*win))*2/win.sum(),1e-7))
    return np.fft.rfftfreq(size,1/rate),np.clip(levels,-120,6)

class AudioInput(QObject):
    spectrumReady=Signal(object,object,int)
    status=Signal(str)
    levelReady=Signal(float)
    def __init__(self,parent=None,fft=True):
        super().__init__(parent);self.fft=fft;self.source=None;self.io=None;self.samples=np.empty(0,dtype=np.float32);self.tail=b'';self.timer=QTimer(self);self.timer.setInterval(100);self.timer.timeout.connect(self.analyze);self.channel=0
    def start(self,device_id,channel=0):
        self.stop();self.channel=channel
        device=next((d for d in QMediaDevices.audioInputs() if bytes(d.id()).hex()==device_id),None)
        if device is None:self.status.emit('audio_missing');return False
        fmt=QAudioFormat();fmt.setSampleRate(48000);fmt.setChannelCount(1);fmt.setSampleFormat(QAudioFormat.Int16)
        if not device.isFormatSupported(fmt):fmt=device.preferredFormat()
        self.format=fmt;self.source=QAudioSource(device,fmt,self);self.source.setBufferSize(fmt.bytesForDuration(200000))
        self.source.stateChanged.connect(self.state_changed);self.io=self.source.start()
        if self.io is None:self.stop();self.status.emit('audio_failed');return False
        self.io.readyRead.connect(self.read);self.timer.start();self.status.emit('audio_running');return True
    def read(self):
        if self.io is None:return
        raw=self.tail+bytes(self.io.readAll());unit=self.format.bytesPerFrame();length=len(raw)//unit*unit;self.tail=raw[length:]
        try:x=decode_pcm(raw[:length],self.format,self.channel)
        except ValueError:self.stop();self.status.emit('audio_failed');return
        self.samples=np.concatenate((self.samples,x))[-max(4096,self.format.sampleRate()//2):]
    def analyze(self):
        if not self.source:return
        self.levelReady.emit(min(1.,float(np.sqrt(np.mean(self.samples[-2048:]**2)))*4) if len(self.samples) else 0.)
        result=spectrum(self.samples,self.format.sampleRate()) if self.fft else None
        if result:self.spectrumReady.emit(result[0],result[1],self.format.sampleRate())
    def state_changed(self,state):
        if self.source and state==QAudio.StoppedState and self.source.error()!=QAudio.NoError:
            self.stop();self.status.emit('audio_failed')
    def stop(self):
        self.timer.stop();source=self.source;self.source=None;self.io=None;self.tail=b'';self.samples=np.empty(0,dtype=np.float32)
        if source:source.blockSignals(True);source.stop();source.deleteLater()
        self.levelReady.emit(0.);self.status.emit('audio_stopped')
