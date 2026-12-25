"""Local reference board. Drafts and worldbuilding files are independent."""

import base64
import binascii
import hashlib
import re
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4

from proseform_store import (DRAFT_ID, DraftConflict, _write_atomic, planning_warning,
                             planning_revision, planning_id, planning_json, read_planning_json)

IMAGE = re.compile(r"data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]+=*)")
MAX_IMAGE = 2_000_000
MAX_IMAGES = 20


def validate_embedded_references(refs, validated=None):
    """Validate copied references without dereferencing any external media."""
    if not isinstance(refs, list) or len(refs) > MAX_IMAGES:
        raise ValueError("Invalid embedded reference list.")
    validated = set() if validated is None else validated
    keys = set()
    for ref in refs:
        if not isinstance(ref, dict):
            raise ValueError("Invalid embedded reference.")
        key, image = ref.get("key"), ref.get("image")
        if (not isinstance(key, str) or not key.strip() or len(key) > 512 or key in keys
                or not isinstance(image, str) or not image
                or "source_id" in ref and not planning_id(ref["source_id"])):
            raise ValueError("Invalid embedded reference.")
        for name, limit in (("title", 160), ("caption", 600), ("provenance", 160)):
            if name in ref and (not isinstance(ref[name], str) or len(ref[name]) > limit):
                raise ValueError("Invalid embedded reference metadata.")
        keys.add(key)
        if image not in validated:
            VisionBoard.check_image(image)
            validated.add(image)


