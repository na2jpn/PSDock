"""Private stdio worker: no TCP listener; GUI remains responsive to DLL stalls."""
import json
import sys
from .hamlib_dll import Driver

def main():
    driver=Driver()
    try:
        config=json.loads(sys.stdin.readline(65536));driver.open(config)
        print('@READY',flush=True)
        for raw in sys.stdin:
            if raw.strip()=='@QUIT':break
            text=raw.strip().removeprefix('+\\')
            try:
                lines=driver.call(text);reply=[text.split()[0]+':']+lines+['RPRT 0']
            except Exception as exc:
                print(str(exc),file=sys.stderr,flush=True);reply=[text.split()[0]+':','RPRT -1']
            print('\n'.join(reply),flush=True)
    except Exception as exc:print('@ERROR '+json.dumps(str(exc)),flush=True);return 1
    finally:driver.close()
    return 0

if __name__=='__main__':raise SystemExit(main())
