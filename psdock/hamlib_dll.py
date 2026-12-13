"""Hamlib 4.7.2 public C API. Loaded only inside a per-radio worker.

ABI, model IDs and enums are checked against the bundled corresponding
source include/hamlib/{rig.h,riglist.h}; no private RIG struct offsets used.
"""
import ctypes as C
import os
import sys
from pathlib import Path

VERSION='4.7.2'
VFO=1 << 29
MODELS={'FT-710':1049,'FT-891':1036,'FT-991':1035,'FT-991A':1035,
        'FTDX10':1042,'FTDX101D':1040,'FTDX101MP':1044,'FTDX3000':1037,
        'FTX-1 Field':1051,'FTX-1 Optima':1051,
        'TS-590SG':2037,'TS-890S':2041,'TS-990S':2039}
FLOAT_LEVELS={'AF','RF','SQL','NR','RFPOWER','COMP','SWR','ALC',
              'MONITOR_GAIN','NB','RFPOWER_METER_WATTS'}
LEVELS=['AF','RF','SQL','NR','RFPOWER','COMP','CWPITCH','NOTCHF','ATT','PREAMP',
        'AGC','MONITOR_GAIN','NB','STRENGTH','SWR','ALC','RFPOWER_METER_WATTS']
FUNCS=['NB','NB2','NR','MON','COMP','TUNER','RIT','XIT','VSC','AIP','TONE']
MODES=['LSB','USB','AM','CW','RTTY','FM','CWR','RTTYR','PKTUSB','DSTAR']
# enum rig_function_e in 4.7.2 rig.h (starts at RIG_FUNCTION_INIT=0).
FUNCTIONS={'set_freq':4,'get_freq':5,'set_mode':6,'get_mode':7,
           'set_ptt':10,'get_ptt':11,'set_rit':24,'get_rit':25,'set_xit':26,'get_xit':27}

class Value(C.Union):
    _fields_=[('i',C.c_int),('f',C.c_float),('s',C.c_char_p)]

def library_path():
    from .core import ROOT
    base=ROOT.parent if getattr(sys,'frozen',False) and Path(sys.executable).stem=='hamlib-worker' and ROOT.name=='runtime' else ROOT
    return base/'runtime/hamlib/libhamlib-4.dll'

def bind(lib):
    p=C.c_void_p;v=C.c_uint;m=C.c_uint64;i=C.c_int
    signatures={
        'rig_init':(p,[i]),'rig_open':(i,[p]),'rig_close':(i,[p]),'rig_cleanup':(i,[p]),
        'rig_set_debug':(None,[i]),'rigerror':(C.c_char_p,[i]),
        'rig_token_lookup':(C.c_long,[p,C.c_char_p]),'rig_set_conf':(i,[p,C.c_long,C.c_char_p]),
        'rig_get_caps_cptr':(C.c_char_p,[i,i]),'rig_get_function_ptr':(p,[i,i]),
        'rig_get_freq':(i,[p,v,C.POINTER(C.c_double)]),'rig_set_freq':(i,[p,v,C.c_double]),
        'rig_get_mode':(i,[p,v,C.POINTER(m),C.POINTER(C.c_long)]),'rig_set_mode':(i,[p,v,m,C.c_long]),
        'rig_strrmode':(C.c_char_p,[m]),'rig_parse_mode':(m,[C.c_char_p]),
        'rig_passband_normal':(C.c_long,[p,m]),
        'rig_get_ptt':(i,[p,v,C.POINTER(i)]),'rig_set_ptt':(i,[p,v,i]),
        'rig_parse_level':(m,[C.c_char_p]),'rig_parse_func':(m,[C.c_char_p]),
        'rig_get_level':(i,[p,v,m,C.POINTER(Value)]),'rig_set_level':(i,[p,v,m,Value]),
        'rig_get_func':(i,[p,v,m,C.POINTER(i)]),'rig_set_func':(i,[p,v,m,i]),
        'rig_get_rit':(i,[p,v,C.POINTER(C.c_long)]),'rig_set_rit':(i,[p,v,C.c_long]),
        'rig_get_xit':(i,[p,v,C.POINTER(C.c_long)]),'rig_set_xit':(i,[p,v,C.c_long]),
    }
    for name in ('get_level','set_level','get_func','set_func'):
        signatures['rig_has_'+name]=(m,[p,m])
    for name,(restype,args) in signatures.items():
        f=getattr(lib,name);f.restype=restype;f.argtypes=args
    return lib

