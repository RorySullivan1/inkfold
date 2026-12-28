"""
A batch reaches each recipient once, however it is interrupted (roadmap v0.10.0).

``_Mailbox`` stands in for a provider: it keeps every message it accepted, so a
duplicate is counted where a reader would see it and not where the batch records it.
"""

from __future__ import annotations

import ast
import http.client
import http.server
import json
import os
import re
import ssl
import subprocess
import sys
import threading
from collections import Counter
from email.message import EmailMessage
from pathlib import Path

import pytest
import requests

import inkfold.delivery
from inkfold.builder import EmailBuilder, FullWidth, TextBlock
from inkfold.config import config_override
from inkfold.delivery import (
    BatchError,
    Recipient,
    RecipientError,
    Status,
    TransportError,
    build_message,
    dry_run,
    resolve_in_doubt,
    send_batch,
)
from inkfold.delivery.message import to_wire_bytes
from inkfold.delivery.retry import is_refusal
from inkfold.gmail import GmailSessionTransport
from inkfold.gmail import send_message as gmail_send
from inkfold.outlook import GraphApiError, GraphApiTransport
from inkfold.outlook import send_message as outlook_send

READERS = tuple(
    Recipient(f"{name}@example.com", name.title(), {"client": f"{name.title()} Capital"})
    for name in ("ann", "bob", "cat", "dan", "eve")
)
ISSUE = "rates-2026-W52"


@pytest.fixture
def message_for(valid_metadata):
    def build(reader: Recipient):
        copy = TextBlock(f"<p>For {reader['client']}</p>")
        email = EmailBuilder().metadata(valid_metadata).section(FullWidth(copy)).build()
        return build_message(email, sender="desk@example.com", to=reader.to)

    return build


class _Mailbox:
    """Accepts each message, unless ``faults`` holds an error for that send's number."""

    def __init__(self, faults: dict[int, BaseException] | None = None, *, accept=()) -> None:
        self.accepted: list[str] = []
        self.calls = 0
        self._faults = faults or {}
        self._accept = accept  # the faulty sends the provider took all the same

    def __call__(self, message) -> str:
        self.calls += 1
        fault = self._faults.get(self.calls)
        if fault is None or self.calls in self._accept:
            self.accepted.append(message["To"].addresses[0].addr_spec)
        if fault is not None:
            raise fault
        return f"id-{self.calls}"


