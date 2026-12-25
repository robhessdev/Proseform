import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from proseform_tools import CustomTools

class CustomToolTests(unittest.TestCase):
    def test_tool_persists_and_uses_selected_model(self):
        with tempfile.TemporaryDirectory() as folder:
            tools=CustomTools(Path(folder));tool=tools.save({'title':'Pronouns','instructions':'Point out unclear pronouns without rewriting.'})
            self.assertEqual(CustomTools(Path(folder)).list(),[tool])
            model=Mock();model.complete.return_value=({'choices':[{'message':{'content':json.dumps({'options':[{'text':'The pronoun is clear.'}]})}}]},'fiction')
            response=tools.run(model,{'kind':tool['id'],'selected':'She waited.'})
            self.assertEqual(response['items'],[{'text':'The pronoun is clear.'}])
            request=model.complete.call_args.args[0]
            self.assertIn(tool['instructions'],request['messages'][0]['content'])
            self.assertEqual(json.loads(request['messages'][1]['content'])['passage'],'She waited.')

    def test_long_passage_gets_one_answer_and_more_output_room(self):
        with tempfile.TemporaryDirectory() as folder:
            tools=CustomTools(Path(folder));tool=tools.save({'title':'Review','instructions':'Identify unclear references.'})
            model=Mock();model.complete.return_value=({'choices':[{'message':{'content':json.dumps({'options':[{'text':'First answer.'},{'text':'Second answer.'}]})}}]},'fiction')
            response=tools.run(model,{'kind':tool['id'],'selected':'Fictional text '*350})
            self.assertEqual(len(response['items']),1)
            self.assertGreater(model.complete.call_args.args[0]['max_tokens'],1000)

    def test_invalid_definition_or_selection_never_calls_model(self):
        with tempfile.TemporaryDirectory() as folder:
            tools=CustomTools(Path(folder))
            for data in ({'title':'','instructions':'x'},{'title':'Title','instructions':''}):
                with self.assertRaises(ValueError):tools.save(data)
            model=Mock()
            with self.assertRaises(ValueError):tools.run(model,{'kind':'missing','selected':'Fiction'})
            model.complete.assert_not_called()

    def test_library_backup_includes_tool_definitions(self):
        from proseform_backup import LibraryBackup
        from proseform_store import Drafts
        from proseform_history import History
        from proseform_vision import VisionBoard
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);tool=CustomTools(root).save({'title':'Fiction check','instructions':'Identify unclear words.'})
            backup=LibraryBackup(Drafts(root),History(root),VisionBoard(root),lambda:None)
            files,_=backup.snapshot()
            self.assertEqual(json.loads(files['custom-tools.json']),[tool])
