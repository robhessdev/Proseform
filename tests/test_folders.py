import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from proseform_store import Drafts, DraftConflict
from proseform_history import History
from proseform_vision import VisionBoard
from proseform_backup import LibraryBackup


class FolderTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.drafts=Drafts(self.root)
        self.doc=self.drafts.create('Fictional scene')
        self.drafts.save(self.doc['id'],'Fictional scene','A paper boat waited.',0)

    def change(self,action,**values):
        return self.drafts.filing.change(dict(action=action,revision=self.drafts.filing.public()['revision'],**values))

    def create(self,name,parent=None):
        before={f['id'] for f in self.drafts.filing.public()['folders']}
        state=self.change('create',name=name,parent=parent)
        return next(f['id'] for f in state['folders'] if f['id'] not in before)

    def file(self,folder_id,local_only=False):
        doc=self.drafts.load(self.doc['id'])
        return self.drafts.file_document(dict(draft_id=doc['id'],folder_id=folder_id,location_revision=doc['location_revision'],local_only=local_only))

    def test_legacy_migration_is_repeatable_and_rename_preserves_every_document_byte(self):
        raw=json.loads(self.drafts._path(self.doc['id']).read_text());raw['folder']='Fiction/Chapter 1'
        self.drafts._path(raw['id']).write_text(json.dumps(raw))
        before=self.drafts._path(raw['id']).read_bytes()
        state=self.drafts.filing.public();self.assertEqual(state,self.drafts.filing.public())
        parent=next(f['id'] for f in state['folders'] if f['path']=='Fiction')
        self.change('rename',id=parent,name='Novel')
        self.assertEqual(self.drafts.load(raw['id'])['folder'],'Novel/Chapter 1')
        self.assertEqual(self.drafts._path(raw['id']).read_bytes(),before)
        restarted=Drafts(self.root)
        self.assertEqual(restarted.load(raw['id'])['folder'],'Novel/Chapter 1')
        self.assertEqual(restarted.load(raw['id'])['revision'],1)

    def test_empty_nested_default_move_and_restart(self):
        a=self.create('Fiction');b=self.create('Chapter',a);empty=self.create('Spare')
        self.change('default',id=b)
        new=self.drafts.create('Another fictional scene')
        self.assertEqual(new['folder'],'Fiction/Chapter')
        self.change('move',id=a,parent=empty)
        self.assertEqual(Drafts(self.root).load(new['id'])['folder'],'Spare/Fiction/Chapter')
        self.assertEqual(len(Drafts(self.root).filing.public()['folders']),3)

    def test_populated_remove_requires_confirmation_rehomes_and_is_recoverable(self):
        parent=self.create('Fiction');child=self.create('Chapter',parent);dest=self.create('Unplaced')
        self.file(child)
        before=self.drafts._path(self.doc['id']).read_bytes()
        with self.assertRaises(ValueError):self.change('remove',id=parent,destination=dest)
        result=self.change('remove',id=parent,destination=dest,confirm=True)
        self.assertEqual(self.drafts.load(self.doc['id'])['folder'],'Unplaced')
        self.assertEqual(self.drafts._path(self.doc['id']).read_bytes(),before)
        self.change('restore',token=result['operation'])
        self.assertEqual(self.drafts.load(self.doc['id'])['folder'],'Fiction/Chapter')
        self.assertEqual(self.drafts.load(self.doc['id'])['text'],'A paper boat waited.')

    def test_invalid_paths_cycles_collisions_and_stale_requests_do_not_change_tree(self):
        a=self.create('Fiction');b=self.create('Chapter',a)
        for values in [dict(action='create',name='../bad'),dict(action='create',name='FICTION'),dict(action='move',id=a,parent=b),dict(action='rename',id=a,name='..')]:
            before=self.drafts.filing.file.read_bytes()
            with self.assertRaises(ValueError):self.change(**values)
            self.assertEqual(self.drafts.filing.file.read_bytes(),before)
        with self.assertRaises(DraftConflict):self.drafts.filing.change(dict(action='create',name='Other',revision=0))
        for path in ['../outside','/absolute','a//b','a/'+('x'*121),'a\x00b']:
            with self.assertRaises(ValueError):self.drafts.move_folder(self.doc['id'],path)

    def test_root_refile_local_only_and_concurrent_destination_guard(self):
        folder=self.create('Fiction');self.file(folder,True)
        old=self.drafts.load(self.doc['id'])
        result=self.file(None,False)
        self.assertEqual(result['folder'],'');self.assertFalse(result['local_only'])
        with self.assertRaises(DraftConflict):
            self.drafts.file_document(dict(draft_id=old['id'],folder_id=folder,location_revision=old['location_revision']))
        self.assertEqual(self.drafts.load(old['id'])['revision'],1)

    def test_failure_during_publish_keeps_prior_tree_and_all_prose(self):
        a=self.create('Fiction');self.file(a)
        before=self.drafts.filing.file.read_bytes();doc_before=self.drafts._path(self.doc['id']).read_bytes()
        from proseform_folders import _write_atomic
        def fail(path,text):
            if path==self.drafts.filing.file:raise OSError('Fictional disk failure')
            return _write_atomic(path,text)
        with patch('proseform_folders._write_atomic',side_effect=fail):
            with self.assertRaises(OSError):self.change('rename',id=a,name='Changed')
        self.assertEqual(self.drafts.filing.file.read_bytes(),before)
        self.assertEqual(self.drafts._path(self.doc['id']).read_bytes(),doc_before)

    def test_backup_restore_retains_empty_folders_links_default_and_recovery(self):
        a=self.create('Fiction');self.create('Empty',a);self.file(a,True);self.change('default',id=a)
        files,_=LibraryBackup(self.drafts,History(self.root),VisionBoard(self.root),lambda:None).snapshot()
        self.assertIn('folders.json',files);self.assertTrue(any(p.startswith('folder-operations/') for p in files))
        restored=self.root/'restored'
        for name,content in files.items():
            p=restored/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content)
        clone=Drafts(restored)
        self.assertEqual(clone.filing.public(),self.drafts.filing.public())
        self.assertTrue(clone.load(self.doc['id'])['local_only'])
        self.assertEqual(clone.create('Restored fictional scene')['folder'],'Fiction')

    def test_unreadable_neighbor_stays_intact_without_blocking_good_documents(self):
        broken=self.root/'drafts'/'aaaaaaaaaaaa.json';broken.write_text('{broken')
        self.assertEqual([doc['id'] for doc in self.drafts.list()],[self.doc['id']])
        self.assertTrue(self.drafts.filing.public()['warnings'])
        self.create('Fiction')
        self.assertEqual(broken.read_text(),'{broken')
        self.assertEqual(self.drafts.load(self.doc['id'])['text'],'A paper boat waited.')
