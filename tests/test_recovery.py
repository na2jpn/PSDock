import unittest,tempfile,json,os,hashlib
from pathlib import Path
from psdock.updater import apply,recover
class RecoveryTests(unittest.TestCase):
 def test_interruption_recovered_on_next_launch(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);stage=root/'var/stage';(stage/'meta').mkdir(parents=True);(root/'PSDock.exe').write_bytes(b'old');(stage/'PSDock.exe').write_bytes(b'new');(stage/'meta/release.json').write_text(json.dumps({'files':[{'path':'PSDock.exe','sha256':hashlib.sha256(b'new').hexdigest()}]}));backup=root/'bak/update-safety/01';count=[0]
   def interrupt(a,b):
    count[0]+=1
    if count[0]==2:raise KeyboardInterrupt()
    os.replace(a,b)
   with self.assertRaises(KeyboardInterrupt):apply(root,stage,backup,interrupt)
   self.assertEqual((root/'PSDock.exe').read_bytes(),b'new');self.assertEqual(len(recover(root)),1);self.assertEqual((root/'PSDock.exe').read_bytes(),b'old');self.assertEqual(recover(root),[])