class _Time:
    def __init__(self) -> None:
        self.at = 0.0
        self.waits: list[float] = []

    def clock(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.at += seconds


@pytest.fixture
def run(tmp_path, message_for):
    """Runs the one batch against a mailbox, resuming the same journal each time."""

    def go(send, readers=READERS, build=message_for, time=None, **kwargs):
        time = time or _Time()
        return send_batch(
            readers,
            build,
            send=send,
            journal=tmp_path / "batch.jsonl",
            batch_id=kwargs.pop("batch_id", ISSUE),
            sleep=time.sleep,
            clock=time.clock,
            **kwargs,
        )

    return go


def _plain(reader: Recipient) -> EmailMessage:
    """The smallest message a batch takes, for a test that runs hundreds of batches."""
    message = EmailMessage()
    message["To"] = reader.to
    return message


def _statuses(result) -> list[str]:
    return [outcome.status.value for outcome in result.outcomes]


REFUSED = TransportError("bad address", refused=True)
THROTTLED = TransportError("slow down", refused=True, transient=True, retry_after=40.0)
TIMEOUT = TransportError("timed out", transient=True)


class TestDryRun:
    def test_it_writes_one_personalised_eml_each(self, tmp_path, message_for):
        paths = dry_run(READERS, message_for, tmp_path / "out")
        assert sorted((tmp_path / "out").iterdir()) == list(paths)
        assert [p.name for p in paths][:2] == ["001-ann@example.com.eml", "002-bob@example.com.eml"]
        for reader, path in zip(READERS, paths, strict=True):
            assert path.read_bytes().count(reader["client"].encode()) == 2  # text and HTML
            assert reader.to.encode() in path.read_bytes()

    def test_it_writes_the_bytes_the_batch_sends(self, tmp_path, message_for, run):
        sent: list[bytes] = []
        run(lambda message: sent.append(to_wire_bytes(message)))
        written = [p.read_bytes() for p in dry_run(READERS, message_for, tmp_path / "out")]

        def fixed(data: bytes) -> bytes:
            return re.sub(rb"={15}\d+==", b"BOUNDARY", data)

        assert [fixed(d) for d in written] == [fixed(d) for d in sent]

    def test_it_can_be_run_again_but_not_over_another_lists(self, tmp_path, message_for):
        dry_run(READERS, message_for, tmp_path)
        dry_run(READERS, message_for, tmp_path)
        with pytest.raises(BatchError, match="not this list's"):
            dry_run(READERS[:2], message_for, tmp_path)
        assert len(list(tmp_path.glob("*.eml"))) == 5

    def test_a_message_that_cannot_be_built_leaves_nothing(self, tmp_path, message_for):
        readers = (*READERS, Recipient("new@example.com"))
        with pytest.raises(BatchError, match=r"1 message.*\n  new@example.com: .*'client'"):
            dry_run(readers, message_for, tmp_path / "out")
        assert not (tmp_path / "out").exists()

    def test_an_address_cannot_name_a_file_elsewhere(self, tmp_path, message_for):
        reader = Recipient("a/b!c@example.com", fields={"client": "x"})
        (path,) = dry_run([reader], message_for, tmp_path)
        assert path == tmp_path / "001-a_b_c@example.com.eml" and path.exists()


class TestABatch:
    def test_each_recipient_is_sent_their_own(self, run):
        mailbox = _Mailbox()
        result = run(mailbox)
        assert mailbox.accepted == [r.address for r in READERS]
        assert result.complete and not result.stopped
        assert result.outcomes[1].message_id == "id-2"

    def test_running_it_again_sends_nothing(self, run):
        run(_Mailbox())
        again = _Mailbox()
        result = run(again)
        assert again.calls == 0 and result.complete
        assert set(_statuses(result)) == {"already sent"}
        assert result.outcomes[1].message_id == "id-2"

    def test_a_name_added_to_the_list_is_the_only_one_sent_to(self, run):
        run(_Mailbox(), READERS[:3])
        later = _Mailbox()
        run(later, [Recipient("ANN@example.com", fields={"client": "x"}), *READERS[1:4]])
        assert later.accepted == ["dan@example.com"]

    def test_one_bad_message_stops_the_batch_before_the_first_send(self, run):
        mailbox = _Mailbox()
        with pytest.raises(BatchError, match="new@example.com"):
            run(mailbox, (*READERS, Recipient("new@example.com")))
        assert mailbox.calls == 0

    @pytest.mark.parametrize("extra", [{"cc": "boss@example.com"}, {"to": "bob@example.com"}])
    def test_a_message_goes_to_its_own_recipient_alone(self, run, valid_metadata, extra):
        email = EmailBuilder().metadata(valid_metadata).section(FullWidth(TextBlock("Hi"))).build()

        def leaky(reader):
            return build_message(email, **{"sender": "d@example.com", "to": reader.to, **extra})

        mailbox = _Mailbox()
        with pytest.raises(BatchError, match="its own recipient alone"):
            run(mailbox, READERS[:1], leaky)
        assert mailbox.calls == 0

    def test_a_list_must_have_somebody_and_nobody_twice(self, run):
        with pytest.raises(RecipientError, match="empty"):
            run(_Mailbox(), ())
        with pytest.raises(RecipientError, match="more than once: ANN@example.com"):
            run(_Mailbox(), (*READERS, Recipient("ANN@example.com")))


class TestPace:
    def test_messages_are_spaced_at_the_configured_rate(self, run):
        time = _Time()
        run(_Mailbox(), time=time)
        assert time.waits == [2.0] * 4  # the default, 30 a minute
        assert time.at == 8.0

    def test_time_spent_sending_counts(self, run, tmp_path):
        time = _Time()

        def slow(message):
            time.at += 5

        with config_override(batch_messages_per_minute=6):
            run(slow, time=time)
        assert time.waits == [5.0] * 4

    def test_a_throttle_is_waited_out_and_sent_once(self, run):
        time, mailbox = _Time(), _Mailbox({2: THROTTLED})
        assert run(mailbox, time=time).complete
        assert 40.0 in time.waits
        assert Counter(mailbox.accepted) == Counter(r.address for r in READERS)


class TestResuming:
    @pytest.mark.parametrize("taken", [True, False], ids=["accepted", "lost"])
    @pytest.mark.parametrize("at", [1, 3, 5])
    def test_an_interrupted_batch_never_sends_twice(self, run, at, taken):
        # The process dies inside a send, before or after the provider took the message.
        first = _Mailbox({at: KeyboardInterrupt()}, accept={at} if taken else ())
        with pytest.raises(KeyboardInterrupt):
            run(first)
        second = _Mailbox()
        result = run(second)
        counts = Counter(first.accepted + second.accepted)
        assert max(counts.values()) == 1
        struck = READERS[at - 1].address
        assert set(counts) | {struck} == {r.address for r in READERS}
        assert [o.recipient.address for o in result.with_status(Status.IN_DOUBT)] == [struck]
        assert not result.complete

    def test_a_killed_process_resumes_from_what_reached_the_disk(self, run, tmp_path):
        # A real death: no exception handler, no close, no flush at exit.
        script = f"""
import os
from inkfold.builder import EmailBuilder, FullWidth, TextBlock
from inkfold.delivery import Recipient, build_message, send_batch
def message_for(r):
    facts = dict(email_subject="s", firm_name="f", campaign_name="c", preheader_text="p")
    email = EmailBuilder().metadata(facts).section(FullWidth(TextBlock("Hi"))).build()
    return build_message(email, sender="d@example.com", to=r.to)
sent = []
def send(message):
    sent.append(message)
    if len(sent) == 3:
        os._exit(9)
send_batch([Recipient(a) for a in {[r.address for r in READERS]!r}], message_for, send=send,
           journal={str(tmp_path / "batch.jsonl")!r}, batch_id={ISSUE!r}, sleep=lambda s: None)
"""
        assert subprocess.run([sys.executable, "-c", script]).returncode == 9
        mailbox = _Mailbox()
        result = run(mailbox)
        assert mailbox.accepted == ["dan@example.com", "eve@example.com"]
        assert _statuses(result) == ["already sent"] * 2 + ["in doubt"] + ["sent"] * 2

    def test_an_unanswered_send_is_not_repeated_even_in_the_same_run(self, run):
        mailbox = _Mailbox({2: TIMEOUT}, accept={2})
        result = run(mailbox)
        assert Counter(mailbox.accepted) == Counter(r.address for r in READERS)
        assert _statuses(result)[1] == "in doubt"
        assert result.outcomes[1].detail == "timed out"

    def test_a_refusal_is_sent_on_the_next_run(self, run):
        assert _statuses(run(_Mailbox({2: REFUSED})))[1] == "refused"
        second = _Mailbox()
        assert run(second).complete
        assert second.accepted == ["bob@example.com"]

    def test_an_interrupted_wait_after_a_refusal_is_not_in_doubt(self, run):
        time = _Time()

        def interrupted(seconds):
            if seconds == 40.0:
                raise KeyboardInterrupt

        time.sleep = interrupted  # type: ignore[method-assign]
        with pytest.raises(KeyboardInterrupt):
            run(_Mailbox({1: THROTTLED}), time=time)
        assert run(_Mailbox()).complete

    def test_an_error_send_did_not_mean_to_raise_is_not_hidden(self, run):
        with pytest.raises(ZeroDivisionError):
            run(_Mailbox({2: ZeroDivisionError()}))
        assert _statuses(run(_Mailbox()))[1] == "in doubt"


class TestInDoubt:
    @pytest.fixture
    def journal(self, run, tmp_path):
        run(_Mailbox({2: TIMEOUT, 4: TIMEOUT}))
        return tmp_path / "batch.jsonl"

    def test_each_answer_is_acted_on_once(self, run, journal):
        resolve_in_doubt(
            journal, ISSUE, received=["Bob@example.com"], not_received=["dan@example.com"]
        )
        mailbox = _Mailbox({1: TIMEOUT}, accept={1})
        run(mailbox)
        assert mailbox.accepted == ["dan@example.com"]
        # A second doubt about the same address needs a second answer.
        third = _Mailbox()
        assert _statuses(run(third))[1:4:2] == ["already sent", "in doubt"]
        assert third.calls == 0

    def test_only_an_address_in_doubt_can_be_answered_for(self, journal):
        before = journal.read_bytes()
        with pytest.raises(BatchError, match="not in doubt.*ann@example.com"):
            resolve_in_doubt(journal, ISSUE, not_received=["bob@example.com", "ann@example.com"])
        with pytest.raises(BatchError, match="twice"):
            resolve_in_doubt(
                journal, ISSUE, received=["bob@example.com"], not_received=["bob@example.com"]
            )
        assert journal.read_bytes() == before

    def test_a_mistyped_journal_is_not_created(self, tmp_path):
        with pytest.raises(BatchError, match="no journal"):
            resolve_in_doubt(tmp_path / "typo.jsonl", ISSUE, received=["a@example.com"])
        assert not (tmp_path / "typo.jsonl").exists()


class TestStopping:
    def test_failures_in_a_row_stop_it_and_leave_the_rest(self, run):
        mailbox = _Mailbox({2: REFUSED, 3: REFUSED, 4: REFUSED})
        result = run(mailbox)
        assert mailbox.calls == 4
        assert _statuses(result) == ["sent", *["refused"] * 3, "not tried"]
        assert result.stopped == "3 recipients in a row failed, the last with: bad address"

    def test_a_success_between_failures_starts_the_count_again(self, run):
        result = run(_Mailbox({1: REFUSED, 2: REFUSED, 4: REFUSED, 5: REFUSED}))
        assert not result.stopped

    def test_addresses_always_refused_do_not_block_the_untried(self, run):
        run(_Mailbox({1: REFUSED, 2: REFUSED, 3: REFUSED}))
        second = _Mailbox()
        run(second)
        assert second.accepted[:2] == ["dan@example.com", "eve@example.com"]


class TestTheJournal:
    def test_its_format(self, run, tmp_path):
        run(_Mailbox({1: REFUSED}), READERS[:2])
        lines = [
            json.loads(x)
            for x in (tmp_path / "batch.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        assert lines[0] == {"inkfold_journal": 1, "batch": ISSUE}
        assert [(x["to"], x["event"]) for x in lines[1:]] == [
            ("ann@example.com", "attempt"),
            ("ann@example.com", "refused"),
            ("bob@example.com", "attempt"),
            ("bob@example.com", "sent"),
        ]
        assert lines[2]["detail"] == "bad address" and lines[4]["id"] == "id-2"
        assert lines[1]["at"].endswith("+00:00")

    def test_the_attempt_is_on_disk_before_the_message_goes(self, run, tmp_path, monkeypatch):
        # A power cut keeps only what was synced, which killing the process cannot show.
        path, synced = tmp_path / "batch.jsonl", []
        real = os.fsync

        def fsync(descriptor):
            real(descriptor)
            synced.append(path.read_bytes())

        monkeypatch.setattr("inkfold.delivery.journal.os.fsync", fsync)

        def send(message):
            last = json.loads(synced[-1].splitlines()[-1])
            assert (last["to"], last["event"]) == (message["To"].addresses[0].addr_spec, "attempt")

        assert run(send, READERS[:2]).complete

    def test_another_issues_journal_is_refused(self, run):
        run(_Mailbox())
        with pytest.raises(BatchError, match="belongs to batch 'rates-2026-W52'"):
            run(_Mailbox(), batch_id="rates-2026-W53")

    def test_two_runs_at_once_cannot_both_send(self, run):
        inner = _Mailbox()

        def send(message):
            with pytest.raises(BatchError, match="in use"):
                run(inner)

        assert run(send, READERS[:1]).complete
        assert inner.calls == 0

    def test_a_torn_last_line_never_causes_a_second_send(self, run, tmp_path):
        # Cut the finished journal at every byte: whatever survives, a reader whose
        # attempt reached the disk is not sent to again.
        path = tmp_path / "batch.jsonl"
        run(_Mailbox(), READERS[:2])
        whole = path.read_bytes()
        for cut in range(len(whole)):
            path.write_bytes(whole[:cut])
            attempted = {
                item["to"]
                for item in map(json.loads, whole[:cut].split(b"\n")[:-1])
                if item.get("event") == "attempt"
            }
            mailbox = _Mailbox()
            run(mailbox, READERS[:2], _plain)
            assert set(mailbox.accepted) == {r.address for r in READERS[:2]} - attempted

    def test_a_damaged_line_is_an_error_and_not_a_guess(self, run, tmp_path):
        run(_Mailbox())
        path = tmp_path / "batch.jsonl"
        lines = path.read_bytes().split(b"\n")
        lines[3] = lines[3][:20]
        path.write_bytes(b"\n".join(lines))
        with pytest.raises(BatchError, match="line 4 is damaged"):
            run(_Mailbox())

    @pytest.mark.parametrize("content", [b"email\nann@example.com\n", b"notes"])
    def test_a_file_that_is_no_journal_is_left_alone(self, run, tmp_path, content):
        path = tmp_path / "batch.jsonl"
        path.write_bytes(content)
        with pytest.raises(BatchError, match="not a batch journal"):
            run(_Mailbox())
        assert path.read_bytes() == content


class _Transport:
    """Either adapter's transport, raising ``error`` on the first call only."""

    def __init__(self, error: BaseException) -> None:
        self.error: BaseException | None = error
        self.calls = 0

    def send_raw(self, raw, *, user_id="me"):
        self.calls += 1
        if self.error is not None:
            error, self.error = self.error, None
            raise error
        return {"id": "gmail-1"}

    send_mime = send_raw


@pytest.mark.parametrize("adapter", [gmail_send, outlook_send], ids=["gmail", "outlook"])
class TestThroughTheAdapters:
    def _send(self, run, adapter, error):
        transport = _Transport(error)
        result = run(lambda m: adapter(m, transport=transport), READERS[:1])
        return result.outcomes[0].status, transport.calls

    @pytest.mark.parametrize(
        "error", [TimeoutError("read"), ConnectionResetError(), GraphApiError(502, "gateway")]
    )
    def test_a_lost_answer_is_in_doubt_after_one_call(self, run, adapter, error):
        # Alone, either adapter's own ladder would have sent this three times.
        assert self._send(run, adapter, error) == (Status.IN_DOUBT, 1)

    @pytest.mark.parametrize(
        "error", [GraphApiError(429, "slow", retry_after=1), ConnectionRefusedError()]
    )
    def test_a_passing_refusal_is_tried_again(self, run, adapter, error):
        assert self._send(run, adapter, error) == (Status.SENT, 2)

    def test_a_lasting_refusal_is_not(self, run, adapter):
        assert self._send(run, adapter, GraphApiError(400, "bad")) == (Status.REFUSED, 1)


def _wrapped(outer: type[Exception], *inner: BaseException) -> BaseException:
    """``outer`` around ``inner``, innermost last, as requests raises urllib3's failures."""
    link: BaseException | None = None
    for error in reversed(inner):
        error.__cause__ = link
        link = error
    return outer(link)


class TestWhatProvesNothingWasSent:
    @pytest.mark.parametrize(
        "error",
        [
            ssl.SSLCertVerificationError("self-signed"),
            _wrapped(
                requests.exceptions.SSLError,
                Exception("MaxRetryError"),
                ssl.SSLCertVerificationError("self-signed"),
            ),
            requests.exceptions.ConnectTimeout("connect"),
            requests.exceptions.MissingSchema("no scheme"),
        ],
    )
    def test_a_connection_never_made(self, error):
        assert is_refusal(error, None)

    @pytest.mark.parametrize(
        "error",
        [
            ssl.SSLError("bad record mac"),
            _wrapped(requests.exceptions.SSLError, ssl.SSLError("bad record mac")),
            requests.exceptions.ReadTimeout("read"),
            requests.exceptions.ConnectionError(ConnectionResetError()),
        ],
    )
    def test_not_an_answer_that_was_lost(self, error):
        assert not is_refusal(error, None)

    def test_not_a_reconnection_that_failed_after_the_message_went(self):
        # httplib2 posts, sees the server hang up, and is refused when it reconnects.
        with pytest.raises(ConnectionRefusedError) as raised:
            try:
                raise http.client.RemoteDisconnected
            except http.client.RemoteDisconnected:
                raise ConnectionRefusedError  # noqa: B904 — the implicit context is the point
        assert not is_refusal(raised.value, None)


class _Server:
    """A real socket that reads each POST whole, then answers with ``reply`` or hangs up."""

    def __init__(self, reply: bytes) -> None:
        self.reply = reply
        self.paths: list[str] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - the stdlib's spelling
                self.rfile.read(int(self.headers["Content-Length"]))
                outer.paths.append(self.path)
                self.wfile.write(outer.reply)
                self.close_connection = True

            def log_message(self, *args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self):
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def session():
    with requests.Session() as opened:
        opened.trust_env = False  # no proxy between the test and its own server
        yield opened


ANSWERED = b'HTTP/1.1 200 OK\r\nContent-Length: 14\r\n\r\n{"id": "real"}'


class TestOverARealSocket:
    def test_a_server_that_hangs_up_was_posted_to_once(self, run, session):
        with _Server(b"") as server:
            transports = {
                gmail_send: GmailSessionTransport(session, base_url=server.url),
                outlook_send: GraphApiTransport(session, base_url=server.url),
            }
            for n, (adapter, transport) in enumerate(transports.items()):
                reader = Recipient(f"r{n}@example.com", fields={"client": "x"})
                result = run(lambda m, a=adapter, t=transport: a(m, transport=t), [reader])
                assert result.outcomes[0].status is Status.IN_DOUBT
        assert server.paths == ["/users/me/messages/send", "/me/sendMail"]

    def test_gmails_answer_is_read(self, run, session):
        with _Server(ANSWERED) as server:
            transport = GmailSessionTransport(session, base_url=server.url)
            result = run(lambda m: gmail_send(m, transport=transport), READERS[:1])
        assert result.outcomes[0].message_id == "real"

    def test_gmails_refusal_and_a_server_that_is_not_there(self, run, session):
        limited = b'{"error": {"errors": [{"reason": "dailyLimitExceeded"}]}}'
        head = b"HTTP/1.1 403 Forbidden\r\nContent-Length: %d\r\n\r\n" % len(limited)
        with _Server(head + limited) as server:
            transport = GmailSessionTransport(session, base_url=server.url)
            with pytest.raises(TransportError, match="403") as raised:
                gmail_send(_plain(READERS[0]), transport=transport)
        assert raised.value.refused
        result = run(lambda m: gmail_send(m, transport=transport), READERS[:1])
        assert result.outcomes[0].status is Status.REFUSED  # the port is closed now


def test_a_graph_503_is_a_refusal_only_with_a_retry_after(run):
    for hint, status in ((5.0, Status.SENT), (None, Status.IN_DOUBT)):
        transport = _Transport(GraphApiError(503, "busy", retry_after=hint))
        reader = Recipient(f"r{hint}@example.com", fields={"client": "x"})
        result = run(lambda m, t=transport: outlook_send(m, transport=t), [reader])
        assert result.outcomes[0].status is status


def test_delivery_imports_no_transport():
    """The batch takes the caller's ``send``: no network module, no adapter, no login."""
    allowed = {"inkfold", "msvcrt", "fcntl"}
    refused = {"socket", "smtplib", "ssl", "http", "urllib", "requests", "httpx", "asyncio"}
    for path in Path(inkfold.delivery.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and not node.level:
                names = [node.module or ""]
            for name in names:
                top = name.split(".")[0]
                assert top not in refused, f"{path.name} imports {name}"
                assert top in allowed or top in sys.stdlib_module_names, f"{path.name}: {name}"
                assert not name.startswith(("inkfold.gmail", "inkfold.outlook")), path.name
