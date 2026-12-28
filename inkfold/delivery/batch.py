"""
One message each to a list of recipients: rehearsed, paced, and resumable.

    def message_for(reader):
        return build_message(note_for(reader["client"]), sender=DESK, to=reader.to)

    dry_run(readers, message_for, "output/rehearsal")
    send_batch(readers, message_for, send=send, journal="output/w44.jsonl", batch_id="2026-W44")

Transport-neutral, like the rest of the package: ``send`` is the caller's, usually an
adapter's ``send_message`` with its transport bound. `.claude/rules/delivery.md` has
what a resumed batch promises, and why an unanswered send is never repeated.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import getaddresses
from enum import StrEnum
from pathlib import Path

from inkfold.builder.exceptions import EmailBuilderError
from inkfold.config import config_override, get_config

from .exceptions import BatchError, DeliveryError, TransportError
from .journal import ATTEMPT, REFUSED, SENT, Journal, utc_now
from .message import save_eml
from .recipients import Recipient, unique_recipients
from .retry import retry_with_backoff

__all__ = ["BatchResult", "Outcome", "Status", "dry_run", "resolve_in_doubt", "send_batch"]

#: Builds one recipient's message. It is called more than once, so it only builds.
MessageFor = Callable[[Recipient], EmailMessage]


class Status(StrEnum):
    """Where one recipient stands when a batch returns."""

    SENT = "sent"
    ALREADY_SENT = "already sent"
    REFUSED = "refused"
    IN_DOUBT = "in doubt"
    NOT_TRIED = "not tried"


@dataclass(frozen=True)
class Outcome:
    """One recipient's result; ``detail`` says why when it was not sent."""

    recipient: Recipient
    status: Status
    detail: str = ""
    message_id: str = ""


@dataclass(frozen=True)
class BatchResult:
    """
    What a batch did, one outcome per recipient in the list's order.

    ``stopped`` says why the batch gave up early, and is empty when it did not.
    Run the same call again to resume: refused and untried recipients are sent
    to, sent ones are skipped, and those in doubt wait for ``resolve_in_doubt``.
    """

    outcomes: tuple[Outcome, ...]
    stopped: str = ""

    @property
    def complete(self) -> bool:
        """Whether every recipient has been sent their message, now or earlier."""
        return all(o.status in (Status.SENT, Status.ALREADY_SENT) for o in self.outcomes)

    def with_status(self, status: Status) -> tuple[Outcome, ...]:
        """The outcomes that have ``status``."""
        return tuple(o for o in self.outcomes if o.status is status)


def dry_run(
    recipients: Iterable[Recipient], message_for: MessageFor, folder: str | Path
) -> tuple[Path, ...]:
    """
    Write each recipient's message to ``folder`` as a numbered ``.eml``, sending nothing.

    Every message is built before the first is written, so one that fails leaves
    no half-written rehearsal. Nothing is deleted from ``folder``.

    Raises:
        RecipientError: For an empty list, or an address in it twice.
        BatchError: Naming every message that could not be built, or ``.eml`` files
            already in ``folder`` that this run would leave beside its own.
    """
    listed = unique_recipients(recipients)
    _build_all(listed, message_for)
    target = Path(folder)
    width = max(3, len(str(len(listed))))
    paths = [
        target / f"{number:0{width}}-{_file_name(recipient.address)}.eml"
        for number, recipient in enumerate(listed, start=1)
    ]
    strays = sorted({path.name for path in target.glob("*.eml")} - {path.name for path in paths})
    if strays:
        raise BatchError(
            f"{target} holds {len(strays)} .eml file(s) that are not this list's, such as "
            f"{strays[0]}; clear them or choose another folder."
        )
    return tuple(
        save_eml(_built(recipient, message_for), path)
        for recipient, path in zip(listed, paths, strict=True)
    )


def send_batch(
    recipients: Iterable[Recipient],
    message_for: MessageFor,
    *,
    send: Callable[[EmailMessage], object],
    journal: str | Path,
    batch_id: str,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    now: Callable[[], datetime] = utc_now,
) -> BatchResult:
    """
    Send each recipient their own message, once, however often the batch is run.

    ``send`` transmits one message and raises ``TransportError`` when it cannot; a
    string it returns is kept as the message id. ``batch_id`` names the issue, and
    ``journal`` is the file a later call with the same id resumes from. The pace and
    the failures allowed in a row are ``Config``'s ``batch_*`` fields.

    Raises:
        BatchError: Before anything is sent: a message that cannot be built, or a
            journal that is another batch's, damaged or in use.
        RecipientError: For an empty list, or an address in it twice.
        Exception: Whatever else ``send`` raises, that recipient left in doubt.
    """
    listed = unique_recipients(recipients)
    if not batch_id.strip():
        raise BatchError("batch_id is required: name the issue, such as 'rates-weekly-2026-W44'.")
    with Journal(journal, batch_id, now) as record:
        before = dict(record.entries)
        waiting = [r for r in listed if _may_send(record, r)]
        # The untried go first: a few addresses that are always refused would
        # otherwise stop every resumed run before it reached anyone new.
        waiting.sort(key=lambda recipient: recipient.key in before)
        _build_all(waiting, message_for)
        deliver = _Delivery(send, record, sleep, clock)
        stopped = ""
        in_a_row = 0
        limit = get_config().batch_max_consecutive_failures
        for position, recipient in enumerate(waiting, start=1):
            in_a_row = 0 if deliver(recipient, _built(recipient, message_for)) else in_a_row + 1
            if in_a_row >= limit and position < len(waiting):
                detail = record.entries[recipient.key].detail
                stopped = f"{in_a_row} recipients in a row failed, the last with: {detail}"
                break
        tried = deliver.tried
        return BatchResult(tuple(_outcome(r, record, tried) for r in listed), stopped)


