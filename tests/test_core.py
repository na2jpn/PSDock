import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime,timezone
from psdock.core import Store,Translator,hub_mapping,ROOT

class PersistenceTests(unittest.TestCase):
    def test_atomic_roundtrip_and_backup_limit(self):
        with tempfile.TemporaryDirectory(prefix='PSDock 日本語 ') as d:
            store=Store(d);store.data['future_extension']={'keep':True}
            store.data['profiles'][0]['name']='草加 IC-705'
            for i in range(13):store.data['active']=i%3;store.save()
            loaded=Store(d)
            self.assertEqual(loaded.data['profiles'][0]['name'],'草加 IC-705')
            self.assertEqual(loaded.data['future_extension'],{'keep':True})
            self.assertEqual(len(list((Path(d)/'bak').glob('*.json'))),10)
            self.assertEqual(list((Path(d)/'config').glob('*.tmp')),[])
    def test_repeated_timestamp_keeps_latest_ten_distinct_backups(self):
        with tempfile.TemporaryDirectory() as d, patch('psdock.core.datetime') as clock:
            clock.now.return_value=datetime(2026,10,16,2,4,0,tzinfo=timezone.utc)
            store=Store(d)
            for generation in range(16):
                store.data['generation']=generation;store.save()
            backups=sorted((Path(d)/'bak').glob('settings-*.json'))
            self.assertEqual(len(backups),10)
            self.assertEqual([json.loads(p.read_text(encoding='utf-8'))['generation'] for p in backups],list(range(5,15)))
            self.assertEqual(Store(d).data['generation'],15)
    def test_invalid_config_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'config/settings.json';path.parent.mkdir();path.write_text('{broken',encoding='utf-8')
            store=Store(d);self.assertTrue(store.error)
            with self.assertRaises(OSError):store.save()
            self.assertEqual(path.read_text(encoding='utf-8'),'{broken')
    def test_absent_language_english_and_fresh_japanese(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(d);self.assertEqual(store.data['language'],'ja');store.data.pop('language');store.save()
            self.assertEqual(Store(d).data['language'],'en')
    def test_translation_parity_and_fallback(self):
        ja=json.loads((ROOT/'lang/ja.json').read_text(encoding='utf-8'));en=json.loads((ROOT/'lang/en.json').read_text(encoding='utf-8'))
        self.assertEqual(set(ja),set(en));self.assertEqual(Translator('unknown')('file'),'File')
    def test_hub_numbering(self):
        self.assertEqual(hub_mapping('COM1'),['COM201','COM301'])
        self.assertEqual(hub_mapping('COM14',9)[-1],'COM1014')
        self.assertEqual(hub_mapping('COM200'),['COM400','COM500'])
        for bad in ['COM0','COM-1','../COM1','COM1x']:
            with self.assertRaises(ValueError):hub_mapping(bad)

if __name__=='__main__':unittest.main()
