"""Standalone stdlib updater; also built as a separate, temporary Windows helper."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
import zipfile

ALLOWED = {'runtime','assets','docs','lang','meta'}

class UpdateError(ValueError):
    def __init__(self,code,message):super().__init__(message);self.code=code

class UpdateCancelled(Exception):pass

def checkpoint(cancelled):
    if cancelled and cancelled():raise UpdateCancelled()

def report(progress,phase,done,total,name=''):
    if progress:progress(dict(phase=phase,done=done,total=total,name=name))

def stream_hash(stream,cancelled=None,progress=None,phase='validate',offset=0,total=0,name='',destination=None):
    value=hashlib.sha256();count=0
    while True:
        checkpoint(cancelled);chunk=stream.read(1024*1024)
        if not chunk:break
        value.update(chunk);count+=len(chunk)
        if destination is not None:destination.write(chunk)
        report(progress,phase,offset+count,total,name)
    checkpoint(cancelled);return value.hexdigest()
def safe_path(name):
    if not isinstance(name,str) or not name or any(ord(c)<32 or c in '\\:<>"|?*' for c in name): raise ValueError('Invalid path')
    parts=name.split('/')
    if any(p in ('','.','..') or p.endswith((' ','.')) or re.match(r'(?i)^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)',p) for p in parts): raise ValueError('Invalid path: '+name)
    if name!='PSDock.exe' and (len(parts)<2 or parts[0] not in ALLOWED): raise ValueError('Protected path: '+name)
    return name

def version(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d+(\.\d+){1,3}',value): raise ValueError('Invalid version')
    from fractions import Fraction
    parts=value.split('.')
    # Two-part product versions are decimal releases: 0.3 < 0.31 < 0.4.
    return (int(parts[0]),Fraction(int(parts[1]),10**len(parts[1]))) + tuple(map(int,parts[2:])) + (0,)*(4-len(parts))

def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def write_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(path.name+'.tmp')
    with temp.open('w',encoding='utf-8') as stream:json.dump(data,stream);stream.flush();os.fsync(stream.fileno())
    os.replace(temp,path)

def restore(root,backup,journal):
    root=Path(root);backup=Path(backup)
    for name in reversed(journal['paths']):
        path=target(root,name);temp=path.with_name(path.name+'.psdock-update')
        if name in journal['existing']:
            path.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(backup/name,temp);os.replace(temp,path)
        else:path.unlink(missing_ok=True)
        temp.unlink(missing_ok=True)

def recover(root):
    root=Path(root);results=[]
    for path in sorted((root/'bak/update-safety').glob('*/journal.json')):
        journal=json.loads(path.read_text(encoding='utf-8'))
        if journal.get('phase')=='applying':
            restore(root,path.parent,journal);journal['phase']='recovered';write_json(path,journal);results.append(str(path.parent))
    return results


def inspect_zip(archive,current,progress=None,cancelled=None,verify_payload=True):
    checkpoint(cancelled);report(progress,'validate',0,0)
    with zipfile.ZipFile(archive) as z:
        infos=[i for i in z.infolist() if not i.is_dir()]
        if len(infos)>20000 or sum(i.file_size for i in infos)>4*1024**3: raise ValueError('ZIP too large')
        names=[i.filename for i in infos]
        if len({n.casefold() for n in names})!=len(names): raise ValueError('Duplicate ZIP paths')
        manifests=[n for n in names if n=='meta/release.json' or n.endswith('/meta/release.json')]
        if len(manifests)!=1: raise UpdateError('release_zip','Release manifest missing or ambiguous; source ZIP is not an update')
        prefix=manifests[0][:-len('meta/release.json')]
        if prefix and (prefix.count('/')!=1 or prefix.startswith(('/', '.'))): raise ValueError('Invalid ZIP root')
        if z.getinfo(manifests[0]).file_size>4_000_000:raise ValueError('Release manifest too large')
        m=json.loads(z.read(manifests[0]))
        if m.get('product')!='PSDock' or m.get('kind')!='windows-full' or m.get('schema')!=1: raise UpdateError('release_zip','Not a PSDock Windows release')
        if version(m.get('version'))<version(current): raise UpdateError('older','Downgrade refused')
        rows=m.get('files')
        if not isinstance(rows,list) or not rows: raise ValueError('Empty file list')
        expected={}; seen=set()
        for row in rows:
            p=safe_path(row['path']); h=row['sha256']
            if p=='meta/release.json' or p.casefold() in seen or not re.fullmatch('[0-9a-f]{64}',h): raise ValueError('Invalid manifest entry')
            seen.add(p.casefold());expected[p]=h
        if 'PSDock.exe' not in expected or 'runtime/updater.exe' not in expected: raise ValueError('Required executable missing')
        if set(names)!={prefix+p for p in expected}|{manifests[0]}: raise ValueError('ZIP contains unlisted files')
        total=sum(i.file_size for i in infos if i.filename!=manifests[0]);done=0
        for i in infos:
            checkpoint(cancelled)
            safe_path(i.filename[len(prefix):])
            if stat.S_ISLNK(i.external_attr>>16): raise ValueError('Symlink refused')
            if verify_payload and i.filename!=manifests[0]:
                with z.open(i) as stream:actual=stream_hash(stream,cancelled,progress,'validate',done,total,i.filename)
                if actual!=expected[i.filename[len(prefix):]]:raise UpdateError('hash','Hash mismatch: '+i.filename)
                done+=i.file_size
        return m,prefix

def stage_zip(archive,current,folder,root,progress=None,cancelled=None):
    # Hash while extracting: one decompression pass, with cancellable byte progress.
    m,prefix=inspect_zip(archive,current,progress,cancelled,verify_payload=False)
    checkpoint(cancelled);folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    try:
        with zipfile.ZipFile(archive) as z:
            total=sum(z.getinfo(prefix+r['path']).file_size for r in m['files']);done=0
            report(progress,'prepare',0,total)
            for row in m['files']:
                checkpoint(cancelled);p=folder/row['path'];p.parent.mkdir(parents=True,exist_ok=True)
                with z.open(prefix+row['path']) as src,p.open('wb') as dest:
                    actual=stream_hash(src,cancelled,progress,'prepare',done,total,row['path'],dest)
                if actual!=row['sha256']:raise UpdateError('hash','Hash mismatch: '+row['path'])
                done+=z.getinfo(prefix+row['path']).file_size
        # Use the already validated manifest, even if the archive changed between opens.
        write_json(folder/'meta/release.json',m)
        if version(m['version'])==version(current):
            report(progress,'compare',0,len(m['files']));identical=True
            for index,row in enumerate(m['files']):
                checkpoint(cancelled);p=Path(root)/row['path']
                if not p.is_file():identical=False;break
                with p.open('rb') as stream:actual=stream_hash(stream,cancelled)
                if actual!=row['sha256']:identical=False;break
                report(progress,'compare',index+1,len(m['files']),row['path'])
            if identical:raise UpdateError('identical','Same version and identical contents')
        checkpoint(cancelled);report(progress,'ready',1,1);return m
    except BaseException:
        shutil.rmtree(folder,ignore_errors=True);raise

def target(root,name):
    p=root/safe_path(name)
    if not p.resolve().is_relative_to(root.resolve()) or any(x.is_symlink() for x in [p,*p.parents]): raise ValueError('Target symlink refused')
    return p

def apply(root,stage,backup,replace=os.replace):
    root,stage,backup=map(Path,(root,stage,backup));m=json.loads((stage/'meta/release.json').read_text(encoding='utf-8'))
    rows=m['files']; paths=[safe_path(r['path']) for r in rows]+['meta/release.json']
    for r in rows:
        if digest(stage/r['path'])!=r['sha256']: raise ValueError('Staged hash mismatch')
    for name in paths: target(root,name)
    backup.mkdir(parents=True,exist_ok=False); existing=[]
    for name in paths:
        p=target(root,name)
        if p.exists():
            dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest);existing.append(name)
    journal={'paths':paths,'existing':existing,'phase':'applying'};write_json(backup/'journal.json',journal)
    touched=[]
    try:
        for name in paths:
            p=target(root,name);p.parent.mkdir(parents=True,exist_ok=True)
            temp=p.with_name(p.name+'.psdock-update');shutil.copy2(stage/name,temp);touched.append(name);replace(temp,p)
        for r in rows:
            if digest(root/r['path'])!=r['sha256']: raise OSError('Installed hash mismatch')
    except Exception:
        restore(root,backup,journal);journal['phase']='rolled-back';write_json(backup/'journal.json',journal)
        raise
    journal['phase']='completed';write_json(backup/'journal.json',journal)
    # Retain ten completed update backups; never remove unresolved/failed transactions.
    completed=[]
    for path in backup.parent.glob('*/journal.json'):
        try:
            if json.loads(path.read_text(encoding='utf-8')).get('phase')=='completed':completed.append(path.parent)
        except (OSError,ValueError):pass
    for old in sorted(completed,reverse=True)[10:]:shutil.rmtree(old)

def wait_parent(pid):
    if sys.platform=='win32':
        import ctypes
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.OpenProcess.argtypes=[ctypes.c_uint32,ctypes.c_int,ctypes.c_uint32];k.OpenProcess.restype=ctypes.c_void_p
        k.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_uint32];k.WaitForSingleObject.restype=ctypes.c_uint32
        k.CloseHandle.argtypes=[ctypes.c_void_p];k.CloseHandle.restype=ctypes.c_int
        handle=k.OpenProcess(0x100000,False,pid)
        if handle:
            try:
                if k.WaitForSingleObject(ctypes.c_void_p(handle),60000)!=0: raise TimeoutError('PSDock did not exit')
            finally:k.CloseHandle(ctypes.c_void_p(handle))
        elif ctypes.get_last_error()!=87:raise ctypes.WinError(ctypes.get_last_error())
    else:
        for _ in range(600):
            try:os.kill(pid,0)
            except ProcessLookupError:return
            time.sleep(.1)
        raise TimeoutError('PSDock did not exit')

def main():
    job=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'));root=Path(job['root']);status=root/'var/update-result.json'
    result={'success':False,'message':''};en=job.get('language')=='en'
    try:
        wait_parent(job['pid'])
    except Exception as e:
        status.parent.mkdir(parents=True,exist_ok=True);status.write_text(json.dumps({'success':False,'message':str(e)}),encoding='utf-8')
        if sys.platform=='win32':
            import ctypes
            text='PSDock did not exit. The update was cancelled.' if en else 'PSDockの終了を確認できないため、更新を中止しました。'
            ctypes.windll.user32.MessageBoxW(0,text+'\n'+str(e),'PSDock update',0x10)
        return 1
    try:
        apply(root,job['stage'],job['backup']);result.update(success=True,message='Update completed' if en else '更新が完了しました。')
    except Exception as e:result['message']=('Update failed. ' if en else '更新できませんでした。\n')+str(e)
    status.parent.mkdir(parents=True,exist_ok=True);status.write_text(json.dumps(result),encoding='utf-8')
    try:
        environment=dict(os.environ);environment['PYINSTALLER_RESET_ENVIRONMENT']='1'
        subprocess.Popen([str(root/'PSDock.exe')],cwd=root,env=environment)
    except OSError as e:
        result['success']=False;result['message']+=('; restart failed: ' if en else '\n再起動できませんでした：')+str(e);status.write_text(json.dumps(result),encoding='utf-8')
        if sys.platform=='win32':
            import ctypes
            ctypes.windll.user32.MessageBoxW(0,result['message'],'PSDock update',0x10)
    if result['success']:shutil.rmtree(Path(job['stage']),ignore_errors=True)
    return 0 if result['success'] else 1
if __name__=='__main__':raise SystemExit(main())
