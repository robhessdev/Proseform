"""Populate a new, explicitly fictional starter story in an unpublished store.

Eight simple geometric diagram placeholders illustrate the local demo.
Never use this as migration, repair, or automatic re-seeding of an existing book.
The caller owns staging and atomic publication; this function uses supported store
operations and never invokes the browser’s award ledger, mirror, or providers.
"""
import base64
import hashlib
import json
from pathlib import Path

from proseform_history import History
from proseform_vision import VisionBoard

DEMO_NAME = "Signals at Low Tide"

NOTES = [('hook',
  'Opening: the second bell',
  'At dead low water the buoy rings twice. A silver shape crosses beneath the pier; Hester sees a light '
  'where there should be open sea. Start with an observation, not an explanation.',
  'plain',
  False),
 ('survey',
  'The quay survey',
  'Check the new soundings against the old chart. Two figures stand beside the nets. Keep the difference '
  'between the surveyed depth and the tide table concrete.',
  'plain',
  True),
 ('witness',
  'Two incompatible witnesses',
  'Compare the Bell register with the second witness.\n'
  'Three bells are agreed.\n'
  'Shore or sea is disputed.\n'
  'Record the time and actual wording before drawing conclusions.',
  'bullets',
  False),
 ('rules',
  'Rules of the outer reef',
  'The reef is visible only at low tide; no boat can cross it at flood. The third bell is never charted. '
  'A light may be seen from land without being visible to a boat.',
  'plain',
  True),
 ('keeper',
  'Interview the retired keeper',
  'Ask what was repaired in 1912.\n'
  'Ask which bell is absent from the register.\n'
  'Ask why the survey archive is locked.',
  'numbered',
  False),
 ('chart',
  'The crossed-out channel',
  'Hester finds two pencil marks under the newer chart. The old route ends at the shoal instead of '
  'turning inland. Show the choice: trust the map or trust the water.',
  'plain',
  False),
 ('shoal',
  'Approach at low water',
  'Take the sounding cable, lamp and witness records. The tide exposes a narrow path. One of the figures '
  'on the quay follows at a distance.',
  'plain',
  True),
 ('light',
  'The false lantern',
  'A faint blue-green shape flickers under the water. It looks like a signal, but the motion does not '
  'match the surface current. Hester catches one repeating pattern.',
  'plain',
  False),
 ('turn',
  'Midpoint: a missing entry',
  'The old tide register has one page removed. Its surviving index places the missing entry in the same '
  'week as the unscheduled third bell. The clue changes where Hester must search.',
  'plain',
  True),
 ('flood',
  'The returning tide',
  'The wind changes before the tide turns. The path is disappearing. Hester has time for one choice: '
  'recover the register or follow the light.',
  'plain',
  False),
 ('resolution',
  'Resolution: a second record',
  'Return to the two witnesses. One stood on the quay, the other below the breakwater: both accounts can '
  'be true. The signal is understood, but what made it remains unresolved.',
  'plain',
  False)]

EVENTS = [('founding',
  1872,
  None,
  'Harbor signal station built',
  'A small coastal station begins logging bells, soundings and fog signals.'),
 ('works',
  1887,
  1891,
  'Breakwater extension',
  'The outer harbor is rebuilt in stages. Original builders leave a narrow channel along the reef.'),
 ('chart',
  1894,
  None,
  'First corrected chart',
  'A pencil correction moves the marked channel seaward, then disappears in a later edition.'),
 ('storm',
  1904,
  None,
  'Winter storm damages the bell',
  'The exposed bell cracks. Its replacement uses an unusual brass resonator.'),
 ('survey',
  1908,
  1910,
  'Soundings survey',
  'Surveyors measure the shoal at spring lows. Two unexplained depth differences are left unresolved.'),
 ('keeper',
  1912,
  None,
  'Keeper logs three bells',
  'The keeper records three distinct tones after midnight. Standard signals use only two.'),
 ('repair',
  1912,
  None,
  'Unscheduled repair',
  'A repair team replaces an unlisted component beneath the pier. The delivery note has no signature.'),
 ('dispute',
  1912,
  None,
  'Witness accounts diverge',
  'One hears three bells from shore; the other insists they came from sea.'),
 ('archive',
  1913,
  1916,
  'Restricted chart revisions',
  'Only a small set of charts remains available in the public harbor office; old corrections are kept '
  'separately.'),
 ('fog',
  1918,
  None,
  'Light beyond the shoal',
  'During the autumn fog a faint moving light is reported beyond the shoal.'),
 ('register',
  1918,
  None,
  'Missing register page',
  'The harbor record shows a missing page for the same week. A note in the index remains.'),
 ('second',
  1920,
  None,
  'Second witness returns',
  'A witness brings a second copy of the bell register, with the direction marked differently.'),
 ('lowwater',
  1921,
  None,
  'Hester reaches the pier',
  'Two buoy strikes, a silver fish and a distant light draw Hester to the low-water mark.'),
 ('soundings',
  1921,
  1922,
  'Hester compares the soundings',
  'Hester measures the bay through successive seasons, follows the old channel and tests the conflicting '
  'witness accounts.')]

