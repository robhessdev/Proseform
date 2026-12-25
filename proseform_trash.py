"""Recoverable filesystem removal; Drive for desktop syncs removal to Drive Trash."""
import shutil
from pathlib import Path
from uuid import uuid4


def trash_file(path, trash_folder=None):
    path = Path(path)
    if not path.exists():
        return
    if path.is_symlink() or not path.is_file():
        raise ValueError('Only ordinary Proseform files can be moved to Trash.')
    trash = Path(trash_folder) if trash_folder else Path.home() / '.Trash'
    trash.mkdir(parents=True, exist_ok=True)
    target = trash / path.name
    if target.exists():
        target = trash / (path.stem + ' ' + uuid4().hex[:8] + path.suffix)
    shutil.move(str(path), str(target))
