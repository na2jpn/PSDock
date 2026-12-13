"""Create a clean versioned full-source archive; never package user data."""
from pathlib import Path
import hashlib,json,sys,zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from psdock import VERSION
EXCLUDED={'.venv','__pycache__','.git','config','var','output','bak','log','logdata','logbook','dist','build','build-updater','build-hamlib','release'}

def main():
    output=ROOT.parent/f'PSDock_{VERSION}_FULL_SOURCE.zip'
    meta=ROOT/'meta';meta.mkdir(exist_ok=True)
    (meta/'source.json').write_text(json.dumps(dict(product='PSDock',version=VERSION,kind='full-source',base_version='0.34',date='2026-10-16'),indent=2)+'\n',encoding='utf-8')
    files=[p for p in sorted(ROOT.rglob('*')) if p.is_file() and not (set(p.relative_to(ROOT).parts)&EXCLUDED) and p.suffix not in ('.pyc','.tmp','.zip') and p.name!='source_manifest.json']
    manifest=dict(product='PSDock',version=VERSION,files=[dict(path=p.relative_to(ROOT).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in files])
    (meta/'source_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    files.append(meta/'source_manifest.json')
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for p in files:z.write(p,Path(f'PSDock_{VERSION}_FULL_SOURCE')/p.relative_to(ROOT))
    with zipfile.ZipFile(output) as z:
        if z.testzip():raise RuntimeError('ZIP CRC verification failed')
        for row in manifest['files']:
            if hashlib.sha256(z.read(f'PSDock_{VERSION}_FULL_SOURCE/'+row['path'])).hexdigest()!=row['sha256']:raise RuntimeError('Source hash mismatch')
    print(str(output));print(f'{len(files)} files, {output.stat().st_size} bytes; CRC and source hashes verified')
if __name__=='__main__':main()
