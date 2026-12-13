"""Each shipped theme's type reads at WCAG AA on every ground it is drawn on (#497)."""

from __future__ import annotations

import pytest

from inkfold.builder.filters import contrast_ratio
from inkfold.builder.theming import DEFAULT_THEME, SLATE_THEME, THEMES, Theme

#: WCAG 2 AA for body text, the floor `Config.min_text_contrast` also defaults to.
AA = 4.5

#: The light grounds a theme owns: the body, a highlighted band, a table's alternate row and
#: the wrapper the footer sits on.
LIGHT_GROUNDS = (
    "palette.surface",
    "palette.highlight_tint",
    "palette.row_alt",
    "palette.wrapper_bg",
)

#: The type drawn on those grounds. The accent is type too: links, kickers and the footer's links.
LIGHT_INKS = (
    "text.primary",
    "text.secondary",
    "text.light",
    "text.heading",
    "text.fine_print",
    "palette.accent",
)

#: A figure's tone sits in the body, never on the wrapper.
TONES = ("semantic.positive", "semantic.negative", "semantic.neutral")
BODY_GROUNDS = LIGHT_GROUNDS[:3]

#: The masthead's ladder on its band, and a button's label on its fill.
DARK_PAIRS = (
    ("text.on_dark", "palette.header_bg"),
    ("text.on_dark_secondary", "palette.header_bg"),
    ("text.on_dark_muted", "palette.header_bg"),
    ("text.on_accent", "palette.accent"),
)

PAIRS = (
    [(ink, ground) for ink in LIGHT_INKS for ground in LIGHT_GROUNDS]
    + [(tone, ground) for tone in TONES for ground in BODY_GROUNDS]
    + list(DARK_PAIRS)
)


def _token(theme: Theme, path: str) -> str:
    layer, name = path.split(".")
    return str(getattr(getattr(theme, layer), name))


@pytest.mark.parametrize("preset", sorted(THEMES))
@pytest.mark.parametrize(("ink", "ground"), PAIRS)
def test_every_shipped_pair_reads_at_aa(preset, ink, ground):
    theme = THEMES[preset]
    ratio = contrast_ratio(_token(theme, ink), _token(theme, ground))
    assert ratio >= AA, f"{preset}: {ink} on {ground} reads {ratio:.2f}:1, under {AA}:1"


class TestTheIssuesPairs:
    """The five pairs #497 measured under AA, by name, so a later edit cannot reopen one quietly."""

    @pytest.mark.parametrize("theme", [DEFAULT_THEME, SLATE_THEME], ids=["classic", "slate"])
    @pytest.mark.parametrize(
        ("ink", "ground"),
        [
            ("text.light", "palette.surface"),
            ("text.light", "palette.wrapper_bg"),
            ("text.fine_print", "palette.wrapper_bg"),
            ("text.secondary", "palette.surface"),
            ("text.on_accent", "palette.accent"),
        ],
    )
    def test_it_reads(self, theme, ink, ground):
        assert contrast_ratio(_token(theme, ink), _token(theme, ground)) >= AA


class TestTheMutedLadderKeepsItsOrder:
    """Darkened for AA, the three muted inks stay in order: secondary darkest, light lightest."""

    @pytest.mark.parametrize("preset", sorted(THEMES))
    def test_secondary_then_fine_print_then_light(self, preset):
        theme = THEMES[preset]
        on_white = {
            name: contrast_ratio(_token(theme, f"text.{name}"), theme.palette.surface)
            for name in ("primary", "secondary", "fine_print", "light")
        }
        assert on_white["primary"] > on_white["secondary"] > on_white["fine_print"]
        assert on_white["fine_print"] > on_white["light"]


def test_a_custom_theme_is_not_held_to_it():
    """Contrast is held on the presets, never on a caller's theme: there it is a recommendation."""
    pale = DEFAULT_THEME.derive(text={"light": "#DDDDDD"})
    assert contrast_ratio(pale.text.light, pale.palette.surface) < AA
