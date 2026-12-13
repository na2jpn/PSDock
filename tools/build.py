import os
"""Windows portable build; source ZIPs are deliberately not accepted as updates."""
from pathlib import Path
import sys,subprocess,shutil,json,hashlib,zipfile,importlib.metadata
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from psdock import VERSION
from psdock.updater import inspect_zip,digest

def collect_licenses(app):
    destination=app/'docs/third-party-licenses';destination.mkdir(parents=True,exist_ok=True);versions={}
    for name in ['PySide6','PySide6_Essentials','PySide6_Addons','shiboken6','numpy','tzdata','PyInstaller']:
        dist=importlib.metadata.distribution(name);versions[name]=dist.version
        for item in dist.files or []:
            if not any(token in str(item).lower() for token in ['license','copying','notice']):continue
            source=Path(dist.locate_file(item))
            if source.is_file():
                # RECORD can contain paths outside site-packages; preserve only a safe basename.
                folder=destination/name;folder.mkdir(exist_ok=True)
                unique=hashlib.sha256(str(item).encode()).hexdigest()[:8]+'-'+source.name
                shutil.copy2(source,folder/unique)
    python_license=Path(sys.base_prefix)/'LICENSE.txt'
    if python_license.is_file():shutil.copy2(python_license,destination/'Python-LICENSE.txt')
    (destination/'versions.json').write_text(json.dumps(versions,indent=2),encoding='utf-8')

def main():
    if sys.platform!='win32':raise SystemExit('Build the Windows release on Windows with Python 3.12.')
    from tools.verify_hamlib import verify
    verify()
    from psdock.fonts import verify_fonts
    verify_fonts(ROOT/'assets/fonts')
    from tools.verify_scope import verify_ftdi
    verify_ftdi(ROOT/'runtime/ftdi')
    if sys.maxsize<=2**32:raise SystemExit('Windows x64 Python is required for the bundled DLLs.')
    dist=ROOT/'dist';app=dist/'PSDock'
    if app.exists():
        if any((app/p).exists() for p in ['config','log','logdata','logbook','bak','output','var']):
            raise SystemExit('Build output contains user data. Move dist/PSDock elsewhere before rebuilding.')
        shutil.rmtree(app)
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed','--onedir',
                    '--icon',str(ROOT/'assets/psdock.ico'),'--name','PSDock','--contents-directory','runtime',
                    '--collect-data','tzdata','--add-data',str(ROOT/'psdock/radio_caps.json')+os.pathsep+'psdock','--distpath',str(dist),'--workpath',str(ROOT/'build'),
                    '--specpath',str(ROOT/'build'),str(ROOT/'main.py')],cwd=ROOT,check=True)
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed','--onefile',
                    '--name','updater','--distpath',str(app/'runtime'),'--workpath',str(ROOT/'build-updater'),
                    '--specpath',str(ROOT/'build-updater'),str(ROOT/'psdock/updater.py')],cwd=ROOT,check=True)
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--console','--onefile',
                    '--name','hamlib-worker','--distpath',str(app/'runtime'),'--workpath',str(ROOT/'build-hamlib'),
                    '--specpath',str(ROOT/'build-hamlib'),str(ROOT/'tools/hamlib_worker_entry.py')],cwd=ROOT,check=True)
    shutil.copytree(ROOT/'runtime/hamlib',app/'runtime/hamlib',dirs_exist_ok=True)
    shutil.copytree(ROOT/'runtime/ftdi',app/'runtime/ftdi',dirs_exist_ok=True)
    for name in ['lang','docs','assets']:shutil.copytree(ROOT/name,app/name,dirs_exist_ok=True)
    shutil.copy2(ROOT/'LICENSE',app/'docs/LICENSE.txt')
    collect_licenses(app);(app/'meta').mkdir(exist_ok=True)
    manifest={'product':'PSDock','version':VERSION,'kind':'windows-full','schema':1,'files':[]}
    for path in sorted(app.rglob('*')):
        if path.is_file() and path!=app/'meta/release.json':manifest['files'].append({'path':path.relative_to(app).as_posix(),'sha256':digest(path)})
    (app/'meta/release.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    for path in app.iterdir():
        if path.is_file() and path.name!='PSDock.exe':raise RuntimeError('Unexpected distribution root file: '+path.name)
    release=ROOT/'release';release.mkdir(exist_ok=True)
    # Copy only application-owned files listed by this build. Keep user data in place.
    destination=release/'PSDock'
    for path in sorted(app.rglob('*')):
        if path.is_file():
            target=destination/path.relative_to(app);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
    archive=release/f'PSDock_{VERSION}_WINDOWS.zip';temp=archive.with_suffix('.zip.tmp')
    with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as z:
        for path in sorted(app.rglob('*')):
            if path.is_file():z.write(path,Path('PSDock')/path.relative_to(app))
    inspect_zip(temp,'0.00');temp.replace(archive);print(archive)
if __name__=='__main__':main()
