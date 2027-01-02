"""Structured logging: one JSON object per line, with a level, so logs can be searched and filtered."""

import json
import logging
from datetime import UTC, datetime

# Attributes every LogRecord has; anything else was passed with extra={...} and is kept.
_STANDARD = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        skip = ()
        if record.name == "django.server":  # the raw socket and a second timestamp
            skip = ("request", "server_time")
        elif record.name.startswith("celery"):  # the task's arguments: an email's can hold a private link
            skip = ("data",)
        for key, value in vars(record).items():
            if key not in _STANDARD and key not in skip and not key.startswith("_"):
                entry[key] = value if isinstance(value, (str, int, float, bool, type(None))) else str(value)
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)
