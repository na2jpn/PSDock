"""Optional native API check. Uses Hamlib Dummy only, never a serial radio.

python tools/check_hamlib_dummy.py --library PATH_TO_HAMLIB
Windows example: runtime/hamlib/libhamlib-4.dll
Linux example: a locally built 4.7.2 src/.libs/libhamlib.so
"""
import argparse,ctypes as C,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from psdock.hamlib_dll import Driver,MODELS,bind

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--library',required=True);args=parser.parse_args()
    path=Path(args.library).resolve();directory=os.add_dll_directory(str(path.parent)) if os.name=='nt' else None
    d=None
    try:
        lib=bind(C.CDLL(str(path)));lib.rig_set_debug(0)
        d=Driver(lib);d.model_id=1;d.config={'allow_tx':True};d.handle=lib.rig_init(1)
        if not d.handle:raise RuntimeError('Dummy initialization failed')
        d.check(lib.rig_open(d.handle));d.opened=True
        d.call('set_freq 14074000');assert d.call('get_freq')==['Frequency: 14074000']
        d.call('set_mode USB 2400');assert d.call('get_mode')[0]=='Mode: USB'
        d.call('set_level AF 0.42');assert abs(float(d.call('get_level AF')[0].split(':')[1])-.42)<1e-5
        d.call('set_func NB 1');assert d.call('get_func NB')==['Value: 1']
        d.call('set_rit 200');assert d.call('get_rit')==['Offset: 200']
        assert d.call('get_ptt')==['PTT: 0']
        d.call('set_ptt 1');assert d.call('get_ptt')==['PTT: 1']
        d.call('set_ptt 0');assert d.call('get_ptt')==['PTT: 0']
        for command in ('get_level ?','set_level ?','get_func ?','set_func ?','set_mode ?','dump_caps'):
            assert d.call(command)
        # Initializing/cleaning capabilities does not open any physical radio.
        for model,identity in MODELS.items():
            h=lib.rig_init(identity)
            if not h:raise RuntimeError('Missing bundled model: '+model)
            try:assert lib.rig_get_caps_cptr(identity,2)
            finally:lib.rig_cleanup(h)
        print('Hamlib native Dummy: frequency/mode/float level/function/RIT/PTT readbacks, capabilities and all 13 target model aliases passed.')
    finally:
        if d:d.close()
        if directory:directory.close()
    return 0

if __name__=='__main__':raise SystemExit(main())
