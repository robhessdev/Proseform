"""Local history timeline storage."""
import uuid
from pathlib import Path
from threading import Lock

from proseform_store import (DRAFT_ID, MAX_TEXT, DraftConflict, _write_atomic,
                             planning_warning, planning_revision, planning_json, read_planning_json)

MAX_HISTORY_EVENTS = 10000


class History:
    def __init__(self, folder):
        self.file = Path(folder) / "history.json"
        self.lock = Lock()

    def load(self):
        state = read_planning_json(self.file, {"revision": 0, "start": 2000, "end": 2100, "events": []}, "Timeline")
        return self.validate(state)

    @classmethod
    def validate(cls, state):
        from proseform_vision import validate_embedded_references
        try:
            if (not isinstance(state, dict) or not planning_revision(state.get("revision"))
                    or not isinstance(state.get("events"), list) or len(state["events"]) > MAX_HISTORY_EVENTS
                    or cls._year(state.get("end")) <= cls._year(state.get("start"))):
                raise ValueError()
            identities, links, images = set(), set(), set()
            for event in state["events"]:
                if not isinstance(event, dict):
                    raise ValueError()
                # A few early editions did not persist false for active events.
                event.setdefault("trashed", False)
                ident, source = event.get("id"), event.get("source_card")
                if (not isinstance(ident, str) or not DRAFT_ID.fullmatch(ident) or ident in identities
                        or not isinstance(event.get("title"), str) or not event["title"].strip() or len(event["title"]) > 200
                        or not isinstance(event.get("text"), str) or len(event["text"]) > MAX_TEXT
                        or type(event["trashed"]) is not bool):
                    raise ValueError()
                year = cls._year(event.get("year"))
                if event.get("end_year") is not None and cls._year(event["end_year"]) < year:
                    raise ValueError()
                if source is not None and source != "":
                    if not isinstance(source, str) or not DRAFT_ID.fullmatch(source) or source in links:
                        raise ValueError()
                    links.add(source)
                identities.add(ident)
                if "vision_images" in event:
                    validate_embedded_references(event["vision_images"], images)
        except (ValueError, TypeError, KeyError):
            raise ValueError(planning_warning("Timeline")) from None
        return state

    @staticmethod
    def visible(state, active_cards):
        active = {card['id'] for card in active_cards}
        return {**state, 'events': [event for event in state['events']
                if not event.get('source_card') or event['source_card'] in active]}

    def storyboard_dates(self):
        state = self.load()
        return {
            "history_start": state["start"],
            "history_years": {
                event["source_card"]: event["year"]
                for event in state["events"]
                if event.get("source_card") and not event["trashed"]
            },
        }

    def link_card(self, card, year):
        if year is not None and type(year) is not int:
            raise ValueError("Enter a whole year for the Timeline.")
        with self.lock:
            state = self.load()
            event = next((item for item in state["events"] if item.get("source_card") == card["id"]), None)
            if year is None:
                if event and not event["trashed"]:
                    event["trashed"] = True
                    self._save(state)
                return {"year": None}
            year = self._year(year)
            if event is None:
                event = {"id": uuid.uuid4().hex[:12], "source_card": card["id"],
                         "title": card["title"], "text": card["text"]}
                state["events"].append(event)
            if event.get("end_year") is not None:
                event["end_year"] = self._year(year + event["end_year"] - event["year"])
            # After linking, Timeline owns its description; card autosave must not erase it.
            event.update(year=year, trashed=False)
            self._save(state)
            return {"year": year}

    def _save(self, state):
        state["revision"] += 1
        self.validate(state)
        _write_atomic(self.file, planning_json(state, "Timeline"))

    @staticmethod
    def _year(value):
        if type(value) is not int or not -999999 <= value <= 999999:
            raise ValueError("Enter a whole year between −999999 and 999999.")
        return value

    def change(self, data):
        with self.lock:
            state = self.load()
            if type(data.get("revision")) is not int or data["revision"] != state["revision"]:
                raise DraftConflict("The history timeline changed in another window. Try again.")
            action = data.get("action")
            if action == "range":
                start, end = self._year(data.get("start")), self._year(data.get("end"))
                if end <= start:
                    raise ValueError("The last year must come after the first.")
                state.update(start=start, end=end)
            else:
                self._change_event(state["events"], action, data)
            self._save(state)
            return state

    def _change_event(self, events, action, data):
        if action == "create":
            event_id = data.get("id") or uuid.uuid4().hex[:12]
            if not isinstance(event_id, str) or not DRAFT_ID.fullmatch(event_id) or any(item["id"] == event_id for item in events):
                raise ValueError("This History Timeline event already exists or its ID is invalid.")
            event = {"id": event_id, "trashed": False}
            events.append(event)
        else:
            event = next((event for event in events if event["id"] == data.get("id")), None)
            if event is None:
                raise ValueError("That history event was not found.")
        if action in {"trash", "restore"}:
            event["trashed"] = action == "trash"
            return
        if action not in {"create", "edit", "move"} or event["trashed"]:
            raise ValueError("Choose an active event to edit.")
        year = self._year(data.get("year"))
        end_year = event.get("end_year")
        if action == "move" and end_year is not None:
            end_year = self._year(year + end_year - event["year"])
        elif action in {"create", "edit"}:
            end_year = data.get("end_year", end_year)
            if end_year is not None:
                end_year = self._year(end_year)
                if end_year < year:
                    raise ValueError("The end year cannot come before the start year.")
        event["year"] = year
        if end_year is None or end_year == year:
            event.pop("end_year", None)
        else:
            event["end_year"] = end_year
        if action in {"create", "edit"}:
            title, text = data.get("title"), data.get("text")
            if not isinstance(title, str) or not title.strip() or len(title) > 200:
                raise ValueError("Enter an event title up to 200 characters.")
            if not isinstance(text, str) or len(text) > MAX_TEXT:
                raise ValueError("Keep the event description under 2,000,000 characters.")
            event.update(title=title.strip(), text=text)
