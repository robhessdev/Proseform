import base64
import json
import tempfile
import unittest
from pathlib import Path
from proseform_vision import VisionBoard
from proseform_store import DraftConflict

class GalleryTests(unittest.TestCase):
    def test_legacy_main_limits_validation_and_persistence(self):
        first = 'data:image/jpeg;base64,' + base64.b64encode(bytes([255,216,255])+b'first').decode()
        second = 'data:image/jpeg;base64,' + base64.b64encode(bytes([255,216,255])+b'second').decode()
        with tempfile.TemporaryDirectory() as folder:
            board = VisionBoard(Path(folder))
            legacy = {'revision':1,'cards':[{'id':'old','title':'Old','text':'Keep','image':first}]}
            board.file.write_text(json.dumps(legacy))
            def edit(revision, **extra):
                return board.edit(dict(action='edit',revision=revision,id='old',title='Old',text='Keep',**extra))
            self.assertEqual(edit(1)['cards'],legacy['cards'])
            state=edit(2,images=[first]+[second]*19)
            self.assertEqual(board.load(),state)
            self.assertEqual(state['cards'][0]['image'],first)
            self.assertEqual(len(state['cards'][0]['images']),20)
            for invalid in [[first]*21,['data:image/svg+xml;base64,PHN2Zz4='],None,'bad']:
                with self.assertRaises(ValueError):edit(3,images=invalid)
                self.assertEqual(board.load(),state)
            with self.assertRaises(DraftConflict):edit(2,images=[])
            state=edit(3,images=[second,first])
            self.assertEqual(state['cards'][0]['image'],second)
            state=edit(4,images=[])
            self.assertEqual(state['cards'][0]['image'],'')
            self.assertEqual(state['cards'][0]['images'],[])

    def test_new_gallery_limit_and_legacy_add(self):
        image='data:image/jpeg;base64,'+base64.b64encode(bytes([255,216,255])+b'image').decode()
        with tempfile.TemporaryDirectory() as folder:
            board=VisionBoard(Path(folder))
            with self.assertRaises(ValueError):board.edit(dict(action='add',revision=0,images=[image]*21))
            self.assertFalse(board.file.exists())
            state=board.edit(dict(action='add',revision=0,images=[image]*20))
            self.assertEqual(len(state['cards'][0]['images']),20)
            state=board.edit(dict(action='add',revision=1,image=image))
            self.assertEqual(state['cards'][1]['images'],[image])