class Driver:
    def __init__(self,lib=None):
        self.directory=None;self.lib=lib;self.handle=None;self.opened=False;self.owned_tx=False;self.config={}
    def check(self,code):
        if code:
            detail=self.lib.rigerror(code)
            raise RuntimeError(f'Hamlib {code}: '+(detail.decode('utf-8','replace') if detail else 'operation failed'))
    def configure(self,name,value):
        token=self.lib.rig_token_lookup(self.handle,name.encode('ascii'))
        if token<=0:raise ValueError('Hamlib configuration unavailable: '+name)
        self.check(self.lib.rig_set_conf(self.handle,token,str(value).encode('ascii')))
    def open(self,config):
        self.config=dict(config);model=config.get('model','');model_id=MODELS.get(model)
        if not model_id:raise ValueError('Select a supported bundled Hamlib radio model')
        if not config.get('port') or config['port']=='AUTO' or str(config.get('baud'))=='AUTO':
            raise ValueError('Hamlib: select an explicit COM port and baud rate')
        if self.lib is None:
            if sys.platform!='win32':raise OSError('Bundled Hamlib DLL requires Windows x64')
            path=library_path()
            if not path.is_file():raise FileNotFoundError('Bundled Hamlib DLL missing: '+str(path))
            self.directory=os.add_dll_directory(str(path.parent));self.lib=bind(C.CDLL(str(path)))
        self.lib.rig_set_debug(0);self.model_id=model_id
        self.handle=self.lib.rig_init(model_id)
        if not self.handle:raise RuntimeError('Hamlib rig_init failed')
        try:
            # Query the pinned library, instead of trusting a user-entered numeric ID.
            name=self.lib.rig_get_caps_cptr(model_id,2)
            if not name:raise ValueError('Model absent from bundled Hamlib')
            self.configure('rig_pathname',config['port']);self.configure('serial_speed',int(config['baud']))
            self.configure('timeout',500);self.configure('retry',0)
            for key in ('stop_bits','dtr_state','rts_state'):
                value=config.get(key,'default')
                if value!='default':self.configure(key,value)
            self.check(self.lib.rig_open(self.handle));self.opened=True
        except Exception:self.close();raise
    def supports(self,command):return bool(self.lib.rig_get_function_ptr(self.model_id,FUNCTIONS[command]))
    def available(self,kind,setting=False):
        parse=self.lib.rig_parse_level if kind=='level' else self.lib.rig_parse_func
        has=getattr(self.lib,'rig_has_'+('set_' if setting else 'get_')+kind)
        return [n for n in (LEVELS if kind=='level' else FUNCS) if (mask:=parse(n.encode())) and has(self.handle,mask)]
    def call(self,text):
        args=text.split();cmd=args.pop(0);setting=cmd.startswith('set_')
        if cmd in ('get_level','set_level','get_func','set_func') and args==['?']:
            return ['Available: '+' '.join(self.available(cmd.split('_')[1],setting))]
        if cmd=='set_mode' and args==['?']:
            return ['Modes: '+' '.join(n for n in MODES if self.lib.rig_passband_normal(self.handle,self.lib.rig_parse_mode(n.encode()))>0)]
        if cmd=='dump_caps':
            return ['Can '+name.replace('_',' ')+': '+('Y' if self.supports(name) else 'N')
                    for name in ('set_ptt','get_ptt','set_rit','get_rit','set_xit','get_xit')]
        if cmd in ('get_freq','set_freq','get_mode','set_mode','get_ptt','set_ptt','get_rit','set_rit','get_xit','set_xit'):
            if not self.supports(cmd):raise ValueError('Unsupported Hamlib command: '+cmd)
        if cmd=='get_freq':
            value=C.c_double();self.check(self.lib.rig_get_freq(self.handle,VFO,C.byref(value)))
            return [f'Frequency: {value.value:.0f}']
        if cmd=='set_freq':
            self.check(self.lib.rig_set_freq(self.handle,VFO,float(args[0])));return []
        if cmd=='get_mode':
            mode=C.c_uint64();width=C.c_long();self.check(self.lib.rig_get_mode(self.handle,VFO,C.byref(mode),C.byref(width)))
            return ['Mode: '+self.lib.rig_strrmode(mode.value).decode(),f'Passband: {width.value}']
        if cmd=='set_mode':
            mode=self.lib.rig_parse_mode(args[0].encode())
            if not mode:raise ValueError('Unknown mode')
            self.check(self.lib.rig_set_mode(self.handle,VFO,mode,int(args[1])));return []
        if cmd=='get_ptt':
            value=C.c_int();self.check(self.lib.rig_get_ptt(self.handle,VFO,C.byref(value)))
            if value.value==0:self.owned_tx=False
            return [f'PTT: {int(value.value!=0)}']
        if cmd=='set_ptt':
            value=bool(int(args[0]))
            if value and not self.config.get('allow_tx'):raise ValueError('PTT disabled')
            if value:
                old=C.c_int();self.check(self.lib.rig_get_ptt(self.handle,VFO,C.byref(old)))
                if old.value:raise ValueError('Radio already transmitting')
                # Keep ownership even when a timeout makes the command result uncertain.
                self.owned_tx=True
            self.check(self.lib.rig_set_ptt(self.handle,VFO,int(value)));return []
        if cmd in ('get_level','set_level','get_func','set_func'):
            kind=cmd.split('_')[1];name=args[0]
            if name not in self.available(kind,setting):raise ValueError('Unsupported '+kind+': '+name)
            mask=getattr(self.lib,'rig_parse_'+kind)(name.encode());value=Value() if kind=='level' else C.c_int()
            attr='f' if name in FLOAT_LEVELS else 'i'
            if setting:
                if kind=='level':setattr(value,attr,float(args[1]) if attr=='f' else int(args[1]))
                else:value.value=int(args[1])
                self.check(getattr(self.lib,'rig_'+cmd)(self.handle,VFO,mask,value if kind=='level' else value.value));return []
            self.check(getattr(self.lib,'rig_'+cmd)(self.handle,VFO,mask,C.byref(value)))
            return ['Value: '+str(getattr(value,attr) if kind=='level' else value.value)]
        if cmd in ('get_rit','get_xit','set_rit','set_xit'):
            if setting:self.check(getattr(self.lib,'rig_'+cmd)(self.handle,VFO,int(args[0])));return []
            value=C.c_long();self.check(getattr(self.lib,'rig_'+cmd)(self.handle,VFO,C.byref(value)));return [f'Offset: {value.value}']
        raise ValueError('Unknown worker command')
    def close(self):
        if self.handle:
            if self.opened:
                if self.owned_tx:
                    # Best effort only: GUI retains uncertainty until OFF was read back.
                    self.lib.rig_set_ptt(self.handle,VFO,0)
                self.lib.rig_close(self.handle)
            self.lib.rig_cleanup(self.handle);self.handle=None;self.opened=False
        if self.directory:self.directory.close();self.directory=None
