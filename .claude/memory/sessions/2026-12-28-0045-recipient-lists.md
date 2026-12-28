# 2026-12-28 00:45 · recipient-lists

**Goal:** Build v0.10.0: recipient lists, a dry run, and a batch that resumes

## What happened
- `inkfold.delivery` gained `load_recipients`, `dry_run`, `send_batch` and `resolve_in_doubt`; the
  reasoning is in `delivery.md`, *A batch*.
- `TransportError` now says whether the message was certainly refused; both adapters set it.
- The journal is the raw material for v0.11.0's "who it went to and when".

## Open threads
- Never run against a live mailbox, and the Windows file lock has not run on Windows.
