"""
The record a batch resumes from: one JSON line per event, on disk before the next step.

An ``attempt`` line is written before a message is handed over and ``sent`` or
``refused`` after, so a process that dies between the two leaves an attempt with no
answer. That recipient is in doubt, and is never sent to again unasked.

`.claude/rules/delivery.md` has the format and why each state means what it does.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any

from .exceptions import BatchError

__all__ = ["ATTEMPT", "REFUSED", "SENT", "Entry", "Journal"]

#: The journal format's version, in its first line.
FORMAT = 1

ATTEMPT = "attempt"
SENT = "sent"
REFUSED = "refused"

_HEADER_START = b'{"inkfold_journal": '

#: Where Windows takes the lock: past any real content, since its locks block reads,
#: and under the 2 GB its C runtime can seek to.
_LOCK_OFFSET = 2**30


@dataclass(frozen=True)
class Entry:
    """The last thing recorded for one recipient."""

    event: str
    detail: str = ""
    message_id: str = ""


class Journal:
    """
    One batch's journal file, held open and locked while the batch runs.

    The lock is the operating system's, so it goes when the process does: a
    crashed batch can be resumed at once, and two running copies cannot both send.
    """

    def __init__(self, path: str | Path, batch_id: str, now: Callable[[], datetime]) -> None:
        self.path = Path(path)
        self.entries: dict[str, Entry] = {}
        self._batch_id = batch_id
        self._now = now

    def __enter__(self) -> Journal:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._file = self.path.open("a+b")
        except OSError as exc:
            raise BatchError(f"cannot open the journal {self.path}: {exc}") from exc
        try:
            _lock(self._file, self.path)
            self._load()
        except BaseException:
            self._file.close()
            raise
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._file.close()

    def record(self, key: str, event: str, *, detail: str = "", message_id: str = "") -> None:
        """Append one event and wait until it is on disk."""
        line: dict[str, Any] = {"to": key, "event": event, "at": self._now().isoformat()}
        if message_id:
            line["id"] = message_id
        if detail:
            line["detail"] = detail
        self._append(line)
        self.entries[key] = Entry(event, detail, message_id)

    def _append(self, line: dict[str, Any]) -> None:
        self._file.write(json.dumps(line).encode("ascii") + b"\n")
        self._file.flush()
        os.fsync(self._file.fileno())

    def _load(self) -> None:
        self._file.seek(0)
        content = self._file.read()
        whole, newline, torn = content.rpartition(b"\n")
        lines = whole.split(b"\n") if newline else []
        # Checked before anything is cut, so a file that is no journal is left alone.
        started = lines[0] if lines else torn[: len(_HEADER_START)]
        if not (started.startswith(_HEADER_START) or _HEADER_START.startswith(started)):
            raise BatchError(f"{self.path} is not a batch journal; choose another path.")
        if lines:
            self._read_header(lines[0])
        for number, line in enumerate(lines[1:], start=2):
            self._read_line(number, line)
        if torn:
            # A write the last run died in. Nothing followed it, so the line
            # before it is the truth: a torn "attempt" was never sent, and a
            # torn "sent" leaves its attempt in doubt.
            self._file.truncate(len(content) - len(torn))
        if not lines:
            self._append({"inkfold_journal": FORMAT, "batch": self._batch_id})
            _sync_folder(self.path.parent)

    def _read_header(self, line: bytes) -> None:
        try:
            header = json.loads(line)
            version, batch = header["inkfold_journal"], header["batch"]
        except (ValueError, KeyError, TypeError) as exc:
            raise BatchError(f"{self.path} has an unreadable first line.") from exc
        if version != FORMAT:
            raise BatchError(
                f"{self.path} is journal format {version}; this inkfold reads {FORMAT}."
            )
        if batch != self._batch_id:
            raise BatchError(
                f"{self.path} belongs to batch {batch!r}, not {self._batch_id!r}. "
                "Give each issue its own journal, or its readers would be skipped."
            )

    def _read_line(self, number: int, line: bytes) -> None:
        try:
            item = json.loads(line)
            key, event = item["to"], item["event"]
            if not isinstance(key, str) or event not in (ATTEMPT, SENT, REFUSED):
                raise ValueError(f"unknown event {event!r}")
            entry = Entry(event, str(item.get("detail", "")), str(item.get("id", "")))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise BatchError(
                f"{self.path} line {number} is damaged, so who was sent to is not certain: {exc}"
            ) from exc
        self.entries[key] = entry


def utc_now() -> datetime:
    return datetime.now(UTC)


def _lock(handle: Any, path: Path) -> None:
    """Take the file for this process, or raise ``BatchError`` when another has it."""
    try:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(_LOCK_OFFSET)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        raise BatchError(f"{path} is in use by another run of this batch, or unlockable.") from exc


def _sync_folder(folder: Path) -> None:
    """Make a new file's name durable too; Windows has no call for it."""
    if sys.platform == "win32":
        return
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