# Fresh-profile enrichment illustrates longer writing, linked scenes, date
# spans and a multi-image reference without touching any existing story.
NOTES += [
    ("motifs", "Compare the two signal motifs",
     "Pair the silver shape beneath the pier with the distant blue-green light. Treat appearance as observation, not proof of a cause. Keep both images as inspiration for the same scene question.",
     "plain", True),
]
EVENTS += [
    ("recorder", 1898, 1899, "Harbor recorder replaced",
     "The station receives a new pressure recorder. The installation overlaps two chart editions; no old tide reference is recorded."),
    ("deposit", 1923, None, "Second record deposited at the harbor office",
     "The witnessed bell directions and revised soundings are filed together, preserving the remaining open question."),
]
LINKED_SCENES = (
    ("correction-scene", "The pencil correction", 1921),
    ("last-light-scene", "The last light", 1922),
)
MULTI_REFERENCE_TITLE = "Signal motifs — silver and blue-green"
MULTI_REFERENCE_IMAGES = ("silver", "refraction")

# Fresh fictional scene text maps to the same coherent reviewed board chronology.
# All writing below was constructed for this demonstration, not a user manuscript.
SCENES = (
    ("Chapter 01 — The harbor", "Scene 01 — The low-water mark", "The low-water mark",
     """Signals at Low Tide
Chapter One

At dead low water the buoy rang twice.

Hester stopped beneath the stairway and counted the seconds between each sound. There was no wind to move the bronze bell. Beyond the harbor wall, the uncovered stones reflected a narrow green light, each ridge showing for an instant before it returned to darkness. A thin film of water ran down the steps. From the landing she could see the entire bay, a gray reach of sea almost still enough to be mistaken for glass.

She had come to find out where the northern channel ended. On the harbor office's latest chart, it turned sharply inland before the shoal; on the chart she carried in her coat, it continued a little farther seaward. Both sheets had been printed by the same survey office. Neither gave a reason for the correction. The difference amounted to a few hundred feet of ink, but a ship that followed the wrong line at a winter low would find stone instead of water.

A fisherman had looked over the old chart the previous evening and shaken his head.

“There's no passage there.”

“Was there once?”

He had considered that. “I've never known one.”

She had learned to take such answers seriously without mistaking them for measurements. The fisherman knew the harbor better than she did. That did not mean he had been there in 1894, when someone penciled the line on her copy.

Now the bell sounded again.

Hester set her pocket watch on the landing and looked out toward the buoy. It lay close against its chain. No swell came over the breakwater, and the fishing boats above the tideline did not move. She waited for a fourth strike. Somewhere a gull turned over in the windless air. A drop fell from the lowest step into the water.

Nothing else.

She wrote down the time, then added a question mark because she had not actually seen which bell had moved.

A silver shape rolled beneath the last step. She crouched beside it, careful not to put her notebook against the wet boards. The fish, if it was a fish, did not swim away. Its fins were almost transparent and spread like leaves against the current. For one impossible moment she saw the little light shining through its ribs. Then it folded into the shadow beneath the stairway so neatly that she wondered whether she had seen a reflection in a moving piece of glass.

There was no current. Not enough, at least, to account for the motion.

Hester got to her feet when an old man carrying a box of nails came along the pier. He put the box down between them and examined the steps.

“Something dropped?”

“I thought I saw a fish.”

“Plenty of those.”

“Silver, with transparent fins.”

He looked at the water for perhaps half a minute. When he stood up he had an expression she could not place.

“The young ones come close to shore this time of year.”

She thanked him. As he carried his box away, she made another note: *no second sighting*. It seemed better than writing down his explanation, which had been offered before either of them knew what had passed under the boards.

The watchman's shed stood at the landward end of the pier. Its outer wall had been painted blue so many times that the old lettering showed through in layers. A brass handle opened a narrow room containing a stove, a stool, a box of damp matches and several shelves of registers. The glass in the window was thick. Looking through it toward the water gave every straight line a slight bend.

The current keeper had told her she could consult the public books. Most of the entries were brief: wind, visibility, soundings, bell inspection, water level. They had the kind of uniformity that made an unusual sentence obvious.

The tide register lay open to an entry dated 1912. The keeper on duty then had described a signal at twelve minutes past midnight, first in two neat lines and then in a sentence that ran past the ruled margin. The signal had sounded three times. There was also a pencil note directing the reader to the northern channel.

The following morning a repair team had arrived from another station. Its work order named the bell, but the delivery column was blank.

Hester copied both entries. On a separate sheet she made a small diagram of the harbor, marking the buoy, the shed and the two ends of the breakwater. She placed the watchman's position beside the shed. The old witness statement, which the office had sent along with the chart, placed its writer on the southern quay. The directional marks did not agree.

She drew a circle around each position. If sound could be heard from either shore, the direction might have depended on where a man was standing. That was one explanation. It would not tell her why the bell had rung an extra time.

She went through the later books looking for an entry on the same date in successive years. There were repairs to the railings, storms, fog, a new lantern and a short account of an incident in which a fishing boat had fouled its chain. In the autumn of 1918, several pages had been marked in the index. One of them was missing.

Not torn cleanly; cut. A thin ridge remained close to the binding.

The missing page was not proof of concealment. Old registers lost pages for every sort of reason. She wrote the page number anyway.

* * *

By midday the water had begun to move again. A small boat came out from behind the seawall, and the papers on Hester's table lifted in the draught when she opened the door. She spent the next hour carrying the survey line between the old marks. The northern channel was deeper than the new chart suggested at one point and shallower at another. The difference was slight, but it lay almost exactly along the line that had been crossed out.

At the last mark her assistant called a measurement back to her. She repeated it aloud and wrote it down. He looked at the chart.

“That's where the old channel used to go, then?”

“That's where the bottom drops.”

“Does it matter whether it's a channel?”

“It will if we put a boat over it.”

He nodded, unconvinced. She did not blame him. They had been paid to produce a better survey, not to pursue a thirty-year-old correction.

On the way back she asked him about the last bell.

“What last bell?”

“The extra strike this morning.”

He turned to look out to sea. From the quay the buoy was half hidden by the stonework. He had been in the storehouse at the time and told her he had heard two strikes, both close together. Nothing after that.

Hester recorded his account separately from her own. She knew how easily a witness could be led into agreeing with a detail that had not been present in his memory until it was suggested. She drew no conclusion from it except that there was now one more position to mark on the diagram.

The keeper's cottage was a small building above the road, with a dark window facing the harbor. It belonged to a man who had retired several years after the war. Perhaps he remembered the repairs.

She walked up to the garden gate and knocked. No one answered. Through the glass she could see a table and two cups, one of them turned upside down on a cloth.

The keeper had written the three strikes in the log himself.

She copied his name and decided to try again in the morning rather than call through the window.

At dusk she returned to the pier. The rising tide had buried the lowest stones. She put her notebook beside the watch and drew a line under the morning's measurements. The official chart lay on top of the older one. When she held them toward the shed's lamp she could see the crossed-out channel as a dark mark through the newer paper.

A lantern moved beyond the shoal.

For a moment she assumed it was a fishing boat. But the outline did not follow the usual curve of the channel interior to the harbor wall. The light moved seaward, paused, and for an instant lay in the same position as the crossing on the old chart. No hull showed around it.

She watched until it disappeared. Then she made a final entry under the two bell times, leaving room beneath the description for the measurement she could not make.

Tomorrow she would find the other witness. Tonight she had enough information to ask a better question."""),
    ("Chapter 01 — The harbor", "Scene 02 — Two witnesses", "The keeper's register",
     """Chapter One

The retired keeper brought out a narrow box and placed it on the table between them.

“Three bells,” he said. “That's what I wrote.”

Inside lay a paper register bound in blue cloth. The corners were soft with use, and an empty space interrupted the week of the repair.

Hester turned her notebook toward him. “This witness marked the sound as coming from the seawall.”

The keeper looked at the arrow. He turned the notebook around and tapped the opposite edge of it. From the shed, he explained, a person could hear the shore and the sea at once. At high tide the seawall acted like the mouth of a bell.

“Where's the other copy?”

He nodded toward the lighthouse. “Someone took it before the autumn fog.”

Hester copied the missing page number before she left."""),
    ("Chapter 01 — The harbor", "Scene 03 — The old chart", "The pencil correction",
     """Chapter One

The harbor office kept its oldest charts in a cedar drawer beneath the tide calendars. Hester put the 1894 sheet beside the current survey and weighted all four corners with the clerk’s brass rule.

Two marks lay over one another: a printed dot on the shoal and a pencil line pointing toward the outer wall. On the next edition, the printed dot had disappeared. On the edition after that, the channel itself had been made to turn inland.

The clerk brought over a narrow strip of survey paper with three dates written along the top. In the last column a figure had been revised from eight feet to five. The correction gave no time of tide.

“Who checked the soundings?” Hester asked.

“The keeper would have carried the second record.”

She thought about the cut page in the register.

Both documents had been changed. Neither of them, without the original observation, could tell her which depth was correct. She folded her survey line into its case and asked whether a boat could be ready at spring low.

The clerk went to fetch the harbor master. Hester opened the notebook to a clean page and drew the two possible approaches to the shoal. One took her by the newer chart; the other took her along the old line. There was enough time for only one before the tide turned."""),
    ("Chapter 02 — Beyond the reef", "Scene 01 — The shoal", "The crossed-out channel",
     """Chapter Two

The survey rope pulled across the stones as Hester walked toward the breakwater. It was shorter than the old map suggested it would be. She marked the difference in the notebook and looked back at the pier.

Someone waited beside the mooring post. The figure raised a hand and pointed toward a patch of green water. She could see neither an oar nor the hull of a boat there.

For the first time since arriving she took the older chart from its case. Below the crossed-out channel, a dot of ink marked the reef. Her pencil traced a line between that dot and the lantern keeper's shed.

The water drew back. A path of pale stone appeared beyond the harbor, turning exactly where the original channel ended.

She wrote down the time, then stepped forward."""),
    ("Chapter 02 — Beyond the reef", "Scene 02 — The turning tide", "A second record",
     """Chapter Two

Water crept between the stones. Hester stood at the mouth of the channel with the lantern in one hand and the wet register in the other.

She had been wrong about the two witnesses. Neither one needed to have crossed the harbor. One heard the bell from the quay, the other from below the breakwater; the narrow channel joined them.

The bell rang as the tide turned. Hester counted all three strikes. She sealed the second register in its case and started back.

Beyond the shoal a blue-green shape moved once under the surface. She stopped, looking at the fading light, and made no claim in her notebook about what had caused it."""),
    ("Chapter 02 — Beyond the reef", "Scene 03 — Returning shore", "The last light",
     """Chapter Two

The keeper met Hester at the top of the stairs. He carried a dry cloth, but when he saw the case in her hands he led her inside without speaking.

They opened the register on the kitchen table. In the margin by the third bell was a mark that belonged to the seaward witness. He had stood below the breakwater, closer to the old channel than anyone on the pier.

The keeper placed his own record beside it. Nothing had been removed from that entry. Its direction was simply recorded from the other side of the harbor.

Hester laid her pencil between the two books.

“So there wasn't a contradiction.”

“Not between the witnesses,” he said.

Beyond the window the seawall was dark. She asked whether he had ever seen a lantern moving beneath the surface. He turned one of the pages before answering.

“Not one I could call a lantern.”

She revised the diagram to show the two witnesses, and drew the old channel between their positions. The revised line did not explain everything. It was, for the first time, a line she could defend with observations instead of a preference.

She left the final page open. There would be another tide in the morning."""),

)

