"""Verify the bundled PSRTTY-matched Hamlib 4.7.2 artifacts before packaging."""
from pathlib import Path
import hashlib,json,struct

ROOT=Path(__file__).resolve().parents[1]

def verify(folder=None):
    folder=Path(folder or ROOT/'runtime/hamlib')
    manifest=json.loads((folder/'bundle.json').read_text(encoding='utf-8'))
    if manifest['version']!='4.7.2':raise ValueError('Unexpected Hamlib version')
    for name,expected in manifest['sha256'].items():
        path=folder/name
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('Hamlib hash mismatch: '+name)
    for name in ('libhamlib-4.dll','libusb-1.0.dll','libwinpthread-1.dll'):
        raw=(folder/name).read_bytes();offset=struct.unpack_from('<I',raw,0x3c)[0]
        if raw[offset:offset+4]!=b'PE\0\0' or struct.unpack_from('<H',raw,offset+4)[0]!=0x8664:raise ValueError('Windows x64 DLL required: '+name)
    return manifest

if __name__=='__main__':
    manifest=verify();print('Bundled Hamlib '+manifest['version']+': hashes, source and x64 DLLs verified')
