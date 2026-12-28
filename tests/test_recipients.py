"""A recipient list is checked whole, before any message is built from it (roadmap v0.10.0)."""

from __future__ import annotations

import pytest

from inkfold.builder import EmailBuilder, FullWidth, TextBlock
from inkfold.delivery import Recipient, RecipientError, build_message, load_recipients


def _csv(tmp_path, text: str, encoding: str = "utf-8"):
    path = tmp_path / "readers.csv"
    path.write_bytes(text.encode(encoding))
    return path


class TestRecipient:
    @pytest.mark.parametrize(
        "address",
        ["", "foo", "@x.com", "a@", "a b@x.com", "<a@x.com>", "a@x.com, b@x.com", "é@x.com"],
    )
    def test_an_address_that_cannot_be_sent_to_is_refused(self, address):
        with pytest.raises(RecipientError):
            Recipient(address)

    @pytest.mark.parametrize("args", [("a@x.com\nBcc: q@x.com",), ("a@x.com", "A\r\nBcc: q@x.com")])
    def test_a_line_break_cannot_forge_a_header(self, args):
        with pytest.raises(RecipientError):
            Recipient(*args)

    @pytest.mark.parametrize("name", ["Jones, Ann", 'Ann "AJ" Jones', "Zoë Müller", ""])
    def test_a_name_survives_into_the_message(self, valid_metadata, name):
        email = EmailBuilder().metadata(valid_metadata).section(FullWidth(TextBlock("Hi"))).build()
        message = build_message(email, sender="d@x.com", to=Recipient("ann@x.com", name).to)
        (address,) = message["To"].addresses
        assert (address.display_name, address.addr_spec) == (name, "ann@x.com")

    def test_a_missing_field_is_named_with_the_ones_held(self):
        with pytest.raises(RecipientError, match="'client'.*desk"):
            Recipient("a@x.com", fields={"desk": "Rates"})["client"]

    def test_its_fields_cannot_change_under_a_batch(self):
        given = {"desk": "Rates"}
        recipient = Recipient("a@x.com", fields=given)
        given["desk"] = "FX"
        assert recipient["desk"] == "Rates"
        with pytest.raises(TypeError):
            recipient.fields["desk"] = "FX"  # type: ignore[index]


class TestLoadRecipients:
    def test_every_other_column_is_a_field(self, tmp_path):
        path = _csv(tmp_path, 'Email,Name,client\r\nann@x.com,"Jones, Ann",Acme\r\n\r\n,,\r\n')
        (ann,) = load_recipients(path, required=("client",))
        assert (ann.address, ann.name, dict(ann.fields)) == (
            "ann@x.com",
            "Jones, Ann",
            {"client": "Acme"},
        )

    def test_excels_byte_order_mark_is_read_past(self, tmp_path):
        path = _csv(tmp_path, "email\na@x.com\n", encoding="utf-8-sig")
        assert load_recipients(path)[0].address == "a@x.com"

    def test_every_bad_line_is_named_at_once(self, tmp_path):
        path = _csv(
            tmp_path, "email,client\na@x.com,Acme\nnope,Acme\nb@x.com,\nA@X.com,Beta\nc@x.com\n"
        )
        with pytest.raises(RecipientError) as raised:
            load_recipients(path, required=("client",))
        told = str(raised.value)
        assert "line 3: 'nope'" in told
        assert "line 4: client is empty" in told
        assert "line 5: A@X.com is also on line 2" in told
        assert "line 6: 1 cells under 2 columns" in told

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ("", "'email' column"),
            ("address\na@x.com\n", "'email' column"),
            ("email,,x\na@x.com,1,2\n", "unnamed or repeated"),
            ("email,EMAIL\na@x.com,b@x.com\n", "unnamed or repeated"),
            ("email\na@x.com\n", "no column for: client"),
            ("email,client\n", "empty"),
        ],
    )
    def test_a_file_of_the_wrong_shape_says_so(self, tmp_path, text, reason):
        with pytest.raises(RecipientError, match=reason):
            load_recipients(_csv(tmp_path, text), required=("client",))

    def test_an_unreadable_file_is_a_recipient_error(self, tmp_path):
        with pytest.raises(RecipientError, match="cannot read"):
            load_recipients(tmp_path / "absent.csv")
        with pytest.raises(RecipientError, match="UTF-8"):
            load_recipients(_csv(tmp_path, "email,name\na@x.com,Zoë\n", encoding="latin-1"))
