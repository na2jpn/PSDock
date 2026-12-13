"""Experimental, receive-only FT-710 USB SPI scope.

FTDI API binding is local; unmodified Windows x64 FTDI runtime DLLs and their
notices are bundled. Protocol field locations are in docs/SCOPE_PROTOCOLS.md.
CAT remains owned by Hamlib. Never open an arbitrary FTDI device by description.
"""
import ctypes as C
from ctypes.util import find_library
from pathlib import Path
import sys
import threading
import time
from PySide6.QtCore import QThread,Signal
from .core import ROOT
from .rf_scope import ScopeFrame

SPANS=(1000,2000,5000,10000,20000,50000,100000,200000,500000,1000000)
MARKER=bytes.fromhex('ff01ee01')
_claims=set()
_claim_lock=threading.Lock()


class ScopeUnavailable(Exception):
    pass


def parse_frame(raw):
    if len(raw)!=4096 or raw[-4:]!=MARKER:
        raise ValueError('FT-710 frame length/sync')
    metadata=raw[2900:3050]
    if metadata[22]&0x80:
        raise ScopeUnavailable('scope_tx')
    span_index=metadata[32]
    if span_index>=len(SPANS):
        raise ValueError('FT-710 span')
    frequency_bytes=metadata[64:69]
    if any(v>>4>9 or v&15>9 for v in frequency_bytes):
        raise ValueError('FT-710 frequency')
    frequency=int(frequency_bytes.hex())
    if not 30000<=frequency<=75000000:
        raise ValueError('FT-710 frequency range')
    # Only CENTER is enabled until FIX/CURSOR pixel origin is hardware-verified.
    if metadata[52]!=0:
        raise ScopeUnavailable('scope_center_required')
    width=SPANS[span_index]
    pixels=bytes(v^255 for v in raw[:850])
    return ScopeFrame(frequency-width//2,frequency+width//2,pixels,255)


class FtdiDevice:
    def __init__(self,directory=''):
        self.handle=C.c_void_p();self.initialized=False
        folders=[Path(directory)] if directory else [ROOT/'runtime/ftdi']
        self.dll_directory=None
        if sys.platform=='win32':
            import os
            for folder in folders:
                if (folder/'LibFT4222-64.dll').is_file():
                    self.dll_directory=os.add_dll_directory(str(folder.resolve()))
                    self.spi=C.WinDLL(str(folder/'LibFT4222-64.dll'))
                    self.usb=C.WinDLL(str(folder/'ftd2xx.dll'))
                    break
            else:raise ScopeUnavailable('scope_driver_missing')
        else:
            try:
                explicit=next((str(p/'libft4222.so') for p in folders if (p/'libft4222.so').is_file()),None)
                if sys.platform=='darwin':explicit=next((str(p/'libft4222.dylib') for p in folders if (p/'libft4222.dylib').is_file()),None)
                library=explicit or find_library('ft4222')
                if not library:raise OSError('LibFT4222 missing')
                self.spi=C.CDLL(library)
                self.usb=self.spi if hasattr(self.spi,'FT_OpenEx') else C.CDLL(find_library('ftd2xx') or 'libftd2xx.so')
            except OSError as error:raise ScopeUnavailable('scope_driver_missing') from error
        self.bind(self.usb,'FT_CreateDeviceInfoList',[C.POINTER(C.c_uint32)])
        self.bind(self.usb,'FT_GetDeviceInfoDetail',[C.c_uint32]+[C.POINTER(C.c_uint32)]*4+[C.c_void_p,C.c_void_p,C.POINTER(C.c_void_p)])
        self.bind(self.usb,'FT_OpenEx',[C.c_void_p,C.c_uint32,C.POINTER(C.c_void_p)])
        self.bind(self.usb,'FT_Close',[C.c_void_p])
        self.bind(self.usb,'FT_SetTimeouts',[C.c_void_p,C.c_uint32,C.c_uint32])
        self.bind(self.usb,'FT_SetLatencyTimer',[C.c_void_p,C.c_ubyte])
        self.bind(self.spi,'FT4222_SPIMaster_Init',[C.c_void_p,C.c_int,C.c_int,C.c_int,C.c_int,C.c_ubyte])
        self.bind(self.spi,'FT4222_SetClock',[C.c_void_p,C.c_int])
        self.bind(self.spi,'FT4222_UnInitialize',[C.c_void_p])
        self.bind(self.spi,'FT4222_SPIMaster_SingleRead',[C.c_void_p,C.c_void_p,C.c_ushort,C.POINTER(C.c_ushort),C.c_uint32])

    @staticmethod
    def bind(library,name,args):
        f=getattr(library,name);f.argtypes=args;f.restype=C.c_uint32

    @staticmethod
    def check(code):
        if code:raise OSError('FTDI status '+str(code))

    def inventory(self):
        count=C.c_uint32();self.check(self.usb.FT_CreateDeviceInfoList(C.byref(count)))
        if count.value>128:raise OSError('Invalid FTDI inventory')
        result=[]
        for index in range(count.value):
            flags,kind,identity,location=(C.c_uint32() for _ in range(4))
            serial=C.create_string_buffer(64);description=C.create_string_buffer(256);handle=C.c_void_p()
            self.check(self.usb.FT_GetDeviceInfoDetail(index,C.byref(flags),C.byref(kind),C.byref(identity),C.byref(location),serial,description,C.byref(handle)))
            if identity.value==0x0403601c and description.value==b'FT4222 A' and serial.value:
                result.append(serial.value.decode('ascii'))
        return result

    def open(self,serial):
        self.check(self.usb.FT_OpenEx(serial.encode('ascii'),1,C.byref(self.handle)))
        try:
            self.check(self.usb.FT_SetTimeouts(self.handle,100,100))
            self.check(self.usb.FT_SetLatencyTimer(self.handle,2))
            self.check(self.spi.FT4222_SPIMaster_Init(self.handle,1,6,1,0,1))
            self.initialized=True
            self.check(self.spi.FT4222_SetClock(self.handle,1)) # SYS_CLK_24
        except Exception:
            self.close();raise

    def read(self,length):
        data=C.create_string_buffer(length);received=C.c_ushort()
        self.check(self.spi.FT4222_SPIMaster_SingleRead(self.handle,data,length,C.byref(received),False))
        return data.raw[:received.value]

    def close(self):
        if self.handle.value:
            try:
                if self.initialized:self.spi.FT4222_UnInitialize(self.handle)
            finally:self.usb.FT_Close(self.handle);self.handle=C.c_void_p()
        if self.dll_directory:self.dll_directory.close();self.dll_directory=None


class Ft710Scope(QThread):
    frameReady=Signal(object)
    stateReady=Signal(str)
    inventoryReady=Signal(object)
    def __init__(self,config,parent=None,device_factory=FtdiDevice):
        super().__init__(parent);self.config=dict(config);self.device_factory=device_factory
        self.cancel=threading.Event();self.detail=''

    def stop(self):
        self.cancel.set()

    def run(self):
        device=None;claimed=None
        try:
            device=self.device_factory(self.config.get('ftdi_directory',''))
            serial=self.config.get('scope_device_serial','').strip()
            available=device.inventory()
            if self.config.get('_inventory_only'):
                self.inventoryReady.emit(available);return
            if not serial:
                if self.config.get('_ft710_count',1)!=1 or len(available)!=1:
                    raise ScopeUnavailable('scope_device_select')
                serial=available[0]
            if serial not in available:raise ScopeUnavailable('scope_device_missing')
            with _claim_lock:
                if serial in _claims:raise ScopeUnavailable('scope_device_busy')
                _claims.add(serial);claimed=serial
            device.open(serial);self.stateReady.emit('scope_waiting')
            last_emit=0;sync=bytearray();errors=0;last_state=''
            while not self.cancel.is_set():
                raw=device.read(4096)
                if len(raw)!=4096 or raw[-4:]!=MARKER:
                    # A bounded, cancellable byte clock aligns to the idle marker.
                    sync.clear()
                    for _ in range(8192):
                        if self.cancel.is_set():break
                        value=device.read(1)
                        if not value:break
                        sync.extend(value);sync[:]=sync[-16:]
                        if sync==MARKER*4:break
                    errors+=1
                    if errors>5:raise ScopeUnavailable('scope_sync_failed')
                    continue
                try:frame=parse_frame(raw)
                except ScopeUnavailable as error:
                    state=str(error)
                    if state!=last_state:self.stateReady.emit(state);self.frameReady.emit(None);last_state=state
                    self.cancel.wait(.05);continue
                except ValueError:
                    errors+=1
                    if errors>20:raise ScopeUnavailable('scope_sync_failed')
                    continue
                errors=0;now=time.monotonic()
                if now-last_emit>=.1:
                    last_emit=now;last_state='scope_rf';self.stateReady.emit(last_state);self.frameReady.emit(frame)
                self.cancel.wait(.02)
        except ScopeUnavailable as error:
            self.detail=str(error);self.stateReady.emit(str(error));self.frameReady.emit(None)
        except Exception as error:
            self.detail=str(error);self.stateReady.emit('scope_failed');self.frameReady.emit(None)
        finally:
            if device is not None:
                try:device.close()
                except Exception:pass
            if claimed is not None:
                with _claim_lock:_claims.discard(claimed)
