import tempfile
import unittest

from proseform_store import Drafts
from proseform_history import History


class StoryboardTrashTests(unittest.TestCase):
    def test_linked_event_hides_when_note_trashed_and_returns_on_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            drafts, history = Drafts(folder), History(folder)
            board = drafts.change_timeline({'action':'create', 'title':'Fiction', 'text':'A note', 'revision':0})
            card = board['cards'][0]
            history.link_card(card, 2026)
            original = history.load()
            board = drafts.change_timeline({'action':'trash', 'id':card['id'], 'revision':board['revision']})
            self.assertEqual(history.visible(history.load(), board['cards'])['events'], [])
            self.assertEqual(history.load(), original)
            board = drafts.change_timeline({'action':'restore', 'id':card['id'], 'revision':board['revision']})
            self.assertEqual(history.visible(history.load(), board['cards'])['events'], original['events'])


    def test_archive_and_restore_card_keep_draft_and_position(self):
        with tempfile.TemporaryDirectory() as folder:
            drafts = Drafts(folder)
            draft = drafts.create("Chapter")
            board = drafts.change_timeline({"action": "attach", "draft_id": draft["id"], "revision": 0})
            card_id = board["cards"][0]["id"]
            board = drafts.change_timeline({"action": "create", "title": "Next", "text": "A note", "revision": 1})
            board = drafts.change_timeline({
                "action": "trash", "id": card_id, "revision": 2,
                "title": "Chapter", "text": "Edited before archiving", "green": True,
            })
            self.assertEqual([card["title"] for card in board["cards"]], ["Next"])
            self.assertEqual(board["trash"][0]["id"], card_id)
            self.assertEqual(drafts.load(draft["id"]), draft)

            drafts.trash(draft["id"], draft["revision"])
            self.assertTrue(drafts.timeline()["trash"][0]["draft_archived"])
            drafts.restore_trash(draft["id"])
            self.assertFalse(drafts.timeline()["trash"][0]["draft_archived"])
            board = drafts.change_timeline({"action": "restore", "id": card_id, "revision": 3})
            self.assertEqual([card["title"] for card in board["cards"]], ["Chapter", "Next"])
            self.assertEqual(board["cards"][0]["draft_id"], draft["id"])
            self.assertEqual(board["cards"][0]["text"], "Edited before archiving")
            self.assertTrue(board["cards"][0]["green"])
            self.assertEqual(board["trash"], [])

    def test_insert_keeps_sparse_and_recoverable_slots_and_payloads(self):
        from copy import deepcopy
        import json
        from pathlib import Path
        from proseform_store import DraftConflict
        with tempfile.TemporaryDirectory() as folder:
            drafts = Drafts(folder)
            board = drafts.timeline()
            for title, slot in (("A", 0), ("B", 2), ("Trash", 3), ("C", 4), ("D", 7)):
                board = drafts.change_timeline(dict(action="create", revision=board["revision"], title=title, text=f"Original {title}", slot=slot))
            card_ids = {c["title"]: c["id"] for c in board["cards"]}
            linked = drafts.create("Archived linked draft")
            board = drafts.change_timeline(dict(action="attach", revision=board["revision"], draft_id=linked["id"]))
            archived_id = board["cards"][-1]["id"]
            drafts.trash(linked["id"], linked["revision"])
            board = drafts.change_timeline(dict(action="trash", revision=board["revision"], id=card_ids["Trash"]))
            self.assertEqual(board["reserved_slots"], [3, 8])
            path = Path(folder) / "timeline.json"
            snapshot = json.loads(path.read_text())
            before = {c["id"]:deepcopy(c) for c in snapshot["cards"]}
            board = drafts.change_timeline(dict(action="insert", revision=board["revision"], id=card_ids["D"], target_id=card_ids["B"], side="before"))
            self.assertEqual([(c["title"],c["slot"]) for c in board["cards"]], [("A",0),("D",2),("B",4),("C",7)])
            after = {c["id"]:c for c in json.loads(path.read_text())["cards"]}
            for key in before:
                self.assertEqual({k:v for k,v in before[key].items() if k!='slot'}, {k:v for k,v in after[key].items() if k!='slot'})
            for key in (card_ids["Trash"], archived_id):
                self.assertEqual(after[key], before[key])
            original_bytes = path.read_bytes()
            rev = board["revision"]
            unchanged = drafts.change_timeline(dict(action="insert", revision=rev,id=card_ids["D"], target_id=card_ids["B"],side="before"))
            self.assertEqual(unchanged["revision"], rev)
            self.assertEqual(path.read_bytes(), original_bytes)
            with self.assertRaises(DraftConflict):
                drafts.change_timeline(dict(action="insert",revision=rev-1,id=card_ids["D"],target_id=card_ids["A"],side="before"))
            with self.assertRaises(ValueError):
                drafts.change_timeline(dict(action="insert",revision=rev,id=card_ids["D"],target_id=card_ids["Trash"],side="before"))
            for slot in (3, 8, 4):
                with self.assertRaises(ValueError):
                    drafts.change_timeline(dict(action="place",revision=rev,id=card_ids["D"],slot=slot))
            self.assertEqual(path.read_bytes(),original_bytes)
            board=drafts.change_timeline(dict(action="place",revision=rev,id=card_ids["D"],slot=1))
            self.assertEqual([(c["title"],c["slot"]) for c in board["cards"]],[("A",0),("D",1),("B",4),("C",7)])
            self.assertEqual(board["reserved_slots"],[3,8])

    def test_note_style_survives_older_edits_and_is_validated(self):
        with tempfile.TemporaryDirectory() as folder:
            drafts = Drafts(folder)
            board = drafts.change_timeline({
                "action": "create", "title": "Scene beats", "text": "1. Arrive\n2. Leave",
                "note_format": "numbered", "revision": 0,
            })
            card_id = board["cards"][0]["id"]
            edit = {"action": "edit", "id": card_id, "title": "Updated", "text": "1. Leave", "revision": 1}
            self.assertEqual(drafts.change_timeline(edit)["cards"][0]["note_format"], "numbered")
            with self.assertRaisesRegex(ValueError, "note style"):
                drafts.change_timeline({**edit, "revision": 2, "note_format": "unknown"})
            self.assertEqual(drafts.timeline()["revision"], 2)
            plain = drafts.change_timeline({**edit, "revision": 2, "note_format": "plain"})
            self.assertEqual(plain["cards"][0]["note_format"], "plain")
            self.assertEqual(plain["cards"][0]["text"], "1. Leave")
