"""Application data only. Persistence and stable paths."""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent.parent
THEMES = {
    'blue': ('#303b4b', '#a9becf'), 'red': ('#492f36', '#e6b1b6'),
    'yellow': ('#45402a', '#e1d39b'), 'green': ('#2c4038', '#abd2b7'),
    'brown': ('#42362e', '#d5bda8'), 'purple': ('#3c3349', '#cab6df'),
    'gray': ('#303236', '#c4c7cd'), 'teal': ('#293f43', '#a1d3d3'),
}
PARTS = ['scope','frequency','band','mode','dial','meter','ptt','tune','monitor','breakin',
         'rx','noise','tx','levels','filter','notch','rit','vfo','tone','audioin','audioout',
         'cw','ft8','rtty','dstar','sstv','atv','connection']
FLOATABLE = {'scope','cw','ft8','rtty','dstar','sstv','atv'}
COMPACT = ['scope','frequency','band','mode','dial','meter']
DEFAULT_VISIBLE = ['connection'] + COMPACT + ['ptt','tune','rx','noise','levels','filter','rit','vfo']

def profile(index):
    return dict(enabled=index == 0, name='', model='', backend='civ', port='', baud=19200,
                address='94', theme='blue', frequency_color='#a9ded8',
                frequency=7100000 + index * 7000000, mode='LSB', step=100,
                mic_device='', mic_device_id='', speaker_device='', speaker_device_id='',
                audio_in='', audio_out='', audio_in_id='', audio_out_id='', audio_channel=0,
                rigctld_host='127.0.0.1', rigctld_port=4532+index*2, allow_tx=False,
                rigctld_mode='external', rigctld_path='', hamlib_model=0, hamlib_model_label='',
                stop_bits='default', hamlib_ptt='NONE', dtr_state='default', rts_state='default', hamlib_civ_override=False,
                preview_values={}, poll_ms=750, tx_timeout=180, layouts={}, hub_ports=[], hub_enabled=[],
                scope_source='auto', scope_mode='follow', scope_span=10000, scope_center=7100000,
                ftdi_directory='', scope_device_serial='')

def defaults():
    return dict(schema=1, language='ja', timezone='Asia/Tokyo', profiles=[profile(i) for i in range(3)],
                order=[0,1,2], view='single', active=0, geometry='', guide_geometry={}, grid_snap=True, ui_preview=False)

def merge(default, saved):
    result = deepcopy(default)
    for key, value in saved.items():
        if isinstance(result.get(key), dict) and isinstance(value, dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result

class Store:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.path = self.root / 'config' / 'settings.json'
        self.error = ''
        self.data = defaults()
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding='utf-8'))
                if not isinstance(raw, dict) or not isinstance(raw.get('profiles'), list) or len(raw['profiles']) != 3:
                    raise ValueError('Invalid settings structure')
                if raw.get('schema',1) != 1:
                    raise ValueError('Unsupported settings schema')
                if any(not isinstance(p,dict) for p in raw['profiles']):
                    raise ValueError('Invalid profile')
                self.data = merge(defaults(), raw)
                self.data['profiles'] = [merge(profile(i),p) for i,p in enumerate(raw['profiles'])]
                if 'language' not in raw:
                    self.data['language'] = 'en'
                if sorted(self.data['order']) != [0,1,2]:
                    self.data['order'] = [0,1,2]
                for p in self.data['profiles']:
                    # Upgrade only the unconfigured 0.31 Hamlib form; preserve explicit TCP setups.
                    from .hamlib_dll import MODELS
                    if (p.get('backend')=='hamlib' and p.get('model') in MODELS and not p.get('hamlib_model')
                        and not p.get('rigctld_path') and p.get('rigctld_mode')=='external'
                        and p.get('rigctld_host') in ('127.0.0.1','localhost')):
                        p['backend']='hamlib_dll';p['hamlib_model']=MODELS[p['model']];p['hamlib_model_label']=p['model']
                    if p['theme'] not in THEMES: p['theme'] = 'blue'
                    if not re.fullmatch(r'#[0-9a-fA-F]{6}',str(p['frequency_color'])): p['frequency_color'] = '#a9ded8'
                    p['frequency'] = max(1,min(100_000_000_000,int(p['frequency'])))
                    if p['step'] not in [1,10,100,1000,10000]: p['step'] = 100
            except (ValueError,TypeError,KeyError,OSError) as exc:
                self.error = str(exc)
        self.blocked = bool(self.error)

    def save(self):
        if self.blocked:
            raise OSError('Original settings were not overwritten: ' + self.error)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        backup = self.root / 'bak'
        if self.path.exists():
            backup.mkdir(parents=True,exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
            # Wall-clock timestamps may repeat during rapid saves (notably on Windows).
            # Continue past the highest retained sequence, even after old entries are pruned.
            prefix=f'settings-{stamp}_'
            sequence=max((int(p.stem[len(prefix):]) for p in backup.glob(prefix+'*.json')
                          if p.stem[len(prefix):].isdigit()),default=-1)+1
            previous=self.path.read_bytes()
            while True:
                candidate=backup/f'{prefix}{sequence:08d}.json'
                try:stream=candidate.open('xb')
                except FileExistsError:sequence+=1;continue
                try:
                    with stream:
                        stream.write(previous);stream.flush();os.fsync(stream.fileno())
                except OSError:
                    candidate.unlink(missing_ok=True);raise
                break
        fd, temp = tempfile.mkstemp(prefix='settings-',suffix='.tmp',dir=self.path.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as stream:
                json.dump(self.data,stream,ensure_ascii=False,indent=2)
                stream.flush(); os.fsync(stream.fileno())
            os.replace(temp,self.path)
        finally:
            if os.path.exists(temp): os.unlink(temp)
        if backup.exists():
            for old in sorted(backup.glob('settings-*.json'),reverse=True)[10:]: old.unlink()

class Translator:
    def __init__(self, language, root=ROOT):
        def read(name):
            try:
                data = json.loads((Path(root)/'lang'/f'{name}.json').read_text(encoding='utf-8'))
                return data if isinstance(data,dict) else {}
            except (OSError,ValueError): return {}
        self.en = read('en')
        self.local = read(language) if language in ['ja','en'] else self.en
    def __call__(self,key,**args):
        value = self.local.get(key,self.en.get(key,key))
        return str(value).format(**args)

def hub_mapping(port, count=2):
    match = re.fullmatch(r'COM([1-9][0-9]*)',port.upper())
    if not match or not 1 <= count <= 9: raise ValueError('COM / count')
    n = int(match.group(1))
    return [f'COM{n+200+100*i}' for i in range(count)]
