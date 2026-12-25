"""Proseform drafts on disk: one JSON file per draft, rolling version snapshots, and manuscript settings."""
import hashlib
import math
import stat
import fcntl
import tempfile
import json
import os
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from threading import RLock

VERSION_INTERVAL = 300      # seconds between automatic version snapshots of one draft
KEEP_VERSIONS = 30          # newest snapshots kept per draft
MAX_TEXT = 2_000_000        # characters per draft (a long novel is well under this)
MAX_TITLE = 200
DRAFT_ID = re.compile(r"[0-9a-f]{12}")
SETTINGS = ("name", "byline", "address", "phone", "email", "font")
FONTS = ('Times New Roman', 'Courier New', 'Arial', 'Arial Black', 'Comic Sans MS', 'Georgia', 'Helvetica', 'Impact', 'Palatino', 'Trebuchet MS', 'Verdana', 'Baskerville', 'Avenir', 'Optima')


# Bound malformed on-disk planning metadata before it reaches a renderer or
# becomes a new revision. Existing bytes are never normalized on a failed read.
MAX_PLANNING_BYTES = 128 * 1024 * 1024
MAX_STORYBOARD_SLOT = 5000
MAX_STORYBOARD_CARDS = 5000
MAX_PLANNING_REVISION = (1 << 53) - 1


def planning_warning(label):
    return f"{label} data needs review. Existing records were preserved; restore a verified copy before changing this board."


def planning_revision(value):
    return type(value) is int and 0 <= value < MAX_PLANNING_REVISION


def planning_id(value):
    return isinstance(value, str) and 1 <= len(value) <= 128 and all(ord(c) >= 32 and ord(c) != 127 for c in value) and bool(value.strip())


def read_planning_json(path, default, label):
    path = Path(path)
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError()
        with path.open("rb") as source:
            opened = os.fstat(source.fileno())
            size = opened.st_size
            if not os.path.samestat(info, opened) or size > MAX_PLANNING_BYTES:
                raise ValueError()
            raw = source.read(size + 1)
        if len(raw) != size:
            raise ValueError()
        def invalid_constant(_):
            raise ValueError()
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError()
                key.encode("utf-8")
                result[key] = value
            return result
        value = json.loads(raw, parse_constant=invalid_constant, object_pairs_hook=unique)
        # Validate all strings and finite numbers, including unknown legacy
        # fields, so GET never serializes malformed data or rewrites duplicate keys.
        pending = [value]
        while pending:
            part = pending.pop()
            if isinstance(part, str):
                part.encode("utf-8")
            elif isinstance(part, dict):
                pending.extend(part.values())
            elif isinstance(part, list):
                pending.extend(part)
            elif isinstance(part, float) and not math.isfinite(part):
                raise ValueError()
        return value
    except FileNotFoundError:
        return default
    except (OSError, ValueError, RecursionError):
        raise ValueError(planning_warning(label)) from None


def planning_json(value, label, *, compact=False):
    try:
        text = json.dumps(value, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":") if compact else None)
        if len(text.encode("utf-8")) > MAX_PLANNING_BYTES:
            raise ValueError()
        return text
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError(planning_warning(label)) from None


class DraftConflict(ValueError):
    """The draft was saved from somewhere else (another tab) since this copy was loaded."""


DOCUMENT_WARNING = ("A saved document is damaged or has inconsistent identity. Its file was left unchanged; "
                    "review your local recovery archive before restoring it.")


class DraftRecordError(ValueError):
    """Do not act on a damaged record or guess its identity/privacy."""


def validate_draft_record(draft, expected_id):
    """Required record schema, with compatible optional legacy fields.

    The disk filename/request, not the embedded metadata, establishes identity.
    Never coerce ambiguous privacy, revision or filing fields to defaults.
    """
    def number(value):
        if type(value) not in (int,float):return False
        try:return math.isfinite(value)
        except OverflowError:return False
    def plain(value):
        if not isinstance(value,str):return False
        try:value.encode('utf-8')
        except UnicodeError:return False
        return True
    if (not isinstance(expected_id,str) or not DRAFT_ID.fullmatch(expected_id)
            or not isinstance(draft,dict) or draft.get('id')!=expected_id
            or not plain(draft.get('title')) or not plain(draft.get('text'))
            or type(draft.get('revision')) is not int or draft['revision']<0
            or not number(draft.get('updated'))
            or ('versioned' in draft and not number(draft['versioned']))
            or ('location_revision' in draft and (type(draft['location_revision']) is not int or draft['location_revision']<0))
            or ('folder' in draft and not plain(draft['folder']))
            or (draft.get('folder_id') is not None and
                (not isinstance(draft['folder_id'],str) or not DRAFT_ID.fullmatch(draft['folder_id'])))
            or any(key in draft and type(draft[key]) is not bool for key in ('local_only','reference'))
            or ('trashed_at' in draft and not number(draft['trashed_at']))):
        raise DraftRecordError(DOCUMENT_WARNING)
    return draft


def strict_record_json(raw):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise DraftRecordError(DOCUMENT_WARNING)
            result[key]=value
        return result
    return json.loads(raw,object_pairs_hook=unique)


def read_draft_record(path):
    path=Path(path)
    try:
        info=path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or path.parent.is_symlink() or path.parent.parent.is_symlink()):
            raise DraftRecordError(DOCUMENT_WARNING)
        return validate_draft_record(strict_record_json(path.read_text(encoding='utf-8')),path.stem)
    except (OSError,UnicodeError,ValueError,TypeError) as error:
        raise DraftRecordError(DOCUMENT_WARNING) from error


def _write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique, private temporary files also protect concurrent service writers.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix="." + path.name + ".", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def check_beta_library(folder):
    """Reject known regular libraries, including symlink aliases, before any I/O."""
    selected = Path(folder).resolve()
    protected = (Path.home() / 'Projects/Proseform/data',
                 Path.home() / 'Library/Application Support/Proseform Prototype/Library')
    if any(selected == root.resolve() or selected.is_relative_to(root.resolve()) for root in protected):
        raise ValueError('The beta cannot open the regular Proseform writing library. Choose a separate fictional test library.')