class VisionBoard:
    def __init__(self, folder):
        self.file = folder / "vision-board.json"
        self.lock = Lock()

    def load(self):
        board = read_planning_json(self.file, {"revision": 0, "cards": []}, "Vision Board")
        return self.validate(board)

    @classmethod
    def validate(cls, board):
        try:
            if (not isinstance(board, dict) or not planning_revision(board.get("revision"))
                    or not isinstance(board.get("cards"), list) or len(board["cards"]) > 36):
                raise ValueError()
            identities, validated = set(), set()
            for card in board["cards"]:
                if not isinstance(card, dict):
                    raise ValueError()
                ident = card.get("id")
                # Older saved references used a single image field and can have
                # shorter non-UUID IDs. Preserve those exact identifiers.
                if not planning_id(ident) or ident in identities or "title" not in card or "text" not in card:
                    raise ValueError()
                identities.add(ident)
                cls.fields(card)
                cls.caption(card)
                cls.reference_fields(card)  # validate, never fetch or change the link.
                images = card.get("images", [])
                primary = card.get("image", "")
                if (not isinstance(images, list) or len(images) > MAX_IMAGES or not isinstance(primary, str)
                        or "images" in card and "image" in card and primary != (images[0] if images else "")):
                    raise ValueError()
                for image in ([primary] if primary else []) + images:
                    if not isinstance(image, str):
                        raise ValueError()
                    if image not in validated:
                        cls.check_image(image)
                        validated.add(image)
        except (ValueError, TypeError, KeyError):
            raise ValueError(planning_warning("Vision Board")) from None
        return board

    def edit(self, data):
        with self.lock:
            board = self.load()
            if type(data.get("revision")) is not int or data["revision"] != board["revision"]:
                raise DraftConflict("The Vision Board changed in another window. Review it before saving.")
            cards = board["cards"]
            action = data.get("action")
            if action == "add":
                if len(cards) >= 36:
                    raise ValueError("The board holds up to 36 references.")
                images = self.images(data)
                title, text = self.fields(data)
                references = self.reference_fields(data)
                if not (title or text or images or any(references.values())):
                    raise ValueError("Add an image, a note, or a reference link first.")
                cards.append({"id": uuid4().hex[:12], "title": title, "text": text,
                              "image": images[0] if images else "", "images": images,
                              "caption": self.caption(data), **references})
            else:
                card = next((card for card in cards if card["id"] == data.get("id")), None)
                if card is None:
                    raise ValueError("That reference is unavailable.")
                if action == "edit":
                    title, text = self.fields(data)
                    images = self.images(data) if "images" in data else None
                    card.update(self.reference_fields(data))
                    card["title"], card["text"] = title, text
                    if "caption" in data:
                        card["caption"] = self.caption(data)
                    if images is not None:
                        card["images"] = images
                        card["image"] = images[0] if images else ""
                elif action == "remove":
                    cards.remove(card)
                else:
                    raise ValueError("Choose a Vision Board action.")
            board["revision"] += 1
            self.validate(board)
            _write_atomic(self.file, planning_json(board, "Vision Board", compact=True))
            return board

    @staticmethod
    def caption(data):
        value = data.get("caption", "")
        if not isinstance(value, str) or len(value) > 600 or len(value.split()) > 20:
            raise ValueError("Keep the image caption to 20 words and 600 characters.")
        return " ".join(value.split())

    def reuse(self, data, drafts, history):
        """Copy a local image, preserving both sources and destination text.

        Embedded copies survive deletion of their original reference. Only the
        destination file changes, atomically; the source is never rewritten.
        Lock order agrees with full-library snapshots.
        """
        with drafts.lock, history.lock, self.lock:
            if data.get('action','copy') not in {'copy','detach'}:
                raise ValueError('Choose copy or detach for a reference image.')
            target = data.get("target")
            if target not in {"storyboard", "timeline"}:
                raise ValueError("Choose a Storyboard card or Timeline event.")
            state = drafts._timeline() if target == "storyboard" else history.load()
            if type(data.get("target_revision")) is not int or data["target_revision"] != state["revision"]:
                raise DraftConflict("The destination changed. Review it before copying an image.")
            items = state["cards"] if target == "storyboard" else state["events"]
            item = next((item for item in items if item["id"] == data.get("target_id")), None)
            if (not item or item.get("trashed") or
                    (target == "storyboard" and drafts._archived_card(item))):
                raise ValueError("Choose an active destination.")
            references = list(item.get("vision_images", []))
            if data.get("action") == "detach":
                if not any(ref['key']==data.get('key') for ref in references):
                    raise ValueError('That image reference is no longer attached.')
                references = [ref for ref in references if ref["key"] != data.get("key")]
            else:
                board = self.load()
                if type(data.get("revision")) is not int or data["revision"] != board["revision"]:
                    raise DraftConflict("The Vision Board changed. Review the image before copying it.")
                source = next((card for card in board["cards"] if card["id"] == data.get("source_id")), None)
                images = self.images(source) if source else []
                index = data.get("image_index")
                if type(index) is not int or not 0 <= index < len(images):
                    raise ValueError("Choose a saved image first.")
                image = images[index]
                key = source["id"] + ":" + hashlib.sha256(image.encode()).hexdigest()
                if any(ref["key"] == key for ref in references):
                    return {"copied": False, "revision": state["revision"]}
                if len(references) >= MAX_IMAGES:
                    raise ValueError("Each destination holds up to 20 reference images.")
                references.append({"key": key, "source_id": source["id"], "image": image,
                                   "title": source["title"], "caption": source.get("caption", ""),
                                   "provenance": "Vision Board"})
            item["vision_images"] = references
            state["revision"] += 1
            path = drafts.folder / "timeline.json" if target == "storyboard" else history.file
            if target == "storyboard":
                drafts._validate_timeline(state)
            else:
                history.validate(state)
            _write_atomic(path, planning_json(state, "Storyboard" if target == "storyboard" else "Timeline"))
            return {"copied": True, "revision": state["revision"]}

    @classmethod
    def images(cls, data):
        images = data.get("images")
        if "images" not in data:
            image = data.get("image", "")
            images = [image] if image else []
        if not isinstance(images, list) or len(images) > MAX_IMAGES:
            raise ValueError("Each card holds up to 20 images.")
        for image in images:
            cls.check_image(image)
        return list(images)

    @staticmethod
    def reference_fields(data):
        result = {}
        for key in ("storyboard_id", "timeline_id"):
            if key not in data:
                continue
            target = data[key]
            if not isinstance(target, str) or (target and not DRAFT_ID.fullmatch(target)):
                raise ValueError("Choose a valid Storyboard card or Timeline event.")
            result[key] = target
        if "media_url" in data:
            value = data["media_url"]
            if not isinstance(value, str) or len(value) > 2048:
                raise ValueError("Enter an HTTPS media link.")
            url = value.strip()
            if url:
                parsed = urlsplit(url)
                if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                        or parsed.password is not None or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url)):
                    raise ValueError("Enter an HTTPS media link without a username or password.")
            result["media_url"] = url
        return result

    @staticmethod
    def fields(data):
        title, text = data.get("title", ""), data.get("text", "")
        if not isinstance(title, str) or not isinstance(text, str) or len(title) > 160 or len(text) > 6000:
            raise ValueError("Keep the title under 160 characters and the note under 6,000.")
        return title.strip(), text.strip()

    @staticmethod
    def check_image(image):
        match = IMAGE.fullmatch(image) if isinstance(image, str) else None
        if not match or len(match[2]) > (MAX_IMAGE * 4 // 3 + 4):
            raise ValueError("Choose a JPEG, PNG, or WebP image under 2 MB.")
        try:
            content = base64.b64decode(match[2], validate=True)
        except binascii.Error:
            raise ValueError("The image could not be read.") from None
        signatures = {
            "image/jpeg": content.startswith(b"\xff\xd8\xff"),
            "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/webp": content.startswith(b"RIFF") and content[8:12] == b"WEBP",
        }
        if len(content) > MAX_IMAGE or not signatures[match[1]]:
            raise ValueError("The file does not match its image type.")