def resolve_in_doubt(
    journal: str | Path,
    batch_id: str,
    *,
    received: Collection[str] = (),
    not_received: Collection[str] = (),
    now: Callable[[], datetime] = utc_now,
) -> None:
    """
    Record what you found out about recipients in doubt, from Sent Items or by asking.

    One in ``received`` counts as sent, and one in ``not_received`` is sent to by the
    next ``send_batch``. Each answer settles one doubt, so it is a call and not an
    argument of ``send_batch``, where a repeated run would apply it to a later doubt.

    Raises:
        BatchError: For an address that is not in doubt, before any is recorded.
    """
    answers = [(a.strip().lower(), SENT) for a in received]
    answers += [(a.strip().lower(), REFUSED) for a in not_received]
    if not Path(journal).is_file():
        raise BatchError(f"there is no journal at {journal}.")
    with Journal(journal, batch_id, now) as record:
        doubtful = {key for key, entry in record.entries.items() if entry.event == ATTEMPT}
        wrong = sorted({key for key, _event in answers} - doubtful)
        if wrong:
            raise BatchError(f"not in doubt in {journal}: {', '.join(wrong)}.")
        if len({key for key, _event in answers}) != len(answers):
            raise BatchError("an address is answered for twice.")
        for key, event in answers:
            record.record(key, event, detail="resolved by hand")


class _Delivery:
    """Hands over one message at a time, at the configured pace, journalling each step."""

    def __init__(
        self,
        send: Callable[[EmailMessage], object],
        record: Journal,
        sleep: Callable[[float], None],
        clock: Callable[[], float],
    ) -> None:
        self.tried: set[str] = set()
        self._send = send
        self._record = record
        self._sleep = sleep
        self._clock = clock
        self._interval = 60 / get_config().batch_messages_per_minute
        self._last: float | None = None

    def __call__(self, recipient: Recipient, message: EmailMessage) -> bool:
        """Whether ``message`` was sent. Only a definite refusal is tried again."""
        self.tried.add(recipient.key)
        try:
            retry_with_backoff(
                lambda: self._attempt(recipient.key, message),
                is_transient=lambda exc: (
                    isinstance(exc, TransportError) and exc.refused and exc.transient
                ),
                delay_hint=lambda exc: getattr(exc, "retry_after", None),
                sleep=self._sleep,
            )
        except TransportError:
            return False
        return True

    def _attempt(self, key: str, message: EmailMessage) -> None:
        self._pace()
        self._record.record(key, ATTEMPT)
        try:
            # One try inside the adapter: its own ladder repeats a timeout, which
            # may already have delivered. The ladder around this repeats refusals.
            with config_override(retry_max_attempts=1):
                returned = self._send(message)
        except TransportError as exc:
            self._record.record(key, REFUSED if exc.refused else ATTEMPT, detail=str(exc))
            raise
        self._record.record(key, SENT, message_id=returned if isinstance(returned, str) else "")

    def _pace(self) -> None:
        if self._last is not None:
            wait = self._last + self._interval - self._clock()
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()


def _may_send(record: Journal, recipient: Recipient) -> bool:
    entry = record.entries.get(recipient.key)
    return entry is None or entry.event == REFUSED


def _outcome(recipient: Recipient, record: Journal, tried: Collection[str]) -> Outcome:
    entry = record.entries.get(recipient.key)
    if entry is None:
        return Outcome(recipient, Status.NOT_TRIED)
    if entry.event == SENT:
        status = Status.SENT if recipient.key in tried else Status.ALREADY_SENT
        return Outcome(recipient, status, message_id=entry.message_id)
    if entry.event == REFUSED:
        return Outcome(recipient, Status.REFUSED, entry.detail)
    detail = entry.detail or "the run ended before the provider answered"
    return Outcome(recipient, Status.IN_DOUBT, detail)


def _built(recipient: Recipient, message_for: MessageFor) -> EmailMessage:
    """The recipient's message, refused unless it goes to them and nobody else."""
    message = message_for(recipient)
    if not isinstance(message, EmailMessage):
        raise BatchError(f"message_for returned {type(message).__name__}, not an EmailMessage.")
    headers = [str(v) for name in ("To", "Cc", "Bcc") for v in message.get_all(name, [])]
    addressed = [address.lower() for _name, address in getaddresses(headers)]
    if addressed != [recipient.key]:
        raise BatchError(
            f"it is addressed to {', '.join(addressed) or 'nobody'}; a batch message goes to "
            "its own recipient alone, with no Cc or Bcc. Pass to=recipient.to."
        )
    return message


def _build_all(recipients: Sequence[Recipient], message_for: MessageFor) -> None:
    """Build every message once and keep none, so a bad one is found before any is sent."""
    problems: list[str] = []
    for recipient in recipients:
        try:
            _built(recipient, message_for)
        except (DeliveryError, EmailBuilderError) as exc:
            problems.append(f"{recipient.address}: {exc}")
    if problems:
        raise BatchError(
            f"{len(problems)} message(s) cannot be built, so nothing was sent:\n  "
            + "\n  ".join(problems)
        )


def _file_name(address: str) -> str:
    """An address as a file name on any system; the number before it keeps it unique."""
    return re.sub(r"[^A-Za-z0-9@._+-]", "_", address)[:100]
