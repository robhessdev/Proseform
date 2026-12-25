"""Owner-approved folder-only template, verified read-only December 16, 2026.

No Drive identifiers, manuscript contents, or filesystem account paths belong
here. Initialization applies only to a new library, never an existing one.
"""
FOLDER_PATHS = (
    '001 | Manuscript',
    '010 | Chapter 01', '020 | Chapter 02', '030 | Chapter 03',
    '040 | Chapter 04', '050 | Chapter 05', '060 | Chapter 06',
    '070 | Chapter 07', '080 | Chapter 08', '090 | Chapter 09',
    '100 | Chapter 10', '800 | Unplaced Scenes', '810 | Notes & World',
    '820 | Outbox', '890 | Archive', '900 | Backups', '990 | System',
    '990 | System/Trash',
)
DEFAULT_PATH = '800 | Unplaced Scenes'
TRASH_PATH = '990 | System/Trash'
