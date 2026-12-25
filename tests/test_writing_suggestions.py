import json
import unittest
from unittest.mock import Mock, patch

import proseform_model
from proseform_model import LocalModel, LocalModelError
from writing_suggestions import suggest, writing_tool


class WritingSuggestionsTests(unittest.TestCase):
    def test_single_word_retries_empty_answer(self):
        model = self.answer(dict(words=[], similar=[], alternatives=[], directions=[]))
        retry = self.answer(dict(words=['writing board', 'pad'], similar=[], alternatives=[], directions=[]))
        model.complete.side_effect = [model.complete.return_value, retry.complete.return_value]
        result = suggest(model, {'selected':'clipboard', 'before':'She held a ', 'after':'.'})
        self.assertEqual(result['words'], ['writing board', 'pad'])
        self.assertEqual(model.complete.call_count, 2)


    def test_shortening_without_a_shorter_answer_is_not_a_model_failure(self):
        for kind in ("summary", "shorten"):
            with self.subTest(kind=kind):
                model = self.answer({"options": [{"text": "What time is it?"}]})
                result = writing_tool(model, kind, {"selected": "What time is it?"})
                self.assertEqual(result["items"], [])
                self.assertIn("No shorter version", result["message"])
                self.assertEqual(model.complete.call_count, 2)

    def test_malformed_shortening_still_reports_a_model_failure(self):
        model = self.answer({"unexpected": "not a rewrite"})
        with self.assertRaisesRegex(LocalModelError, "unusable twice"):
            writing_tool(model, "summary", {"selected": "What time is it?"})

    def test_dialogue_preserves_line_order_and_rejects_unmapped_output(self):
        lines = ["I am not free today.", "Will tomorrow work?"]
        model = self.answer({"variants": [{"line_1": "A mismatched answer."}]})
        retry = self.answer({"variants": [{"line_2": "How about tomorrow?", "line_1": "I can’t today."}]})
        model.complete.side_effect = [model.complete.return_value, retry.complete.return_value]
        passage = f'She said, "{lines[0]}" He checked his watch. "{lines[1]}"'
        result = writing_tool(model, "dialogue", {"selected": passage, "lines": lines})
        self.assertEqual(result["items"], [{"lines": ["I can’t today.", "How about tomorrow?"]}])
        self.assertEqual(model.complete.call_count, 2)
        request = model.complete.call_args.args[0]
        self.assertEqual(request["reasoning_effort"], "none")
        self.assertEqual(json.loads(request["messages"][1]["content"])["spoken_lines"],
                         {"line_1": lines[0], "line_2": lines[1]})
        with self.assertRaisesRegex(ValueError, "does not match"):
            writing_tool(model, "dialogue", {"selected": passage, "lines": lines[::-1]})
        self.assertEqual(model.complete.call_count, 2)

    def test_complete_sentence_rewrites_reject_fragments(self):
        model=self.answer({"options":[{"text":"dimmed and steadied"},{"text":"Mira watched the corridor lights flicker twice."}]})
        # Unchanged full sentences and replacement fragments are both unusable.
        with self.assertRaises(LocalModelError):
            writing_tool(model,"descriptive",{"selected":"Mira watched the corridor lights flicker twice."})

    def test_detail_rejects_broken_noun_phrases_and_bare_adjectives(self):
        model=self.answer({"options":[{"anchor":"beside","insert":" humming"},
            {"anchor":"the sealed hatch","insert":" cold"},
            {"anchor":"Mira waited","insert":", her hands cold,"}]})
        result=writing_tool(model,"detail",{"selected":"Mira waited beside the sealed hatch."})
        self.assertEqual(result['items'],[{"passage":"Mira waited, her hands cold, beside the sealed hatch.","added":"her hands cold"}])

    def test_descriptive_uses_selected_words_and_surrounding_context(self):
        model = self.answer({"options": [{"text": "saw a tree"}, {"text": "spotted a pine beyond the rain-streaked glass"}]})
        result = writing_tool(model, "descriptive", {"selected": "saw a tree",
                                                      "before": "He looked out the window and ", "after": "."})
        self.assertEqual(result["items"], [{"text": "spotted a pine beyond the rain-streaked glass"}])
        request = model.complete.call_args.args[0]
        self.assertEqual(request["reasoning_effort"], "none")
        self.assertEqual(json.loads(request["messages"][1]["content"])["passage"], "saw a tree")

    def test_action_removes_unchanged_selection(self):
        model = self.answer({"options": [{"text": "walked to the gate"}, {"text": "strode to the gate"}]})
        result = writing_tool(model, "action", {"selected": "walked to the gate",
                                                 "before": "He ", "after": "."})
        self.assertEqual(result["items"], [{"text": "strode to the gate"}])

    def test_replacements_keep_model_order_and_skip_unusable_choices(self):
        model = Mock()
        model.complete.return_value = {"choices": [{"message": {"content": json.dumps({
            "words": ["Quiet", "Still", "low-key", "still", "this replacement is too long", "hushed", "dim", "muted", "soundless"],
            "similar": ["very still", "just", "very still", "soft and still"],
            "alternatives": ["barely a sound", "soft and still", "heavy with silence"],
            "directions": ["walked out slowly"],
        })}}]}, "Local fixture"
        result = suggest(model, {"before": "The hall was ", "selected": "quiet", "after": " after the storm."})
        self.assertEqual(result, {
            "words": ["Still", "low-key", "hushed", "dim", "muted"],
            "similar": [],
            "alternatives": [],
            "directions": [],
        })
        supplied = json.loads(model.complete.call_args.args[0]["messages"][1]["content"])
        self.assertEqual(supplied, {
            "mode": "replace", "before": "The hall was ", "selected": "quiet", "after": " after the storm.",
        })

    def test_highlighted_space_preserves_both_sides_and_uses_insertion(self):
        model = Mock()
        model.complete.return_value = {"choices": [{"message": {"content": json.dumps({
            "words": ["eerily"], "similar": ["very much"], "alternatives": ["in near silence"],
            "directions": ["cut the lights"],
        })}}]}, "Local fixture"
        self.assertEqual(suggest(model, {"before": "It was", "selected": " ", "after": "quiet."}),
                         {"words": ["eerily"], "similar": [], "alternatives": [], "directions": []})
        schema = model.complete.call_args.args[0]["response_format"]["json_schema"]["schema"]
        self.assertEqual(schema["properties"]["similar"]["maxItems"], 0)
        supplied = json.loads(model.complete.call_args.args[0]["messages"][1]["content"])
        self.assertEqual(supplied, {
            "mode": "insert",
            "marked_sentence": "It was <gap> quiet.",
        })
        with self.assertRaises(ValueError):
            suggest(model, {"selected": " "})
        model.complete.assert_called_once()

    def test_model_availability_error_passes_through(self):
        model = Mock()
        model.complete.side_effect = LocalModelError("Load Gemma first.")
        with self.assertRaisesRegex(LocalModelError, "Load Gemma first"):
            suggest(model, {"selected": "quiet"})

    def test_malformed_answer_is_retried_once(self):
        model = Mock()
        good = {"choices": [{"message": {"content": json.dumps({
            "words": ["hushed"], "similar": ["very still"], "alternatives": ["barely a sound"], "directions": [],
        })}}]}, "Local fixture"
        model.complete.side_effect = [({"choices": [{"message": {"content": "{\"words\": [\"hushed\""}}]}, "Local fixture"), good]
        result = suggest(model, {"before": "The hall was ", "selected": "quiet", "after": "."})
        self.assertEqual(result["words"], ["hushed"])
        self.assertEqual(model.complete.call_count, 2)

    def test_empty_phrase_lists_are_retried_without_replacing_good_choices(self):
        first = self.answer({"words": [], "similar": ["strolled down the lane"],
                             "alternatives": [], "directions": ["turned back"]})
        retry = self.answer({"words": [], "similar": ["walked along the track"],
                             "alternatives": ["strolled down the lane", "trudged along the verge"],
                             "directions": ["climbed the fence"]})
        first.complete.side_effect = [first.complete.return_value, retry.complete.return_value]
        result = suggest(first, {"before": "She ", "selected": "walked down the road", "after": "."})
        self.assertEqual(result, {"words": [], "similar": ["strolled down the lane"],
                                  "alternatives": ["trudged along the verge"], "directions": ["turned back"]})
        self.assertEqual(first.complete.call_count, 2)

    def test_two_malformed_answers_give_a_clear_error(self):
        model = Mock()
        model.complete.return_value = ({"choices": [{"message": {"content": "not json"}}]}, "Local fixture")
        with self.assertRaisesRegex(LocalModelError, "unusable suggestion list"):
            suggest(model, {"selected": "quiet"})
        self.assertEqual(model.complete.call_count, 2)

    def test_phrases_that_repeat_the_neighbouring_words_are_dropped(self):
        model = Mock()
        model.complete.return_value = {"choices": [{"message": {"content": json.dumps({
            "words": ["streaked"],
            "similar": ["spread across", "ran down the pane"],
            "alternatives": ["lights glowed softly", "bled in long lines"],
            "directions": [],
        })}}]}, "Local fixture"
        result = suggest(model, {"before": "their red lights ", "selected": "smeared in streaks",
                                 "after": " across the wet glass."})
        self.assertEqual(result["similar"], ["ran down the pane"])
        self.assertEqual(result["alternatives"], ["bled in long lines"])

    def test_phrases_that_copy_a_run_of_nearby_words_are_dropped(self):
        model = Mock()
        model.complete.return_value = {"choices": [{"message": {"content": json.dumps({
            "words": ["lingered"],
            "similar": ["stood under the awning", "kept to the doorway"],
            "alternatives": ["watched the empty street", "huddled out of the wet"],
            "directions": ["ducked into the cafe", "waited for the downpour to stop"],
        })}}]}, "Local fixture"
        result = suggest(model, {"before": "Cass waited under the awning while ",
                                 "selected": "the rain kept falling",
                                 "after": " on the empty street until the downpour stopped."})
        self.assertEqual(result["similar"], ["kept to the doorway"])
        self.assertEqual(result["alternatives"], ["huddled out of the wet"])
        self.assertEqual(result["directions"], ["ducked into the cafe", "waited for the downpour to stop"])

    def test_story_directions_have_their_own_list_with_a_limit(self):
        model = Mock()
        model.complete.return_value = {"choices": [{"message": {"content": json.dumps({
            "words": ["strolled"], "similar": ["headed down the road"],
            "alternatives": ["trudged down the road", "She looked at the car. She went home."],
            "directions": ["headed down the road", "turned back", "stepped into the ditch",
                           "ran for shelter", "flagged down a car"],
        })}}]}, "Local fixture"
        result = suggest(model, {"before": "She ", "selected": "walked down the road", "after": "."})
        self.assertEqual(result["alternatives"], ["trudged down the road"])
        self.assertEqual(result["directions"], ["turned back", "stepped into the ditch", "ran for shelter"])
        supplied = json.loads(model.complete.call_args.args[0]["messages"][1]["content"])
        self.assertEqual(supplied["draft"], "She <edit>walked down the road</edit>.")

    @staticmethod
    def answer(payload):
        model = Mock()
        model.complete.return_value = {"choices": [{"message": {"content": json.dumps(payload)}}]}, "Local fixture"
        return model

    def test_greentext_lines_are_cleaned_and_given_the_marker(self):
        model = self.answer({"lines": [">be Cass", "standing under   awning,", "", ">", 7,
                                       ">" + "x" * 130, ">mfw nobody is coming"]})
        result = writing_tool(model, "greentext", {
            "before": "", "selected": "Cass waited under the awning while the rain kept falling.", "after": ""})
        self.assertEqual(result["items"], [">be Cass", ">standing under awning", ">mfw nobody is coming"])
        sent = json.loads(model.complete.call_args.args[0]["messages"][1]["content"])
        self.assertEqual(sent["passage"], "Cass waited under the awning while the rain kept falling.")

    def test_tools_need_a_highlight_within_their_length(self):
        model = self.answer({"lines": [">be Cass", ">rain"]})
        self.assertEqual(writing_tool(model, "greentext", {"selected": "word " * 200})["items"], [">be Cass", ">rain"])
        for kind, data in [("greentext", {"selected": " ", "before": "a", "after": "b"}),
                           ("greentext", {"selected": "x" * 1201}),
                           ("detail", {"selected": "x" * 601}),
                           ("unknown", {"selected": "Cass waited."})]:
            with self.assertRaises(ValueError):
                writing_tool(model, kind, data)

    def test_unusable_answers_are_retried_then_reported(self):
        model = self.answer({"lines": [">one"]})
        with self.assertRaises(LocalModelError):
            writing_tool(model, "greentext", {"selected": "Cass waited."})
        self.assertEqual(model.complete.call_count, 2)

    def test_details_must_keep_the_passage_and_name_the_added_words(self):
        selected = "Cass waited under the awning."
        model = self.answer({"options": [
            {"anchor": "the awning", "insert": ", smelling wet asphalt"},
            {"anchor": "stood there", "insert": ", cold"},
            {"anchor": "waited under", "insert": "cold"},
            {"anchor": "the awning", "insert": ", cold,"},
            {"anchor": "waited", "insert": ", cold,"},
        ]})
        self.assertEqual(writing_tool(model, "detail", {"selected": selected})["items"], [
            {"passage": "Cass waited under the awning, smelling wet asphalt.", "added": "smelling wet asphalt"},
            {"passage": "Cass waited, cold, under the awning.", "added": "cold"},
        ])

    def test_invented_names_skip_words_already_in_the_scene(self):
        model = self.answer({"names": [
            {"kind": "place", "term": "glint", "meaning": "a dim crowded bar"},
            {"kind": "object", "term": "credits", "meaning": "money"},
            {"kind": "group", "term": "Glint", "meaning": "duplicate"},
            {"kind": "group", "term": "glare crew", "meaning": "rich passengers"},
        ]})
        result = writing_tool(model, "names", {"selected": "Lyoto counted the credits twice."})
        self.assertEqual([item["term"] for item in result["items"]], ["glint"])
        self.assertEqual(json.loads(model.complete.call_args.args[0]["messages"][1]["content"]),
                         {"before": "", "passage": "Lyoto counted the credits twice.", "after": ""})

    def test_the_word_reached_for_shows_the_phrase_it_replaces(self):
        selected = "The bar had that feeling where everybody knows something bad is coming."
        model = self.answer({"words": [
            {"vague": "that feeling where everybody knows something bad is coming", "word": "foreboding"},
            {"vague": "a phrase that is not there", "word": "dread"},
            {"vague": "", "word": "bar"},
        ]})
        self.assertEqual(writing_tool(model, "word", {"selected": selected})["items"], [
            {"word": "foreboding", "vague": "that feeling where everybody knows something bad is coming"},
            {"word": "dread", "vague": ""}])


class NativeChatTests(unittest.TestCase):
    def test_real_models_use_lm_studios_chat_api_with_thinking_off(self):
        class FakeStudio(LocalModel):
            def status(self):
                return {"ready": True, "model": "Gemma 4 E4B", "instance_id": "gemma4-e4b"}

            def _request(self, path, payload=None, timeout=3):
                self.sent = (path, payload)
                return {"output": [{"type": "message", "content": '```json\n{"lines": [">be Cass", ">rain"]}\n```'}]}

        model = FakeStudio("e4b")
        with patch.object(proseform_model, "mac_memory_ok", return_value=True), \
                patch.object(proseform_model, "ollama_model_loaded", return_value=False):
            result = writing_tool(model, "greentext", {"selected": "Cass waited in the rain."})
        self.assertEqual(result["items"], [">be Cass", ">rain"])
        path, payload = model.sent
        self.assertEqual((path, payload["reasoning"], payload["model"]), ("/api/v1/chat", "off", "gemma4-e4b"))
        self.assertIs(payload["store"], False)
        self.assertIn('"lines": [up to 12 strings]', payload["system_prompt"])
        self.assertFalse(model.inference.locked())