REFERENCES = (
    ("Harbor reference notes", """Fictional research note — not part of the manuscript.

Key locations: harbor signal station, old seawall, retired keeper's cottage, northern channel, shoal.
The tide exposes the pale stone path at a spring low; the path is submerged as the tide returns.
Two witness positions may explain conflicting reported sound directions.
Keep the missing 1918 register page separate from the 1912 repair entry until the middle of the story."""),
    ("Character notes — Hester", """Hester records soundings, checks charts and interviews witnesses.
Her guiding trait is patience with evidence; she makes an observation before an explanation.
The second witness's record changes her interpretation, not her curiosity about the source of the signal.

Scene question: should she recover the register or follow the light as the tide returns?"""),
)
TIDE_NOTE = ("Tide table — fictional field guide",
             "For the fictional harbor only: the reef is exposed at spring low, the channel closes as the tide returns, and the witness records disagree about the sound direction. No real tide or navigation data.")


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _identity(root_id, kind, key):
    return _digest(f"proseform-fictional-demo-v1:{root_id}:{kind}:{key}".encode())[:12]


def _checked_assets():
    """Validate neutral geometric PNG placeholders before any story writes."""
    asset_file = Path(__file__).resolve().with_name("proseform_demo_assets.json")
    manifest = json.loads(asset_file.read_text(encoding="utf-8"))
    entries = manifest["entries"]
    if manifest.get("format") != 1 or manifest.get("fictional_demo_only") is not True or len(entries) != 8:
        raise ValueError("The fictional demo asset manifest is invalid.")
    seen = set()
    content = set()
    valid_targets = {"storyboard": {n[0] for n in NOTES}, "timeline": {n[0] for n in EVENTS}}
    for entry in entries:
        if (entry["id"] in seen or entry["target_kind"] not in valid_targets
                or entry["target_key"] not in valid_targets[entry["target_kind"]]
                or (entry["storyboard_copy"] and entry["target_kind"] != "storyboard")):
            raise ValueError("The fictional reference targets are invalid or repeated.")
        VisionBoard.check_image(entry["image"])
        raw = base64.b64decode(entry["image"].split(",", 1)[1], validate=True)
        digest = _digest(raw)
        if (digest != entry["png_sha256"] or len(raw) != entry["png_bytes"]
                or digest in content):
            raise ValueError("A fictional image does not match its reviewed provenance.")
        seen.add(entry["id"])
        content.add(digest)
    return entries


