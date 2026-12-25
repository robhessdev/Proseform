"""Malformed planning boards must remain byte-exact and fail closed."""
import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from proseform_store import Drafts, MAX_STORYBOARD_SLOT, planning_json
from proseform_history import History
from proseform_vision import VisionBoard


def encoded(body):
    return json.dumps(body, ensure_ascii=False).encode()


class PlanningShapeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.drafts = Drafts(self.root)
        self.history = History(self.root)
        self.vision = VisionBoard(self.root)
        self.image = 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8\xfflegacy fixture').decode()

    def assert_blocked(self, file, raw, reads, writes, label):
        file.write_bytes(raw)
        for operation in (*reads, *writes):
            with self.assertRaisesRegex(ValueError, label + ' data needs review'):
                operation()
            self.assertEqual(file.read_bytes(), raw)

    def test_history_bad_shape_and_legacy(self):
        state = {'revision': 1, 'start': -100, 'end': 100,
                 'events': [{'id': 'a'*12, 'year': -10, 'end_year': 0,
                             'title': 'Legacy event', 'text': 'Exact body'}]}
        self.history.file.write_bytes(encoded(state))
        event = self.history.load()['events'][0]
        self.assertEqual((event['year'], event['end_year'], event['trashed']), (-10, 0, False))
        self.assertEqual(self.history.file.read_bytes(), encoded(state))
        bad_states = [None, {**state,'events':{}}, {**state,'revision':False},
                      {**state,'start':100}, {**state,'end':1000000},
                      {**state,'events':[state['events'][0],state['events'][0]]}]
        for field, value in [('year','bad'), ('year',True), ('year',1000000), ('end_year',-20),
                             ('text',None), ('title',{}), ('trashed','no'), ('source_card','abc'),
                             ('vision_images',[{'key':'bad','image':'fake'}])]:
            changed=copy.deepcopy(state);changed['events'][0][field]=value;bad_states.append(changed)
        for bad in bad_states:
            with self.subTest(bad=bad):
                self.assert_blocked(self.history.file,encoded(bad),(self.history.load,self.history.storyboard_dates),
                    (lambda:self.history.change({'action':'create','revision':1,'year':0,'title':'New','text':''}),
                     lambda:self.history.link_card({'id':'b'*12,'title':'New','text':''},0)), 'Timeline')

    def test_valid_legacy_vision_without_image_list(self):
        old = {'revision': 1, 'cards':[{'id':'old','title':'Reference','text':'Keep','image':self.image}]}
        self.vision.file.write_bytes(encoded(old))
        self.assertEqual(self.vision.load(),old)
        self.assertEqual(self.vision.file.read_bytes(),encoded(old))
        saved=self.vision.edit({'action':'edit','revision':1,'id':'old','title':'Reference','text':'Keep','caption':'New caption'})
        self.assertEqual(saved['cards'][0]['image'],self.image)
        self.assertNotIn('images',saved['cards'][0])

    def test_invalid_vision_payloads_refuse_read_and_mutation(self):
        card={'id':'a'*12,'title':'Image','text':'Original','image':self.image,'images':[self.image]}
        base={'revision':1,'cards':[card]}
        states=[[], {**base,'revision':False}, {**base,'cards':{}}, {**base,'cards':[card,card]}]
        for field,value in [('image','bad'),('images',['invalid data']),('images','bad'),
                            ('images',[self.image]*21),('image',''),('caption',None),
                            ('title',[]),('text',None),('storyboard_id','wrong'),
                            ('media_url','http://example.invalid/not-opened')]:
            altered=copy.deepcopy(base);altered['cards'][0][field]=value;states.append(altered)
        for bad in states:
            with self.subTest(bad=bad):
                self.assert_blocked(self.vision.file,encoded(bad),(self.vision.load,),
                    (lambda:self.vision.edit({'action':'add','revision':1,'title':'New','text':''}),), 'Vision Board')

    def test_storyboard_legacy_slots_optional_and_recoverable_trash_overlap(self):
        first={'id':'a'*12,'title':'Old','text':'Exact'}
        second={'id':'b'*12,'title':'Trashed','text':'Keep','slot':0,'trashed':True}
        old={'revision':1,'cards':[first,second]}
        f=self.root/'timeline.json';f.write_bytes(encoded(old))
        public=self.drafts.timeline()
        self.assertEqual(public['cards'][0]['slot'],0)
        self.assertEqual(public['reserved_slots'],[0])
        self.assertEqual(public['cards'][0]['draft_id'],None)
        self.assertEqual(f.read_bytes(),encoded(old))

    def test_storyboard_slot_shape_and_bad_embedded_reference_block_mutation(self):
        card={'id':'a'*12,'title':'Old','text':'Exact','slot':0,'draft_id':None}
        base={'revision':1,'cards':[card]}
        states=[[], {**base,'revision':False}, {**base,'cards':{}}, {**base,'cards':[card,card]},
                {**base,'cards':[card,{**card,'id':'b'*12}]}]
        for field,value in [('slot',1_000_000_000),('slot',True),('slot',-1),('slot',2.5),
                            ('draft_id','foreign-invalid'),('green',1),('text',None),
                            ('note_format','bad'),('vision_images',[{'key':'bad','image':'fake'}])]:
            changed=copy.deepcopy(base);changed['cards'][0][field]=value;states.append(changed)
        for bad in states:
            with self.subTest(bad=bad):
                self.assert_blocked(self.root/'timeline.json',encoded(bad),(self.drafts.timeline,),
                     (lambda:self.drafts.change_timeline({'action':'create','revision':1,'title':'New','text':''}),),
                     'Storyboard')

    def test_duplicate_json_keys_nonfinite_and_unpaired_unicode_preserve_raw(self):
        for raw in (b'{"revision":0,"revision":1,"events":[],"start":0,"end":10}',
                    b'{"revision":0,"events":[],"start":0,"end":10,"legacy":1e999}',
                    b'{"revision":0,"events":[],"start":0,"end":10,"legacy":"\\ud800"}'):
            with self.subTest(raw=raw):
                self.assert_blocked(self.history.file,raw,(self.history.load,),
                    (lambda:self.history.change({'action':'range','revision':0,'start':0,'end':10}),),'Timeline')

    def test_slot_limit_on_new_writes_and_file_limit(self):
        path=self.root/'timeline.json'
        old={'revision':1,'cards':[{'id':'a'*12,'title':'Last','text':'Exact','slot':MAX_STORYBOARD_SLOT,'draft_id':None}]}
        path.write_bytes(encoded(old))
        with self.assertRaisesRegex(ValueError,'Storyboard data needs review'):
            self.drafts.change_timeline({'action':'create','revision':1,'title':'New','text':''})
        self.assertEqual(path.read_bytes(),encoded(old))
        with patch('proseform_store.MAX_PLANNING_BYTES', 8):
            with self.assertRaisesRegex(ValueError,'Storyboard data needs review'):
                self.drafts.timeline()
            with self.assertRaisesRegex(ValueError,'Vision Board data needs review'):
                planning_json({'cards':['long record']},'Vision Board')
        self.assertEqual(path.read_bytes(),encoded(old))


if __name__=='__main__':unittest.main()
