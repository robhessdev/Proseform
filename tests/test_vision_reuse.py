import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from proseform_store import Drafts, DraftConflict
from proseform_vision import VisionBoard
from proseform_history import History
from proseform_backup import LibraryBackup


class VisionReuseTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)
        self.drafts, self.history, self.vision = Drafts(self.root), History(self.root), VisionBoard(self.root)
        self.image = 'data:image/png;base64,' + base64.b64encode(b'\x89PNG\r\n\x1a\nfictional').decode()
        self.source = self.vision.edit(dict(action='add',revision=0,title='Quiet platform',text='Preserved old note',caption='A quiet platform at dusk.',image=self.image))['cards'][0]
        self.card = self.drafts.change_timeline(dict(action='create',revision=0,title='Fictional scene',text='Keep this card text.'))['cards'][0]
        self.event = self.history.change(dict(action='create',revision=0,title='Arrival',text='Keep this event text.',year=2030))['events'][0]

    def request(self, target='storyboard', **extra):
        return dict(target=target,target_id=self.card['id'] if target=='storyboard' else self.event['id'],
                    target_revision=1,revision=1,source_id=self.source['id'],image_index=0,**extra)

    def test_explicit_reuse_is_idempotent_and_survives_source_removal_and_backup(self):
        before = self.vision.file.read_bytes()
        self.vision.reuse(self.request(),self.drafts,self.history)
        self.vision.reuse(self.request('timeline'),self.drafts,self.history)
        self.assertEqual(self.vision.file.read_bytes(),before)
        self.assertFalse(self.vision.reuse({**self.request(),'target_revision':2},self.drafts,self.history)['copied'])
        self.vision.edit(dict(action='remove',id=self.source['id'],revision=1))
        card = self.drafts.timeline()['cards'][0]
        event = self.history.load()['events'][0]
        self.assertEqual(card['text'],'Keep this card text.')
        self.assertEqual(event['text'],'Keep this event text.')
        self.assertEqual(card['vision_images'][0]['image'],self.image)
        self.assertEqual(event['vision_images'][0]['source_id'],self.source['id'])
        files,_ = LibraryBackup(self.drafts,self.history,self.vision,lambda:None).snapshot()
        for name in ('timeline.json','history.json'):
            self.assertIn(self.image,files[name].decode())
        restored = self.root/'restored'
        for name,content in files.items():
            path=restored/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
        self.assertEqual(Drafts(restored).timeline()['cards'][0]['vision_images'],card['vision_images'])

    def test_stale_missing_and_failed_writes_leave_destination_unchanged(self):
        before = (self.root/'timeline.json').read_bytes()
        for extra in ({'revision':0},{'target_revision':0},{'image_index':False},{'image_index':20},{'target_id':'f'*12}):
            with self.assertRaises((ValueError,DraftConflict)):
                self.vision.reuse({**self.request(),**extra},self.drafts,self.history)
            self.assertEqual((self.root/'timeline.json').read_bytes(),before)
        with patch('proseform_vision._write_atomic',side_effect=OSError('Fictional disk failure')):
            with self.assertRaises(OSError):self.vision.reuse(self.request(),self.drafts,self.history)
        self.assertEqual((self.root/'timeline.json').read_bytes(),before)

    def test_detach_preserves_original_and_caption_validation_preserves_old_notes(self):
        self.vision.reuse(self.request(),self.drafts,self.history)
        key=self.drafts.timeline()['cards'][0]['vision_images'][0]['key']
        self.vision.reuse(dict(action='detach',target='storyboard',target_id=self.card['id'],target_revision=2,key=key),self.drafts,self.history)
        self.assertEqual(self.drafts.timeline()['cards'][0]['vision_images'],[])
        self.assertEqual(self.vision.load()['cards'][0]['text'],'Preserved old note')
        before=self.vision.file.read_bytes()
        with self.assertRaises(ValueError):
            self.vision.edit(dict(action='edit',id=self.source['id'],revision=1,title='T',text='Keep',caption='word '*21))
        self.assertEqual(self.vision.file.read_bytes(),before)