def seed_demo(store):
    """Fill a newly created, still-unpublished Signals at Low Tide store.

    Returns the first manuscript draft ID. A caller must stage the complete story
    and publish it only on success. Reject repeated, partial, or non-empty books.
    """
    entries = _checked_assets()
    root_id = store.folder.name
    history = History(store.folder)
    vision = VisionBoard(store.folder)

    with store.lock:
        tree = store.filing.load()
        root = tree["nodes"].get(root_id, {})
        if (root.get("name") != DEMO_NAME or root.get("parent") is not None
                or set(tree["nodes"]) != {root_id}
                or tree["default_id"] != root_id or tree.get("revision") != 0
                or tree.get("aliases") or tree.get("legacy")
                or store._timeline()["cards"] or history.load()["events"] or vision.load()["cards"]
                or store._timeline()["revision"] != 0 or history.load()["revision"] != 0
                or vision.load()["revision"] != 0):
            raise ValueError("The demo can only initialize a fresh dedicated fictional story.")
        if any((store.folder / key).exists() for key in ("trash", "versions", "folder-operations")):
            raise ValueError("The demo must not modify story history or recovery content.")
        drafts = store.list(include_folder_trash=True)
        raw_drafts = list((store.folder / "drafts").glob("*.json"))
        if len(drafts) > 1 or len(raw_drafts) != len(drafts):
            raise ValueError("The demo story already contains documents.")
        first = store.load(drafts[0]["id"]) if drafts else None
        if first and (first["title"] != "Untitled" or first["text"] or first["revision"] != 0
                      or first["reference"] or first["location_revision"] != 0 or first["folder_id"] != root_id):
            raise ValueError("The existing draft is not an untouched starter.")

        def folder(name, parent):
            st = store.filing.public()
            result = store.filing.change({"action": "create", "revision": st["revision"],
                                          "name": name, "parent": parent})
            return next(f["id"] for f in result["folders"] if f["name"] == name and f["parent"] == parent)

        chapter_ids = {}
        scene_drafts = {}
        first_id = None
        for chapter, scene, title, body in SCENES:
            if chapter not in chapter_ids:
                chapter_ids[chapter] = folder(chapter, root_id)
            scene_id = folder(scene, chapter_ids[chapter])
            if first_id is None and first:
                item = store.file_document({"draft_id": first["id"], "location_revision": first["location_revision"],
                                            "folder_id": scene_id})
            else:
                item = store.create(title, folder_id=scene_id)
            store.save(item["id"], title, body, item["revision"])
            scene_drafts[title] = item["id"]
            if first_id is None:
                first_id = item["id"]

        reference_folder = folder("Notes and research", root_id)
        for title, body in REFERENCES:
            item = store.create(title, folder_id=reference_folder, reference=True)
            store.save(item["id"], title, body, item["revision"])

        ids = {}
        for key, title, body, style, green in NOTES:
            ident = _identity(root_id, "card", key)
            ids["storyboard", key] = ident
            store.change_timeline({"action": "create", "id": ident, "revision": store._timeline()["revision"],
                                   "title": title, "text": body, "note_format": style, "green": green})
        store.change_timeline({"action": "attach", "revision": store._timeline()["revision"], "draft_id": first_id})

        for key, year, end, title, body in EVENTS:
            ident = _identity(root_id, "event", key)
            ids["timeline", key] = ident
            history.change({"action": "create", "id": ident, "revision": history.load()["revision"],
                            "year": year, "end_year": end, "title": title, "text": body})
        for key, title, year in LINKED_SCENES:
            board = store.change_timeline({"action": "attach", "revision": store._timeline()["revision"],
                                           "draft_id": scene_drafts[title]})
            linked = next(card for card in board["cards"] if card["draft_id"] == scene_drafts[title])
            ids["storyboard", key] = linked["id"]
            history.link_card(linked, year)
            event = next(event for event in history.load()["events"] if event.get("source_card") == linked["id"])
            ids["timeline", key] = event["id"]
        history.change({"action": "range", "revision": history.load()["revision"], "start": 1870, "end": 1925})

        vision.edit({"action": "add", "revision": 0, "title": TIDE_NOTE[0], "text": TIDE_NOTE[1]})
        for entry in entries:
            kind, key = entry["target_kind"], entry["target_key"]
            target_id = ids[kind, key]
            card = vision.edit({"action": "add", "revision": vision.load()["revision"],
                                "title": entry["title"], "caption": entry["caption"],
                                "text": "Neutral geometric diagram for fictional visual organization; not a literal canonical depiction.",
                                "image": entry["image"], kind + "_id": target_id})["cards"][-1]
            if entry["storyboard_copy"]:
                copied = vision.reuse({"target": "storyboard", "target_id": target_id,
                                       "target_revision": store._timeline()["revision"],
                                       "revision": vision.load()["revision"], "source_id": card["id"],
                                       "image_index": 0}, store, history)
                if not copied.get("copied"):
                    raise ValueError("A fictional Storyboard illustration could not be attached.")

        # Deliberately group two neutral diagrams to demonstrate a
        # small gallery and both kinds of same-story planning links.
        asset_map = {entry["id"]: entry for entry in entries}
        multi = vision.edit({
            "action": "add", "revision": vision.load()["revision"],
            "title": MULTI_REFERENCE_TITLE, "caption": "Compare the silver silhouette and the underwater blue-green palette.",
            "text": "A pair of neutral geometric diagrams for the fictional example.",
            "images": [asset_map[key]["image"] for key in MULTI_REFERENCE_IMAGES],
            "storyboard_id": ids["storyboard", "motifs"],
            "timeline_id": ids["timeline", "last-light-scene"],
        })["cards"][-1]
        copied = vision.reuse({"target": "storyboard", "target_id": ids["storyboard", "motifs"],
                               "target_revision": store._timeline()["revision"], "revision": vision.load()["revision"],
                               "source_id": multi["id"], "image_index": 0}, store, history)
        if not copied.get("copied"):
            raise ValueError("The fictional comparison illustration could not be attached.")

        if (len(store.list()) != len(SCENES) + len(REFERENCES)
                or len(store._timeline()["cards"]) != len(NOTES) + 1 + len(LINKED_SCENES)
                or len(history.load()["events"]) != len(EVENTS) + len(LINKED_SCENES)
                or len(vision.load()["cards"]) != len(entries) + 2):
            raise ValueError("The fictional demo is incomplete; leave it unpublished.")
        return first_id