class LibraryLock:
    """Only one backend process may write a library; the OS releases crash locks."""
    def __init__(self, folder):
        self.path = Path(folder) / '.proseform.lock'
        self.handle = None

    def __enter__(self):
        check_beta_library(self.path.parent)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open('a')
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            self.handle = None
            raise RuntimeError('This library is already open in another Proseform process.') from None
        return self

    def __exit__(self, *args):
        self.handle.close()


def _version_files(folder):
    return sorted(folder.glob("*.txt"), key=lambda path: path.stem)


def word_count(text):
    return len(re.findall(r"\S+", re.sub(r"</?(?:sz[0-3]|f(?:[0-9]|1[0-3]))>|(?m:^<align:(?:center|right)>)", "", text)))


_INLINE = re.compile(r"<u>(.*?)</u>|(\*{1,3})([^*\n]+)\2|<sz([0-3])>([^\n]*?)</sz\4>|<s>([^\n]*?)</s>|<f([0-9]|1[0-3])>([^\n]*?)</f\7>")

def _visible(match):
    value = next(match[i] for i in (1,3,5,6,8) if match[i] is not None)
    return _INLINE.sub(_visible, value)

def indexed_words(text):
    """Count visible prose in the folder index, excluding structural markers."""
    text = re.sub(r"(?m)^[ \t]*(?:#|\*[ \t]*\*[ \t]*\*)[ \t]*$", "", text)
    text = re.sub(r"(?m)^[ \t]*(?:####(?=\s)|#{1,3})[ \t]*(?=[^#\s])", "", text)
    return len(re.sub(r"(?m)^<align:(?:center|right)>", "", _INLINE.sub(_visible,text)).split())


