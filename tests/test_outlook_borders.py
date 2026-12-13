"""
#494: a bordered block keeps every edge in classic Outlook, and nothing else changes.

Rendered in classic Outlook 16.0.0.20527, Word drew a filled cell, the block in it, and
then the cell's fill again around the block, over the block's outer border: a callout, a
KPI strip, a contact card, a fact list and a byline rule lost an edge. Each now sits in an
Outlook-only table with an empty pixel-tall row above and below it
(``common/mso-guard.html``). The render is the verdict; these hold the markup to it.
"""

from __future__ import annotations

import re

import pytest

from inkfold.builder import (
    AuthorBlock,
    Callout,
    CardGroup,
    ContactBlock,
    Email,
    FactList,
    FullWidth,
    TextBlock,
)
from inkfold.builder.models import Card
from inkfold.document import PagedDocument
from qa.fixtures import all_fixtures

GUARD_OPEN = (
    '<!--[if mso]><table role="presentation" width="100%" border="0" cellpadding="0" '
    'cellspacing="0"><tr><td height="1" style="font-size:0; line-height:0;">&nbsp;</td></tr>'
    "<tr><td><![endif]-->"
)
GUARD_CLOSE = (
    '<!--[if mso]></td></tr><tr><td height="1" style="font-size:0; line-height:0;">&nbsp;'
    "</td></tr></table><![endif]-->"
)

#: Each guarded block, and the opening of the bordered table the guard must hold.
BLOCKS = {
    "callout": (
        lambda: Callout(TextBlock("<p>Boxed.</p>"), label="Note"),
        '<table class="callout"',
    ),
    "kpi strip": (
        lambda: CardGroup([Card("Yield", "4.1%"), Card("Duration", "6.2y")]),
        '<table role="presentation" border="0" cellpadding="0" cellspacing="0" width="100%" '
        'style="border-collapse: collapse; border: 1px solid',
    ),
    "vertical cards": (
        lambda: CardGroup([Card("Yield", "4.1%")], orientation="vertical"),
        '<table role="presentation" border="0" cellpadding="0" cellspacing="0" width="100%" '
        'style="border-collapse: collapse; border: 1px solid',
    ),
    "contact card": (
        lambda: ContactBlock(heading="Questions?", cta_url="mailto:desk@example.com"),
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"',
    ),
    "byline": (
        lambda: AuthorBlock(name="A. Analyst", job_title="Strategist"),
        '<table role="presentation" border="0" cellpadding="0" cellspacing="0" width="100%" '
        'style="border-collapse: collapse; border-top:',
    ),
    "fact list": (lambda: FactList({"ISIN": "GB00B1YW4409"}), '<table class="fact-list"'),
}

FACTS = {"email_subject": "Subject", "firm_name": "Acme Research", "campaign_name": "c"}


def _render(document, block) -> str:
    document.add_section(FullWidth(content=block))
    return document.render()


def _email(block) -> str:
    return _render(Email(FACTS), block)


def _strip_mso(html: str) -> str:
    return re.sub(r"<!--\[if mso\]>.*?<!\[endif\]-->", "", html, flags=re.S)


@pytest.mark.parametrize("name", sorted(BLOCKS))
class TestEachBlockIsGuarded:
    def test_the_guard_holds_the_bordered_table(self, name):
        build, opening = BLOCKS[name]
        html = _email(build())
        assert GUARD_OPEN + opening in html, f"the {name}'s table is not guarded"
        start = html.index(GUARD_OPEN + opening)
        assert GUARD_CLOSE in html[start:], f"the {name}'s guard is never closed"

    def test_every_other_client_reads_the_block_unchanged(self, name):
        """With Outlook's comments stripped, no byte of the guard is left in the markup."""
        build, opening = BLOCKS[name]
        html = _strip_mso(_email(build()))
        assert opening in html
        assert "&nbsp;</td></tr><tr><td>" not in html

    def test_paper_carries_no_guard(self, name):
        build, _ = BLOCKS[name]
        paper = {key: value for key, value in FACTS.items() if key != "email_subject"}
        html = _render(PagedDocument(paper), build())
        assert "<!--[if mso]><table" not in html


class TestTheGuard:
    def test_it_has_no_fill_of_its_own(self):
        """A fill on the guard would be repainted over the border exactly as the cell's was."""
        for part in (GUARD_OPEN, GUARD_CLOSE):
            assert "bgcolor" not in part and "background" not in part

    def test_each_border_falls_on_an_empty_row(self):
        assert GUARD_OPEN.count('<td height="1"') == 1 and GUARD_CLOSE.count('<td height="1"') == 1

    def test_opens_and_closes_pair_up_in_every_gallery_email(self):
        for name, build in all_fixtures().items():
            html = build().render()
            assert html.count(GUARD_OPEN) == html.count(GUARD_CLOSE), name

    def test_the_gallery_guards_every_block_the_render_showed_losing_an_edge(self):
        """The fixtures #494's render named, each now carrying at least one guard."""
        for name in (
            "organised_layout",
            "brief_layout",
            "surfaced_layout",
            "product_brief_layout",
            "minimal_banner",
            "kitchen_sink",
            "house_announcement",
        ):
            assert GUARD_OPEN in all_fixtures()[name]().render(), name
