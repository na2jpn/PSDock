"""Create and verify a root-relative source patch against the canonical 0.34 tree."""
from pathlib import Path
import hashlib,json,zipfile,sys,tempfile,shutil
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from psdock import VERSION
from tools.package_source import EXCLUDED

def inventory(root):
    return {p.relative_to(root).as_posix():p for p in sorted(root.rglob('*')) if p.is_file() and not set(p.relative_to(root).parts)&EXCLUDED and p.suffix not in ('.pyc','.tmp','.zip')}
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    base=ROOT.parent/'PSDock_0.34_FULL_SOURCE'
    if not base.is_dir():raise FileNotFoundError('Canonical 0.34 source tree required')
    meta=ROOT/'meta';meta.mkdir(exist_ok=True)
    (meta/'source.json').write_text(json.dumps(dict(product='PSDock',version=VERSION,kind='full-source',base_version='0.34',date='2026-10-16'),indent=2)+'\n',encoding='utf-8')
    files=inventory(ROOT);files.pop('meta/source_manifest.json',None)
    source=dict(product='PSDock',version=VERSION,files=[dict(path=k,sha256=digest(p)) for k,p in files.items()])
    (meta/'source_manifest.json').write_text(json.dumps(source,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    before,after=inventory(base),inventory(ROOT)
    removed=sorted(set(before)-set(after))
    if removed:raise RuntimeError('Deletion patch requires explicit handling: '+str(removed))
    changed={k:p for k,p in after.items() if k not in before or digest(before[k])!=digest(p)}
    manifest=dict(product='PSDock',kind='source-diff',base_version='0.34',version=VERSION,
                  base_archive_sha256='a71691835d07e9e27914e15db3faaf31e504fe48aeb8325a680e2ee8377c7221',
                  deleted=[],files=[dict(path=k,sha256=digest(p),base_sha256=digest(before[k]) if k in before else None) for k,p in changed.items()])
    output=ROOT.parent/f'PSDock_{VERSION}_DIFF.zip'
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for k,p in changed.items():z.write(p,k)
        z.writestr('meta/patch_035.json',json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    with zipfile.ZipFile(output) as z:
        if z.testzip():raise RuntimeError('CRC failed')
        for row in manifest['files']:
            if hashlib.sha256(z.read(row['path'])).hexdigest()!=row['sha256']:raise RuntimeError('Patch hash mismatch')
        # Overlay actual archive bytes onto the baseline and compare every source file.
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)
            for key,p in before.items():
                q=target/key;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,q)
            z.extractall(target)
            for key,p in after.items():
                if digest(target/key)!=digest(p):raise RuntimeError('Overlay differs: '+key)
    print(f'{output}\n{len(changed)} changed/new files + patch manifest; {output.stat().st_size} bytes')
    print('CRC, SHA256, and complete 0.34+patch overlay verified; no deletions or user data')
    print('SHA256 '+digest(output))
if __name__=='__main__':main()