class Drafts:
    def __init__(self, folder, *, initialize_template=False, new_library=False, story_root_id=None):
        check_beta_library(folder)
        self.folder = Path(folder)
        self.story_root_id = story_root_id
        self.lock = RLock()
        from proseform_folders import FolderTree
        self.filing = FolderTree(self)
        if initialize_template and (not self.folder.exists() or
                (new_library and not any(path.name != '.proseform.lock' for path in self.folder.iterdir()))):
            self.filing.initialize_template()

    def _path(self, draft_id):
        if not isinstance(draft_id, str) or not DRAFT_ID.fullmatch(draft_id):
            raise ValueError("Choose a saved draft.")
        return self.folder / "drafts" / f"{draft_id}.json"

    def _record(self,path):
        # A legitimate document occupies exactly one active/Trash location.
        # Preserve both if a damaged restore produced a duplicate.
        path=Path(path)
        opposite=self.folder/('trash' if path.parent.name=='drafts' else 'drafts')/path.name
        if opposite.exists() or opposite.is_symlink():
            raise DraftRecordError(DOCUMENT_WARNING)
        return read_draft_record(path)

    def _read(self, draft_id):
        path = self._path(draft_id)
        if not path.exists() and not path.is_symlink():
            raise ValueError("That draft no longer exists.")
        draft = self._record(path)
        location = self.filing.location(draft)
        draft['folder'] = location['folder']
        if location['folder_anchor'] is not None:
            draft['folder_id'] = location['folder_anchor']
        if self.filing.trashed_ancestor(self.filing.load(),location['folder_anchor']):
            raise ValueError('Restore this document’s folder from Trash before editing it.')
        return draft

    def list(self, *, include_folder_trash=False):
        with self.lock:
            return self._list(include_folder_trash=include_folder_trash)

    def _list(self, *, include_folder_trash=False):
        drafts = []
        folders = self.filing.load()
        for path in (self.folder / "drafts").glob("*.json"):
            try:
                draft = self._record(path)
            except DraftRecordError:
                continue
            location = self.filing.location(draft,folders)
            if not include_folder_trash and self.filing.trashed_ancestor(folders,location['folder_anchor']):continue
            drafts.append({"id": draft["id"], "title": draft["title"], "updated": draft["updated"],
                           "words": indexed_words(draft["text"]), "reference":draft.get("reference",False), **{k:location[k] for k in ('folder','folder_id','local_only')},
                           "location_revision":draft.get('location_revision',0)})
        return sorted(drafts, key=lambda draft: draft["updated"], reverse=True)

    def _create(self, draft_id, title, text="", *, folder_id=..., local_only=False, reference=False):
        target=self._path(draft_id)
        archived=self.folder/'trash'/target.name
        if target.exists() or target.is_symlink() or archived.exists() or archived.is_symlink():
            raise DraftConflict("A document with this identity already exists. No saved file was replaced.")
        draft = {"id": draft_id, "title": title, "text": text, "revision": 0,
                 "updated": time.time(), "versioned": 0}
        if local_only: draft["local_only"] = True
        if reference: draft["reference"] = True
        folders = self.filing.load()
        default = self.filing.active_id(folders,folders['default_id']) if folder_id is ... else self.filing._parent(folders,folder_id)
        if self.filing.trashed_ancestor(folders,default):default=None
        if default is not None:
            draft.update(folder_id=default,folder=self.filing.path(folders,default))
        _write_atomic(self._path(draft_id), json.dumps(draft, ensure_ascii=False))
        return self.public(draft)

    def recovery_copy(self, data):
        text = data.get('text')
        if not isinstance(text,str) or len(text)>MAX_TEXT:
            raise ValueError('Check the recovery text length.')
        with self.lock:
            source = self.load(data.get('id'))
            title = self._title(data.get('title'))[:MAX_TITLE-12] + ' (recovered)'
            return self._create(uuid.uuid4().hex[:12],title,text,folder_id=source['folder_id'],
                                local_only=source['local_only'] or data.get('local_only') is True,
                                reference=source['reference'])

    def create(self, title="Untitled", *, folder_id=..., reference=False):
        if type(reference) is not bool:
            raise ValueError("Choose a draft or a reference note.")
        with self.lock:
            return self._create(uuid.uuid4().hex[:12], self._title(title), folder_id=folder_id, reference=reference)

    def load(self, draft_id):
        with self.lock:
            draft=self._read(draft_id)
            if self.filing.trashed_ancestor(self.filing.load(),draft.get('folder_id')):
                raise ValueError('Restore this document’s folder from Trash before opening it.')
            return self.public(draft)

    def public(self, draft):
        location = self.filing.location(draft)
        return {**{key:draft[key] for key in ('id','title','text','revision','updated')},
                **{key:location[key] for key in ('folder','folder_id','local_only')},
                'location_revision':draft.get('location_revision',0), 'reference':draft.get('reference',False)}

    @staticmethod
    def _title(title):
        if not isinstance(title, str):
            raise ValueError("The title must be text.")
        title = " ".join(title.split())[:MAX_TITLE]
        return title or "Untitled"

    def save(self, draft_id, title, text, revision):
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ValueError("The draft must be text under two million characters.")
        title = self._title(title)
        with self.lock:
            draft = self._read(draft_id)
            self._check_revision(draft, revision)
            if draft["title"] == title and draft["text"] == text:
                return {"revision": draft["revision"], "updated": draft["updated"], "saved": False}
            now = time.time()
            draft.update(title=title, text=text, revision=revision + 1, updated=now)
            if now - draft.get("versioned", 0) >= VERSION_INTERVAL and text.strip():
                self._snapshot(draft)
                draft["versioned"] = now
            _write_atomic(self._path(draft_id), json.dumps(draft, ensure_ascii=False))
        return {"revision": draft["revision"], "updated": draft["updated"], "saved": True}

    def import_candidates(self, title):
        """Fresh identities/revisions for the import chooser; titles are not IDs."""
        key = self._title(title).casefold()
        with self.lock:
            return [{**item, 'revision': self._read(item['id'])['revision']}
                    for item in self.list() if self._title(item['title']).casefold() == key]

    def import_text(self, title, text, target=None, revision=None, *, folder_id=...):
        with self.lock:
            if target is not None:
                current = self._read(target)
                self._check_revision(current, revision)
                if self._title(current['title']).casefold() != self._title(title).casefold():
                    raise DraftConflict('The selected document was renamed. Import again and choose its current target.')
                self._snapshot(current)
            else:
                current = self._create(uuid.uuid4().hex[:12], self._title(title), folder_id=folder_id)
            self.save(current['id'], title, text, current['revision'])
            return self.load(current['id'])

    def move_folder(self, draft_id, folder):
        with self.lock:
            folder_id = self.filing.ensure_path(folder)
            draft = self._read(draft_id)
            draft['folder_id'] = folder_id
            draft['folder'] = self.filing.path(self.filing.load(),folder_id)
            draft['location_revision'] = draft.get('location_revision',0)+1
            _write_atomic(self._path(draft_id), json.dumps(draft, ensure_ascii=False))
        return {"folder": draft["folder"]}

    def file_document(self, data):
        with self.lock:
            draft = self._read(data.get('draft_id'))
            if type(data.get('location_revision')) is not int or data['location_revision']!=draft.get('location_revision',0):
                raise DraftConflict('The document was filed elsewhere. Review its destination.')
            folders=self.filing.load()
            folder_id=self.filing._parent(folders,data.get('folder_id'))
            if 'local_only' in data and type(data['local_only']) is not bool:
                raise ValueError('Choose whether this document is local only.')
            draft.update(folder_id=folder_id,folder=self.filing.path(folders,folder_id),
                         location_revision=draft.get('location_revision',0)+1)
            if 'local_only' in data:draft['local_only']=data['local_only']
            if 'reference' in data:
                if type(data['reference']) is not bool:
                    raise ValueError('Choose a draft or a reference note.')
                draft['reference']=data['reference']
            _write_atomic(self._path(data['draft_id']),json.dumps(draft,ensure_ascii=False))
            return self.public(draft)

    def _snapshot(self, draft):
        folder = self.folder / "versions" / draft["id"]
        stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        path = folder / f"{stamp}.txt"
        suffix = 1
        while path.exists():
            path = folder / f"{stamp}-{suffix:03d}.txt"
            suffix += 1
        _write_atomic(path, f"{draft['title']}\n\n{draft['text']}\n")
        for old in _version_files(folder)[:-KEEP_VERSIONS]:
            try:
                old.unlink()
            except OSError:
                pass  # deletion may be blocked; the snapshot itself is safe

    def versions(self, draft_id):
        self._path(draft_id)
        folder = self.folder / "versions" / draft_id
        return [path.stem for path in reversed(_version_files(folder))]

    def version_text(self, draft_id, name):
        if name not in self.versions(draft_id):
            raise ValueError("That version no longer exists.")
        path=self.folder/"versions"/draft_id/f"{name}.txt"
        info=path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or path.parent.is_symlink() or path.parent.parent.is_symlink()):
            raise ValueError("This saved version is linked or unavailable. It was preserved.")
        title, separator, text = path.read_text(encoding="utf-8").partition("\n\n")
        if not title.strip() or not separator or not text.endswith("\n"):
            raise ValueError("This saved version is incomplete or damaged. It was preserved; choose another version.")
        return {"title": title, "text": text[:-1]}

    @staticmethod
    def _check_revision(draft, revision):
        if type(revision) is not int:
            raise ValueError("Missing draft revision.")
        if draft["revision"] != revision:
            raise DraftConflict("Another window saved this draft. Reopen it to review your changes.")

    @staticmethod
    def version_digest(value):
        return hashlib.sha256(json.dumps([value['title'], value['text']], ensure_ascii=False).encode('utf-8')).hexdigest()

    def restore(self, draft_id, name, revision, expected_digest=None):
        """Restore an older draft body while keeping the current title and a recovery copy."""
        with self.lock:
            draft = self._read(draft_id)
            self._check_revision(draft, revision)
            previous = self.version_text(draft_id, name)
            if expected_digest is not None and self.version_digest(previous) != expected_digest:
                raise DraftConflict('This saved version changed since its preview. Select it again before restoring.')
            if previous["text"] != draft["text"]:
                self._snapshot(draft)
                now = time.time()
                draft.update(text=previous["text"], revision=revision + 1, updated=now, versioned=now)
                _write_atomic(self._path(draft_id), json.dumps(draft, ensure_ascii=False))
        return self.public(draft)

    def trash(self, draft_id, revision):
        """Move a draft into the library trash folder so it can be recovered by hand."""
        path = self._path(draft_id)
        with self.lock:
            self._check_revision(self._read(draft_id), revision)
            self.filing.ensure_trash()
            target = self.folder / "trash" / path.name
            if target.exists():
                raise DraftConflict("A draft with this ID is already in Trash.")
            target.parent.mkdir(parents=True, exist_ok=True)
            value = self._read(draft_id)
            value["trashed_at"] = time.time()
            value['trash_origin']={'folder':value.get('folder',''),'folder_id':value.get('folder_id')}
            _write_atomic(path, json.dumps(value, ensure_ascii=False))
            os.replace(path, target)

    def list_trash(self):
        items = []
        for file in (self.folder / "trash").glob("*.json"):
            try:
                draft = self._record(file)
                items.append({"id": draft["id"], "title": draft["title"], "trashed_at": draft.get("trashed_at", file.stat().st_mtime)})
            except (OSError, DraftRecordError):
                continue
        return sorted(items, key=lambda item: item["trashed_at"], reverse=True)

    def restore_trash(self, draft_id):
        path = self._path(draft_id)
        with self.lock:
            archived = self.folder / "trash" / path.name
            if path.exists() or path.is_symlink():
                raise DraftConflict("A draft with this ID is already in Writing.")
            if not archived.is_file():
                raise ValueError("That draft is no longer in Trash.")
            value=self._record(archived)
            location=self.filing.location(value)
            if self.filing.trashed_ancestor(self.filing.load(),location['folder_anchor']):
                raise ValueError('Restore the original folder from Trash first.')
            path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(archived, path)
            return self.load(draft_id)

    def empty_trash(self):
        from proseform_trash import trash_file
        with self.lock:
            for item in self.list_trash():
                trash_file(self.folder / "trash" / (item['id'] + '.json'))
        return {"emptied": True}

    def mirror_source(self,draft_id):
        """Read only this library's saved or recoverably trashed source."""
        with self.lock:
            path=self._path(draft_id)
            archived=not path.exists()
            if archived:path=self.folder/'trash'/path.name
            value=self._record(path)
            location=self.filing.location(value)
            value.update(folder=location['folder'],local_only=location['local_only'])
            value['in_trash']=archived or bool(self.filing.trashed_ancestor(self.filing.load(),location['folder_anchor']))
            return value

    def merge(self, body):
        with self.lock:
            first, second = self._read(body.get('first')), self._read(body.get('second'))
            if first['id'] == second['id']:
                raise ValueError('Pick two different documents.')
            self._check_revision(first, body.get('first_revision'))
            self._check_revision(second, body.get('second_revision'))
            if bool(first.get('local_only')) != bool(second.get('local_only')):
                raise ValueError('Cannot merge a Local-only draft with a mirror-eligible draft. Make both Local-only if you want to keep the combined writing private.')
            offset = body.get('offset')
            encoding = body.get('offset_encoding', 'codepoint')
            if encoding not in ('codepoint', 'utf-16'):
                raise ValueError('Choose a supported merge position encoding.')
            if encoding == 'utf-16':
                raw = first['text'].encode('utf-16-le')
                if type(offset) is not int or not 0 <= offset <= len(raw) // 2:
                    raise ValueError('Choose a paragraph boundary.')
                try:
                    offset = len(raw[:offset * 2].decode('utf-16-le'))
                except UnicodeDecodeError:
                    raise ValueError('Choose a complete character boundary.') from None
            if type(offset) is not int or offset < 0 or offset > len(first['text']) or (offset not in (0, len(first['text'])) and first['text'][offset-1] != '\n'):
                raise ValueError('Choose a paragraph boundary.')
            action = body.get('action', 'archive')
            if action not in ('archive', 'trash'):
                raise ValueError('Choose Archive or Trash.')
            before, added, after = first['text'][:offset], second['text'], first['text'][offset:]
            def join_paragraphs(left, right):
                return left + ('\n' if left and right and not left.endswith('\n') and not right.startswith('\n') else '') + right
            text = join_paragraphs(join_paragraphs(before, added), after)
            if len(text) > MAX_TEXT:
                raise ValueError('The merged document is too large.')
            token = uuid.uuid4().hex[:12]
            journal = self.folder / 'merges' / (token + '.json')
            archive='Archived'
            if self.story_root_id:
                archive=self.filing.path(self.filing.load(),self.story_root_id)+'/Archived'
            record={'phase':'prepared','first':first,'second':second,'action':action,'merged_text':text,'archive_folder':archive}
            _write_atomic(journal,json.dumps(record,ensure_ascii=False))
            self._snapshot(first)
            try:
                saved = self.save(first['id'], first['title'], text, first['revision'])
                if not saved['saved']:
                    first_copy = {**first, 'revision': first['revision'] + 1}
                    _write_atomic(self._path(first['id']), json.dumps(first_copy, ensure_ascii=False))
                if action == 'trash': self.trash(second['id'], second['revision'])
                else: self.move_folder(second['id'],archive)
                # Record the exact successful post-merge filing identities so Undo
                # cannot silently reverse later privacy/location/reference changes.
                after_first=self._read(first['id'])
                after_second_path=self.folder / ('trash' if action=='trash' else 'drafts') / (second['id']+'.json')
                after_second=self._record(after_second_path)
                record.update(phase='committed',after_first_filing=self._merge_filing_state(after_first),
                              after_second_filing=self._merge_filing_state(after_second))
                if action=='archive':record['archive_folder']=after_second.get('folder')
                _write_atomic(journal,json.dumps(record,ensure_ascii=False))
            except Exception:
                _write_atomic(self._path(first['id']), json.dumps(first, ensure_ascii=False))
                _write_atomic(self._path(second['id']), json.dumps(second, ensure_ascii=False))
                (self.folder / 'trash' / (second['id'] + '.json')).unlink(missing_ok=True)
                record['phase']='rolled_back'
                _write_atomic(journal,json.dumps(record,ensure_ascii=False))
                raise
            return {'id': first['id'], 'second': second['id'], 'token': token, 'action': action}

    @staticmethod
    def _merge_filing_state(doc):
        return (doc.get('folder_id'),doc.get('location_revision',0),bool(doc.get('local_only')),bool(doc.get('reference')))

    def _read_merge_journal(self,path):
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or path.parent.is_symlink():
            raise DraftRecordError(DOCUMENT_WARNING)
        value=strict_record_json(path.read_text(encoding='utf-8'))
        if (not isinstance(value,dict) or value.get('phase') not in (None,'prepared','committed','rolled_back','undoing')
                or value.get('action') not in ('archive','trash') or not isinstance(value.get('merged_text'),str)):
            raise DraftRecordError(DOCUMENT_WARNING)
        first,second=value.get('first'),value.get('second')
        for doc in (first,second):
            validate_draft_record(doc,doc.get('id') if isinstance(doc,dict) else None)
        if first['id']==second['id']:raise DraftRecordError(DOCUMENT_WARNING)
        return value

    def recover_pending_merges(self):
        """Recover only provably staged new merge journals on workspace startup.

        Never replay old undocumented journals or overwrite later edits. A
        committed merge remains committed; a first-write-only merge rolls back
        to the prior first draft, with a version and monotonically newer revision.
        Ambiguous states preserve every file for manual review.
        """
        outcomes=[]
        with self.lock:
            for journal in (self.folder/'merges').glob('*.json'):
                try:
                    value=self._read_merge_journal(journal)
                    if value.get('phase')=='undoing':
                        self._finish_pending_undo(journal,value)
                        outcomes.append('undone');continue
                    if value.get('phase')!='prepared':continue
                    first,second=value['first'],value['second'];action=value['action']
                    validate_draft_record(first,first.get('id'));validate_draft_record(second,second.get('id'))
                    if first['id']==second['id'] or action not in ('trash','archive'):
                        raise DraftRecordError(DOCUMENT_WARNING)
                    def same(doc,wanted):
                        return (doc['id']==wanted['id'] and doc['title']==wanted['title'] and doc['text']==wanted['text']
                                and doc['revision']==wanted['revision'] and self._merge_filing_state(doc)==self._merge_filing_state(wanted))
                    current=self._read(first['id']);live=self._path(second['id']);trashed=self.folder/'trash'/live.name
                    if live.exists() and trashed.exists():raise ValueError('Both second-draft copies exist.')
                    second_current=self._record(live if live.exists() else trashed)
                    before_first=same(current,first)
                    merged_first=(current['id']==first['id'] and current['title']==first['title'] and current['text']==value['merged_text']
                                  and current['revision']==first['revision']+1 and self._merge_filing_state(current)==self._merge_filing_state(first))
                    before_second=live.exists() and same(second_current,second)
                    after_second=(second_current['id']==second['id'] and second_current['title']==second['title'] and second_current['text']==second['text']
                                  and second_current['revision']==second['revision'] and bool(second_current.get('local_only'))==bool(second.get('local_only'))
                                  and bool(second_current.get('reference'))==bool(second.get('reference')) and
                                  ((action=='trash' and trashed.exists() and self._merge_filing_state(second_current)==self._merge_filing_state(second)) or
                                   (action=='archive' and live.exists() and second_current.get('folder')==value['archive_folder']
                                    and second_current.get('location_revision',0)==second.get('location_revision',0)+1)))
                    rolled_first=(current['id']==first['id'] and current['text']==first['text'] and current['title']==first['title']
                                  and current['revision']==first['revision']+2 and self._merge_filing_state(current)==self._merge_filing_state(first))
                    if merged_first and after_second:
                        value.update(phase='committed',after_first_filing=self._merge_filing_state(current),after_second_filing=self._merge_filing_state(second_current))
                    elif before_second and (before_first or rolled_first):
                        value['phase']='rolled_back'
                    elif before_second and merged_first:
                        self._snapshot(current)
                        restored={**first,'revision':current['revision']+1,'updated':time.time()}
                        _write_atomic(self._path(first['id']),json.dumps(restored,ensure_ascii=False))
                        value['phase']='rolled_back'
                    else:
                        raise ValueError('Pending merge differs from its journal.')
                    _write_atomic(journal,json.dumps(value,ensure_ascii=False));outcomes.append(value['phase'])
                except (OSError,ValueError,KeyError,TypeError,AttributeError):
                    # No automatic destructive operation when identity is uncertain.
                    # Leave prepared journal intact so a later recovery can review.
                    outcomes.append('review_required')
        return outcomes

    def _finish_pending_undo(self,journal,value):
        """Complete the documented Undo only from exact known staged states."""
        from proseform_publication import move_exclusive,publish_new
        import errno
        before_first,before_second=value.get('undo_before_first'),value.get('undo_before_second')
        after_first,after_second=value.get('undo_after_first'),value.get('undo_after_second')
        first,second=value['first'],value['second']
        first_path=self._path(first['id']);second_path=self._path(second['id'])
        trash_path=self.folder/'trash'/second_path.name
        for doc in (before_first,after_first):
            validate_draft_record(doc,first_path.stem)
        for doc in (before_second,after_second):
            validate_draft_record(doc,second_path.stem)
        # Validate the intended Undo against the original recorded snapshots,
        # not just the current staged record. A damaged journal cannot choose
        # a different ID or introduce a different body/privacy state.
        first_expected={**first,'revision':before_first['revision']+1,'updated':after_first['updated']}
        second_expected={**second,'location_revision':before_second.get('location_revision',0)+1}
        if after_first!=first_expected or after_second!=second_expected:
            raise DraftRecordError(DOCUMENT_WARNING)
        if first_path==second_path or value['action'] not in ('trash','archive'):
            raise DraftRecordError(DOCUMENT_WARNING)
        def state(path):
            return self._record(path)
        def same(doc,wanted):
            return (all(doc.get(k)==wanted.get(k) for k in ('id','title','text','revision','updated','versioned'))
                    and self._merge_filing_state(doc)==self._merge_filing_state(wanted))
        first_current=state(first_path)
        first_before=same(first_current,before_first);first_after=same(first_current,after_first)
        if not (first_before or first_after):raise DraftConflict('The first draft changed during Undo. Recovery preserved.')
        # Never overwrite an independently arrived active or trashed document.
        if value['action']=='trash':
            if second_path.exists() and trash_path.exists():raise DraftConflict('Both second-draft paths exist. Undo recovery preserved.')
            if trash_path.exists():
                second_before=same(state(trash_path),before_second);second_after=False
                if not second_before:raise DraftConflict('The trashed draft changed during Undo recovery.')
            else:
                second_current=state(second_path)
                second_before=same(second_current,before_second);second_after=same(second_current,after_second)
        else:
            second_current=state(second_path)
            second_before=same(second_current,before_second);second_after=same(second_current,after_second)
        if not (second_before or second_after):raise DraftConflict('The second draft changed during Undo. Recovery preserved.')
        # Validate both records before changing either. Each subsequent write is
        # recoverable from the already-published undo journal and monotonic IDs.
        if first_before:
            self._snapshot(first_current)
            _write_atomic(first_path,json.dumps(after_first,ensure_ascii=False))
        if not second_after:
            if value['action']=='trash' and trash_path.exists():
                second_path.parent.mkdir(parents=True,exist_ok=True)
                try:move_exclusive(trash_path,second_path)
                except OSError as error:
                    if error.errno not in {errno.ENOTSUP,errno.EOPNOTSUPP,errno.ENOSYS,errno.EINVAL}:raise
                    # Non-Mac/new-file fallback never replaces an arriving
                    # destination. If links temporarily coexist, verify identity
                    # before removing only the redundant old directory entry.
                    publish_new(trash_path,second_path)
                    if trash_path.exists():
                        if not os.path.samestat(trash_path.stat(),second_path.stat()):
                            raise DraftConflict('Undo move needs review; both copies preserved.')
                        trash_path.unlink()
            _write_atomic(second_path,json.dumps(after_second,ensure_ascii=False))
        if not same(state(first_path),after_first) or not same(state(second_path),after_second):
            raise DraftConflict('Undo publication needs recovery; journal preserved.')
        journal.unlink()

    def undo_merge(self, token):
        with self.lock:
            self._path(token)
            path = self.folder / 'merges' / (token + '.json')
            value = self._read_merge_journal(path)
            if value.get('phase') == 'undoing':
                self._finish_pending_undo(path,value)
                return {'id':value['first']['id'],'second':value['second']['id']}
            if value.get('phase') in ('prepared','rolled_back'):
                raise DraftConflict('The interrupted merge is not committed. Review Versions and its recovery journal.')
            first, second = value['first'], value['second']
            validate_draft_record(first,first.get('id'));validate_draft_record(second,second.get('id'))
            if first['id']==second['id'] or value['action'] not in ('trash','archive'):
                raise DraftRecordError(DOCUMENT_WARNING)
            current = self._read(first['id'])
            if current['text'] != value['merged_text'] or current['revision'] != first['revision'] + 1:
                raise DraftConflict('The merged document changed. Use Versions to review it.')
            expected_first=tuple(value.get('after_first_filing',self._merge_filing_state(first)))
            if self._merge_filing_state(current)!=expected_first:
                raise DraftConflict('The merged draft was filed or its privacy/reference setting changed. Undo stopped; review Versions and Library separately.')
            other_path = self.folder / ('trash' if value['action'] == 'trash' else 'drafts') / (second['id'] + '.json')
            if not other_path.is_file():
                raise DraftConflict('The second document is not in the expected Archive or Trash. Review the saved recovery journal and Versions.')
            other = self._record(other_path)
            expected_archive=value.get('archive_folder','Archived')
            if other['text'] != second['text'] or other['revision'] != second['revision'] or other['title'] != second['title'] or (value['action'] == 'archive' and other.get('folder') != expected_archive):
                raise DraftConflict('The second document changed. Restore it separately.')
            if 'after_second_filing' in value:
                expected_second=tuple(value['after_second_filing'])
            elif value['action']=='archive':
                expected_second=(other.get('folder_id'),second.get('location_revision',0)+1,bool(second.get('local_only')),bool(second.get('reference')))
            else:expected_second=self._merge_filing_state(second)
            if self._merge_filing_state(other)!=expected_second:
                raise DraftConflict('The second draft was filed or its privacy/reference setting changed. Undo stopped; restore it separately.')
            if value['action']=='trash' and self._path(second['id']).exists():
                raise DraftConflict('A second draft already exists in Writing. Undo stopped.')
            restored_first={**first,'revision':current['revision']+1,'updated':time.time()}
            restored_second={**second,'location_revision':other.get('location_revision',0)+1}
            value.update(phase='undoing',undo_before_first=current,undo_before_second=other,
                         undo_after_first=restored_first,undo_after_second=restored_second)
            _write_atomic(path,json.dumps(value,ensure_ascii=False))
            self._finish_pending_undo(path,value)
            return {'id': first['id'], 'second': second['id']}

    @staticmethod
    def _validate_timeline(board):
        from proseform_vision import validate_embedded_references
        try:
            if (not isinstance(board, dict) or not planning_revision(board.get("revision"))
                    or not isinstance(board.get("cards"), list) or len(board["cards"]) > MAX_STORYBOARD_CARDS):
                raise ValueError()
            identities, active_slots, linked_drafts, images = set(), set(), set(), set()
            for position, card in enumerate(board["cards"]):
                if not isinstance(card, dict):
                    raise ValueError()
                # Older boards used array order and omitted optional metadata.
                card.setdefault("slot", position)
                card.setdefault("draft_id", None)
                ident, slot, draft = card.get("id"), card["slot"], card["draft_id"]
                if (not isinstance(ident, str) or not DRAFT_ID.fullmatch(ident) or ident in identities
                        or type(slot) is not int or not 0 <= slot <= MAX_STORYBOARD_SLOT
                        or not isinstance(card.get("title"), str) or not card["title"].strip() or len(card["title"]) > MAX_TITLE
                        or not isinstance(card.get("text"), str) or len(card["text"]) > MAX_TEXT
                        or type(card.get("trashed", False)) is not bool
                        or "green" in card and type(card["green"]) is not bool
                        or card.get("note_format", "plain") not in ("plain", "bullets", "numbered")
                        or draft is not None and draft != "" and (not isinstance(draft, str) or not DRAFT_ID.fullmatch(draft) or draft in linked_drafts)):
                    raise ValueError()
                identities.add(ident)
                if draft:
                    linked_drafts.add(draft)
                # Historical recoverable trash may reserve a slot that an active
                # card occupies; restore already resolves that legacy overlap.
                if not card.get("trashed"):
                    if slot in active_slots:
                        raise ValueError()
                    active_slots.add(slot)
                if "vision_images" in card:
                    validate_embedded_references(card["vision_images"], images)
        except (ValueError, TypeError, KeyError):
            raise ValueError(planning_warning("Storyboard")) from None
        return board

    def _timeline(self):
        board = read_planning_json(self.folder / "timeline.json", {"revision": 0, "cards": []}, "Storyboard")
        return self._validate_timeline(board)

    def _archived_card(self, card, folders=None):
        draft_id = card.get("draft_id")
        if not draft_id:return False
        path=self._path(draft_id)
        if not path.exists():return (self.folder / "trash" / f"{draft_id}.json").is_file()
        # Folder Trash is recoverable: the linked draft remains physically in
        # drafts but is unavailable until its ancestor is restored. Keep card,
        # slot and source-card-linked Timeline event intact but hidden.
        try:doc=self._record(path)
        except DraftRecordError:return True  # A damaged linked manuscript is not an editable card.
        folders=self.filing.load() if folders is None else folders
        anchor=self.filing.location(doc,folders)['folder_anchor']
        return bool(self.filing.trashed_ancestor(folders,anchor))

    def _visible_timeline(self, board):
        cards, trash, reserved = [], [], []
        folders=self.filing.load()
        for original in board["cards"]:
            archived = bool(self._archived_card(original,folders))
            if original.get("trashed"):
                trash.append({"id": original["id"], "title": original["title"], "draft_archived": archived})
                reserved.append(original["slot"])
                continue
            if archived:
                reserved.append(original["slot"])
                continue
            card = dict(original)
            card.setdefault("green", bool(card.get("draft_id")))
            if card.get("draft_id") and not self._path(card["draft_id"]).is_file():
                card["draft_id"] = None
            cards.append(card)
        return {**board, "cards": sorted(cards, key=lambda card: card["slot"]), "trash": trash,
                "reserved_slots": sorted(set(reserved))}

    def timeline(self):
        with self.lock:return self._visible_timeline(self._timeline())

    def change_timeline(self, data):
        with self.lock:
            board = self._timeline()
            if type(data.get("revision")) is not int or data["revision"] != board["revision"]:
                raise DraftConflict("The Storyboard changed in another window. Review the latest cards and try again.")
            cards = board["cards"]
            action = data.get("action")
            draft_id = None
            next_slot = max((item["slot"] for item in cards), default=-1) + 1
            if action == "attach":
                attached = self._read(data.get("draft_id"))
                linked = next((card for card in cards if card["draft_id"] == attached["id"]), None)
                if linked:
                    if not linked.pop("trashed", False):
                        return self._visible_timeline(board)
                else:
                    cards.append({"id": uuid.uuid4().hex[:12], "draft_id": attached["id"],
                                  "title": attached["title"], "text": attached["text"], "green": False, "slot": next_slot})
            elif action == "create":
                requested_slot = data.get("slot")
                slot = next_slot if requested_slot is None else self._empty_slot(cards, requested_slot, next_slot)
                card_id = data.get("id") or uuid.uuid4().hex[:12]
                if not isinstance(card_id, str) or not DRAFT_ID.fullmatch(card_id) or any(item["id"] == card_id for item in cards):
                    raise ValueError("This Storyboard note already exists or its ID is invalid.")
                card = {"id": card_id, "draft_id": None, "slot": slot}
                self._write_note(card, data)
                cards.append(card)
            else:
                card = next((item for item in cards if item["id"] == data.get("id")), None)
                if card is None or self._archived_card(card):
                    raise ValueError("That Storyboard card is unavailable.")
                if action == "restore":
                    if not card.pop("trashed", False):
                        return self._visible_timeline(board)
                    if any(item is not card and item["slot"] == card["slot"] and not item.get("trashed")
                           for item in cards):
                        card["slot"] = next_slot
                elif card.get("trashed"):
                    raise ValueError("Restore this card before editing it.")
                elif action in {"trash", "delete"}:
                    if "text" in data:
                        self._write_note(card, data)
                    card["trashed"] = True
                elif action == "insert":
                    # Reorder visible cards amongst their existing occupied positions.
                    # Intentional empty slots and all hidden/recoverable cards keep
                    # their positions, data and identities exactly as before.
                    visible = sorted((item for item in cards if not item.get("trashed")
                                      and not self._archived_card(item)), key=lambda item: item["slot"])
                    target = next((item for item in visible if item["id"] == data.get("target_id")), None)
                    side = data.get("side")
                    if target is None or side not in ("before", "after"):
                        raise ValueError("That Storyboard insertion position is unavailable.")
                    if target is card:
                        return self._visible_timeline(board)
                    slots = [item["slot"] for item in visible]
                    if len(set(slots)) != len(slots):
                        raise ValueError("Storyboard positions overlap. Review the board before moving cards.")
                    ordered = [item for item in visible if item is not card]
                    index = ordered.index(target) + (side == "after")
                    ordered.insert(index, card)
                    if ordered == visible:
                        return self._visible_timeline(board)
                    for item, slot in zip(ordered, slots):
                        item["slot"] = slot
                elif action == "place":
                    # Direct placement is allowed only in a truly vacant slot,
                    # never an apparently empty slot reserved by a hidden card.
                    slot = data.get("slot")
                    if type(slot) is not int or not 0 <= slot <= min(next_slot + 24, MAX_STORYBOARD_SLOT):
                        raise ValueError("Choose a displayed Storyboard slot.")
                    if slot == card["slot"]:
                        return self._visible_timeline(board)
                    if any(item is not card and item["slot"] == slot for item in cards):
                        raise ValueError("That Storyboard slot is occupied or reserved for recovery.")
                    card["slot"] = slot
                elif action == "slot":
                    slot = data.get("slot")
                    if type(slot) is not int or not 0 <= slot <= min(next_slot + 24, MAX_STORYBOARD_SLOT):
                        raise ValueError("Choose a displayed Storyboard slot.")
                    occupant = next((item for item in cards if item is not card and item["slot"] == slot), None)
                    if occupant is not None:
                        occupant["slot"] = card["slot"]
                    card["slot"] = slot
                elif action == "move":
                    cards.sort(key=lambda item: item["slot"])
                    before = data.get("before")
                    if before == card["id"]:
                        return self._visible_timeline(board)
                    cards.remove(card)
                    position = next((index for index, other in enumerate(cards) if other["id"] == before), len(cards))
                    if before is not None and (position == len(cards) or cards[position].get("trashed")
                                               or self._archived_card(cards[position])):
                        raise ValueError("That Storyboard position is gone.")
                    cards.insert(position, card)
                    for index, item in enumerate(cards):
                        item["slot"] = index
                elif action == "color":
                    card["green"] = data.get("green") is True
                elif action in {"edit", "convert"}:
                    if action == 'convert' and 'folder_id' in data:
                        self.filing._parent(self.filing.load(),data['folder_id'])
                    self._write_note(card, data)
                    if action == "convert":
                        draft_id = card["draft_id"] or card["id"]
                        # Validate the pending board before creating a document.
                        card["draft_id"] = draft_id
                        self._validate_timeline(board)
                        planning_json(board, "Storyboard")
                        if not self._path(draft_id).exists():
                            self._create(draft_id, card["title"], card["text"])
                            if 'folder_id' in data:
                                self.file_document(dict(draft_id=draft_id,folder_id=data['folder_id'],location_revision=0))
                        card["draft_id"] = draft_id
                else:
                    raise ValueError("Choose an action for this card.")
            board["revision"] += 1
            self._validate_timeline(board)
            _write_atomic(self.folder / "timeline.json", planning_json(board, "Storyboard"))
            visible = self._visible_timeline(board)
            return {**visible, "draft_id": draft_id} if draft_id is not None else visible

    def _empty_slot(self, cards, slot, next_slot):
        if type(slot) is not int or not 0 <= slot <= min(next_slot + 24, MAX_STORYBOARD_SLOT):
            raise ValueError("Choose a displayed Storyboard slot.")
        occupant = next((item for item in cards if item["slot"] == slot), None)
        if occupant is not None:
            if not occupant.get("trashed") and not self._archived_card(occupant):
                raise ValueError("That Storyboard slot already has a note.")
            occupant["slot"] = next_slot
        return slot

    def _write_note(self, card, data):
        text = data.get("text")
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ValueError("Keep the note under two million characters.")
        note_format = data.get("note_format", card.get("note_format", "plain"))
        if note_format not in ("plain", "bullets", "numbered"):
            raise ValueError("Choose a supported note style.")
        card.update(title=self._title(data.get("title")), text=text, note_format=note_format)
        if "green" in data:
            card["green"] = data["green"] is True

    def settings(self):
        path = self.folder / "settings.json"
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        if not isinstance(saved,dict):saved = {}
        values = {key: saved.get(key, "") if isinstance(saved.get(key, ""), str) else "" for key in SETTINGS}
        values["font"] = values["font"] if values["font"] in FONTS else FONTS[0]
        return values

    def save_settings(self, values):
        if not isinstance(values, dict):
            raise ValueError("Invalid manuscript details.")
        clean = {}
        for key in SETTINGS:
            value = values.get(key, "")
            if not isinstance(value, str) or len(value) > 400:
                raise ValueError("Keep each manuscript detail under 400 characters.")
            clean[key] = value.strip()
        clean["font"] = clean["font"] if clean["font"] in FONTS else FONTS[0]
        with self.lock:
            _write_atomic(self.folder / "settings.json", json.dumps(clean, ensure_ascii=False, indent=2))
        return clean
