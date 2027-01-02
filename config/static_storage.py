"""Static file addresses that change when the file changes.

Browsers keep stylesheets and scripts for days without asking again. After an update that would show the new
pages with the old styles, so every address ends in a short fingerprint of the file's contents.
"""

import hashlib
from functools import lru_cache
from pathlib import Path

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


@lru_cache(maxsize=512)
def _fingerprint(path, modified):
    """``modified`` is only part of the cache key: an edited file is read again."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:10]


class VersionedStaticFilesStorage(StaticFilesStorage):
    def url(self, name):
        address = super().url(name)
        path = finders.find(name) if name else None
        if not path or not Path(path).is_file():
            return address
        return f"{address}?v={_fingerprint(path, Path(path).stat().st_mtime_ns)}"
