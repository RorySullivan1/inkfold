"""
Transport-neutral MIME assembly: the builder's output, as a sendable message.

The builder *declares* a CID embed; this package *performs* it. Attaching a
MIME part is a transport act, so ``inkfold.builder`` emits HTML plus a manifest
and this package consumes both::

    message = build_message(email, subject=..., sender=..., to=[...])
    save_eml(message, "output/weekly-wrap.eml")   # dry run, no transport

:func:`~inkfold.delivery.message.build_message` is pure — no credentials, no
network, no clock — so it is testable on its own. Sending belongs to the
adapters (``inkfold.gmail``, ``inkfold.outlook``) that consume this message.
:func:`~inkfold.delivery.batch.send_batch` calls one for a list of recipients.
"""

from .batch import BatchResult, Outcome, Status, dry_run, resolve_in_doubt, send_batch
from .exceptions import BatchError, DeliveryError, MessageError, RecipientError, TransportError
from .message import (
    Attachment,
    RenderableEmail,
    build_message,
    collect_cid_references,
    save_eml,
)
from .recipients import Recipient, load_recipients

__all__ = [
    "Attachment",
    "BatchError",
    "BatchResult",
    "DeliveryError",
    "MessageError",
    "Outcome",
    "Recipient",
    "RecipientError",
    "RenderableEmail",
    "Status",
    "TransportError",
    "build_message",
    "collect_cid_references",
    "dry_run",
    "load_recipients",
    "resolve_in_doubt",
    "save_eml",
    "send_batch",
]
