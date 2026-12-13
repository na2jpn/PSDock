import unittest,tempfile,json,hashlib,zipfile,os
from pathlib import Path
from psdock.updater import stage_zip,apply,safe_path,inspect_zip
class Updates(unittest.TestCase):
 def test_update_and_rollback(self):
  for fail in [False,True]:
   with tempfile.TemporaryDirectory() as d:
    r=Path(d);root=r/'app';root.mkdir();(root/'PSDock.exe').write_bytes(b'old');(root/'config').mkdir();(root/'config/a').write_bytes(b'keep')
    files={'PSDock.exe':b'new','runtime/updater.exe':b'helper','lang/ja.json':b'language'};m=dict(product='PSDock',kind='windows-full',schema=1,version='0.03',files=[dict(path=p,sha256=hashlib.sha256(b).hexdigest()) for p,b in files.items()]);zpath=r/'release.zip'
    with zipfile.ZipFile(zpath,'w') as z:
     for p,b in files.items():z.writestr('PSDock/'+p,b)
     z.writestr('PSDock/meta/release.json',json.dumps(m))
    with self.assertRaises(ValueError):inspect_zip(zpath,'0.04')
    stage_zip(zpath,'0.02',r/'stage',root);count=[0]
    def replace(a,b):
     count[0]+=1
     if fail and count[0]==3:raise OSError('injected failure')
     os.replace(a,b)
    if fail:
     with self.assertRaises(OSError):apply(root,r/'stage',r/'backup',replace)
     self.assertEqual((root/'PSDock.exe').read_bytes(),b'old');self.assertFalse((root/'runtime/updater.exe').exists())
    else:
     apply(root,r/'stage',r/'backup');self.assertEqual((root/'PSDock.exe').read_bytes(),b'new')
     with self.assertRaises(ValueError):stage_zip(zpath,'0.03',r/'other',root)
    self.assertEqual((root/'config/a').read_bytes(),b'keep')
    with zipfile.ZipFile(zpath,'a') as z:z.writestr('PSDock/config/a','overwrite')
    with self.assertRaises(ValueError):inspect_zip(zpath,'0.02')
 def test_paths(self):
  for p in ['../PSDock.exe','config/a','lang/../x','lang/a:b','/PSDock.exe','lang/NUL.txt','lang/a.','lang/a\\b']:
   with self.assertRaises(ValueError):safe_path(p)
