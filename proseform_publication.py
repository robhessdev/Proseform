"""Atomic namespace operations used by the local mirror.

Never substitute an overwriting rename when exclusive publication is missing.
macOS uses its native exclusive/exchange operations; hard links remain a safe
new-file fallback on filesystems that do not implement exclusive rename.
"""
import ctypes
import errno
import os
import sys


def _rename_at_flags(source_fd,source,target_fd,target,flags):
    if sys.platform!='darwin':raise OSError(errno.ENOTSUP,'Descriptor-based atomic rename is unavailable.')
    library=ctypes.CDLL(None,use_errno=True);rename=library.renameatx_np
    rename.argtypes=(ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint)
    rename.restype=ctypes.c_int
    if rename(source_fd,os.fsencode(source),target_fd,os.fsencode(target),flags)!=0:
        code=ctypes.get_errno();raise OSError(code,os.strerror(code),str(target))


def _rename_flags(source,target,flags):
    if sys.platform!='darwin':
        raise OSError(errno.ENOTSUP,'Atomic rename flags are unavailable on this platform.')
    library=ctypes.CDLL(None,use_errno=True)
    rename=library.renamex_np
    rename.argtypes=(ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint)
    rename.restype=ctypes.c_int
    if rename(os.fsencode(source),os.fsencode(target),flags)!=0:
        code=ctypes.get_errno()
        raise OSError(code,os.strerror(code),str(target))


def publish_new(source,target):
    """Publish a completed file without replacing an arriving destination."""
    if hasattr(source,'_atomic'):return source._atomic(target,4)
    if sys.platform=='darwin':
        try:
            _rename_flags(source,target,0x00000004)  # SDK RENAME_EXCL
            return
        except OSError as error:
            if error.errno not in {errno.ENOTSUP,errno.EOPNOTSUPP,errno.ENOSYS,errno.EINVAL}:
                raise
    os.link(source,target)


def exchange(source,target):
    """Swap entries atomically, retaining the displaced file for validation.

    Unsupported destinations remain queued rather than risk an overwriting
    check-then-rename. The caller journals both names before this operation.
    """
    if hasattr(source,'_atomic'):return source._atomic(target,2)
    _rename_flags(source,target,0x00000002)  # SDK RENAME_SWAP


def move_exclusive(source,target):
    """Move an entry without replacing the destination or following a link."""
    if hasattr(source,'_atomic'):return source._atomic(target,4)
    _rename_flags(source,target,0x00000004)
