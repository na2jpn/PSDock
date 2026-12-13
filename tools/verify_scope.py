"""Validate original FTDI DLLs and notices before making a Windows distribution."""
import hashlib,json,struct
from pathlib import Path

def verify_ftdi(folder):
    folder=Path(folder);record=json.loads((folder/'bundle.json').read_text(encoding='utf-8'))
    for name,wanted in record['files'].items():
        if Path(name).name!=name:raise ValueError('Invalid FTDI manifest path')
        data=(folder/name).read_bytes()
        if hashlib.sha256(data).hexdigest()!=wanted:raise ValueError('FTDI file mismatch: '+name)
        if name.endswith('.dll'):
            offset=struct.unpack_from('<I',data,0x3c)[0]
            if data[offset:offset+4]!=b'PE\0\0' or struct.unpack_from('<H',data,offset+4)[0]!=0x8664:
                raise ValueError('FTDI DLL is not Windows x64: '+name)
    for name in ('LibFT4222-64.dll','ftd2xx.dll','LibFT4222.h','ftd2xx.h','python-ft4222-LICENSE.txt','FTDI_NOTICES.txt'):
        if name not in record['files']:raise ValueError('Incomplete FTDI manifest: '+name)
    return record
