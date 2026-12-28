"""
Who a batch goes to: one address each, with the fields its message is written from.

    readers = load_recipients("readers.csv", required=("client",))
    readers[0].to          # '"Jones, Ann" <ann@example.com>'
    readers[0]["client"]   # a column of the file, refused by name when absent

Everything is checked here, before a message is built: an address that cannot be
sent to, a repeated one, and an empty required field are each a ``RecipientError``.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from email.headerregistry import Address
from pathlib import Path
from types import MappingProxyType

from .exceptions import RecipientError

__all__ = ["Recipient", "load_recipients", "unique_recipients"]


@dataclass(frozen=True)
class Recipient:
    """
    One reader: an address, a display name, and the fields that personalise their message.

    ``fields`` are plain text. One written into a field that takes HTML, such as
    ``TextBlock.content``, is escaped by the caller, like any other text there.
    """

    address: str
    name: str = ""
    fields: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        address = self.address.strip()
        if not address.isascii():
            raise RecipientError(
                f"address {address!r} has a character outside ASCII, which not every mail "
                "server takes; write an international domain in its xn-- form."
            )
        try:
            parsed = Address(self.name.strip(), addr_spec=address)
        except Exception as exc:  # the stdlib raises several types, IndexError among them
            raise RecipientError(f"{address!r} is not an email address: {exc}") from exc
        if not parsed.username or not parsed.domain:
            raise RecipientError(f"{address!r} is not an email address: it needs name@domain.")
        object.__setattr__(self, "address", address)
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))

    @property
    def key(self) -> str:
        """The address as a batch compares it, without regard to case."""
        return self.address.lower()

    @property
    def to(self) -> str:
        """The ``To`` value for ``build_message``, the name quoted when it needs to be."""
        return str(Address(self.name, addr_spec=self.address)) if self.name else self.address

    def __getitem__(self, name: str) -> str:
        """The field called ``name``; a missing one raises rather than printing blank."""
        try:
            return self.fields[name]
        except KeyError:
            held = ", ".join(sorted(self.fields)) or "none"
            raise RecipientError(
                f"{self.address} has no field {name!r}; its fields: {held}."
            ) from None


def unique_recipients(recipients: Iterable[Recipient]) -> tuple[Recipient, ...]:
    """``recipients`` as a tuple, refused when empty or when an address appears twice."""
    listed = tuple(recipients)
    if not listed:
        raise RecipientError("the recipient list is empty.")
    seen: set[str] = set()
    repeated: list[str] = []
    for recipient in listed:
        if recipient.key in seen:
            repeated.append(recipient.address)
        seen.add(recipient.key)
    if repeated:
        raise RecipientError(f"listed more than once: {', '.join(dict.fromkeys(repeated))}.")
    return listed


def load_recipients(path: str | Path, *, required: Sequence[str] = ()) -> tuple[Recipient, ...]:
    """
    The recipients in a UTF-8 CSV file, one a row under a header row.

    The ``email`` column is the address and ``name``, if any, the display name;
    every other column is a field. ``required`` names fields no row may leave empty.

    Raises:
        RecipientError: Naming every bad line at once, or an unreadable file.
    """
    source = Path(path)
    try:
        with source.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, strict=True)
            header = [column.strip() for column in next(reader, [])]
            rows = [(reader.line_num, [cell.strip() for cell in row]) for row in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise RecipientError(f"cannot read {source} as a UTF-8 CSV file: {exc}") from exc

    # `email` and `name` are matched in any case; a field keeps its spelling.
    columns = [c.lower() if c.lower() in ("email", "name") else c for c in header]
    if "email" not in columns:
        raise RecipientError(f"{source} needs an 'email' column; it has: {', '.join(header)}.")
    if "" in columns or len(set(columns)) != len(columns):
        raise RecipientError(f"{source} has an unnamed or repeated column: {', '.join(header)}.")
    absent = [name for name in required if name not in columns]
    if absent:
        raise RecipientError(f"{source} has no column for: {', '.join(absent)}.")

    problems: list[str] = []
    found: list[Recipient] = []
    first_line: dict[str, int] = {}
    for line, cells in rows:
        if not any(cells):
            continue
        if len(cells) != len(columns):
            problems.append(f"line {line}: {len(cells)} cells under {len(columns)} columns")
            continue
        row = dict(zip(columns, cells, strict=True))
        problems += [f"line {line}: {name} is empty" for name in required if not row[name]]
        address, name = row.pop("email"), row.pop("name", "")
        try:
            recipient = Recipient(address, name, row)
        except RecipientError as exc:
            problems.append(f"line {line}: {exc}")
            continue
        if recipient.key in first_line:
            problems.append(f"line {line}: {address} is also on line {first_line[recipient.key]}")
        first_line.setdefault(recipient.key, line)
        found.append(recipient)
    if problems:
        raise RecipientError(f"{source} cannot be sent to:\n  " + "\n  ".join(problems))
    return unique_recipients(found)
