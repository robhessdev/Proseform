"""Dated recovery archives. The live library is always the source of truth."""

import hashlib
import json
import os
import re
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path
from threading import Event, Lock, Thread
from uuid import uuid4

from proseform_manuscript import manuscript_docx
from proseform_store import _write_atomic, validate_draft_record, strict_record_json, DraftRecordError, DOCUMENT_WARNING
from proseform_trash import trash_file


class LibraryBackup:
    def __init__(self, drafts, history, vision, drive_folder, local_folder=None):
        self.drafts, self.history, self.vision = drafts, history, vision
        self.drive_folder = drive_folder
        self.local_folder = Path(local_folder) if local_folder else drafts.folder / "backups"
        self.policy = drafts.folder / "backup-policy.json"
        self.lock = Lock()
        self.wake = Event()
        self.stop = Event()
        self.problem = ""
        self.worker = None

    def state(self):
        try:
            return json.loads(self.policy.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def status(self):
        with self.lock:
            state = self.state()
            return {"automatic": bool(state.get("automatic")), "drive_available": self.drive_folder() is not None,
                    "last_drive": state.get("last_drive", ""), "problem": self.problem}

    def set_automatic(self, enabled):
        if not isinstance(enabled, bool):
            raise ValueError("Choose whether to turn on daily Drive backups.")
        target = self.drive_folder() if enabled else None
        if enabled and target is None:
            raise ValueError("Open Google Drive for desktop and make My Drive available first.")
        with self.lock:
            state = self.state()
            state["automatic"] = enabled
            state["drive_target"] = str(target) if target else ""
            self.save_state(state)
            self.problem = ""
            self.wake.set()
        return self.status()

    def save_state(self, state):
        _write_atomic(self.policy, json.dumps(state, ensure_ascii=False))

    def snapshot(self):
        root = self.drafts.folder
        names = ("drafts", "versions", "trash", "timeline.json", "history.json", "settings.json", "vision-board.json", "drive-mirror.json", "merges", "custom-tools.json", "folders.json", "folder-operations", "network-policy.json")
        with self.drafts.lock, self.history.lock, self.vision.lock:
            files = {}
            for name in names:
                top = root / name
                if top.is_symlink():
                    continue
                paths = top.rglob("*") if top.is_dir() else (top,)
                for path in paths:
                    if not path.is_symlink() and path.is_file() and path.suffix in (".json", ".txt"):
                        files[path.relative_to(root).as_posix()] = path.read_bytes()
            settings = self.drafts.settings()
        return files, settings

    @staticmethod
    def fingerprint(files):
        digest = hashlib.sha256()
        for path, content in sorted(files.items()):
            digest.update(path.encode() + b"\0" + hashlib.sha256(content).digest())
        return digest.hexdigest()

    @staticmethod
    def recovery_records(files):
        """Identify damaged documents without parsing them into Word output.

        Their raw bytes still belong in a local recovery archive. Do not
        generate a misleading manuscript for an inconsistent identity.
        """
        valid, damaged = {}, []
        for name,content in files.items():
            path=Path(name)
            if (len(path.parts)!=2 or path.parts[0] not in ('drafts','trash') or path.suffix!='.json'):
                continue
            other=('trash' if path.parts[0]=='drafts' else 'drafts')+'/'+path.name
            try:
                if other in files:raise DraftRecordError(DOCUMENT_WARNING)
                value=validate_draft_record(strict_record_json(content),path.stem)
                if path.parts[0]=='drafts':valid[name]=value
            except (ValueError,UnicodeError,TypeError):
                damaged.append(name)
        return valid,sorted(damaged)

    @staticmethod
    def write_archive(folder, files, settings, digest):
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        target = folder / f"Proseform {stamp} {uuid4().hex[:8]}.zip"
        with tempfile.NamedTemporaryFile(prefix=".proseform-", suffix=".tmp", dir=folder, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
                    archive.writestr("Start Here.txt", "Proseform library backup\n\n"
                                     "Manuscripts contains Word copies of active drafts.\n"
                                     "The data folder contains saved drafts, versions, and planning data.\n"
                                     "Extract here or to a separate folder to review before restoring.\n")
                    valid,damaged=LibraryBackup.recovery_records(files)
                    report={"format":1,"fingerprint":digest}
                    if damaged:
                        report.update(damaged_records=damaged,warning=DOCUMENT_WARNING)
                        archive.writestr("Recovery warnings.txt",
                            DOCUMENT_WARNING+" Raw saved bytes are in data/; no Word copies were generated for these records.\n\n"
                            +"\n".join(damaged)+"\n")
                    archive.writestr("Backup.json", json.dumps(report))
                    for name, content in sorted(files.items()):
                        archive.writestr(f"data/{name}", content)
                        if name in valid:
                            draft = valid[name]
                            title = re.sub(r'[\\/:*?"<>|]+', ' ', draft["title"]).strip()[:100] or "Untitled"
                            archive.writestr(f"Manuscripts/{title} ({Path(name).stem}).docx",
                                             manuscript_docx(draft["title"], draft["text"], settings, layout="writing"))
                stream.flush()
                os.fsync(stream.fileno())
            except Exception:
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return target

    def create(self, destination, automatic=False):
        with self.lock:
            state = self.state()
            today = date.today().isoformat()
            if automatic and not state.get("automatic"):
                return None
            drive = self.drive_folder() if destination == "drive" else None
            if destination == "drive" and drive is None:
                raise ValueError("Google Drive is unavailable. The next check will try again.")
            if automatic and str(drive) != state.get("drive_target"):
                raise ValueError("The Drive folder changed. Re-enable backups to confirm the destination.")
            if automatic and drive:
                self.prune_automatic(drive / 'Proseform Backups' / 'Full Library' / 'Automatic')
                if state.get('last_day') == today:
                    return None
            files, settings = self.snapshot()
            digest = self.fingerprint(files)
            if automatic and (not files or state.get("drive_fingerprint") == digest):
                return None
            folder = (drive / "Proseform Backups" / "Full Library" / ("Automatic" if automatic else "Manual")
                      if drive else self.local_folder)
            target = self.write_archive(folder, files, settings, digest)
            if automatic and drive:
                self.prune_automatic(folder)
            if drive:
                state.update(drive_fingerprint=digest, last_drive=datetime.now().isoformat(timespec="seconds"))
                if automatic:
                    state["last_day"] = today
                self.save_state(state)
            self.problem = DOCUMENT_WARNING if self.recovery_records(files)[1] else ""
            return target

    @staticmethod
    def prune_automatic(folder):
        owned = []
        for path in folder.glob('Proseform *.zip'):
            if path.is_symlink() or not re.fullmatch(r'Proseform \d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2} [0-9a-f]{8}\.zip', path.name):
                continue
            try:
                with zipfile.ZipFile(path) as archive:
                    if json.loads(archive.read('Backup.json')).get('format') == 1:
                        owned.append(path)
            except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                continue
        for path in sorted(owned, key=lambda item: (item.stat().st_mtime_ns, item.name), reverse=True)[3:]:
            trash_file(path)

    def start(self):
        def worker():
            while not self.stop.is_set():
                try:
                    self.create("drive", automatic=True)
                except (OSError, ValueError, KeyError) as error:
                    with self.lock:
                        self.problem = str(error)
                self.wake.wait(60)
                self.wake.clear()
        self.worker = Thread(target=worker, daemon=True, name="Proseform backup")
        self.worker.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.worker is not None:
            self.worker.join()
