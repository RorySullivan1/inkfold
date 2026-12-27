"""
#500: an image's alt text is set in the theme's type, in an ink that reads on its ground.

When an image does not load, blocked as classic Outlook blocks remote pictures by default or
dead, the client shows its alt text in the img's own type. The templates set none, so the
masthead logo's alt text came out in the client's large dark serif on the navy band.
``common/alt-text.html`` gives every img the label face, a size from the scale and an ink
chosen for the image's ground.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from inkfold.builder.engine import TemplateEngine
from qa import screenshots
from qa.darkmode import COLOUR_JS
from qa.fixtures import (
    all_brochure_fixtures,
    all_deck_fixtures,
    all_fixtures,
    all_paged_fixtures,
    kitchen_sink,
)

TEMPLATE_DIR = TemplateEngine().template_dir

#: WCAG AA for body text.
AA = 4.5

#: What each img's style carries for its alt text.
DECLARATIONS = ("font-family", "font-size", "line-height", "color")

IMG = re.compile(r"<img\b(?:[^>{]|\{\{.*?\}\}|\{%.*?%\})*>", re.S)


def _galleries() -> Iterator[tuple[str, Callable[[], Any]]]:
    for registry in (all_fixtures, all_paged_fixtures, all_brochure_fixtures, all_deck_fixtures):
        yield from registry().items()


def _declared(tag: str) -> set[str]:
    style = re.search(r'style="([^"]*)"', tag)
    if not style:
        return set()
    return {part.split(":")[0].strip() for part in style.group(1).split(";") if ":" in part}


class TestEveryImgStylesItsAltText:
    def test_every_img_a_template_writes_calls_the_macro(self) -> None:
        offenders = []
        for path in sorted(TEMPLATE_DIR.rglob("*.html")):
            source = re.sub(r"\{#.*?#\}", "", path.read_text(encoding="utf-8"), flags=re.S)
            for tag in IMG.findall(source):
                if "alt_type(" not in tag:
                    offenders.append(f"{path.relative_to(TEMPLATE_DIR)}: {tag[:60]}")
        assert not offenders, "an img with no alt_type(): " + "; ".join(offenders)

    @pytest.mark.parametrize("name, build", list(_galleries()))
    def test_every_rendered_img_carries_the_type(self, name, build) -> None:
        html = build().render()
        for tag in re.findall(r"<img\b[^>]*>", html):
            missing = [d for d in DECLARATIONS if d not in _declared(tag)]
            assert not missing, f"{name}: {tag[:80]} lacks {missing}"


#: Each img with alt text: its ink against the first opaque ground behind it. A background
#: image is passed over, since with images off the ground's colour is what shows.
ALT_CONTRAST_JS = (
    "() => {"
    + COLOUR_JS
    + r"""
  const ground = el => {
    for (let n = el.parentElement; n; n = n.parentElement) {
      const bg = fromCss(getComputedStyle(n).backgroundColor);
      if (bg && bg.a > 0.5) return bg.c;
    }
    return [1, 1, 1];
  };
  return [...document.images].filter(img => img.alt).map(img => ({
    alt: img.alt.slice(0, 40),
    ratio: Math.round(ratio(fromCss(getComputedStyle(img).color).c, ground(img)) * 100) / 100,
  }));
}
"""
)


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    sync_playwright = screenshots._load_playwright()
    with sync_playwright() as playwright:
        launched = screenshots._launch(playwright)
        yield launched
        launched.close()


def _alt_contrast(browser: Any, html: str) -> list[dict[str, Any]]:
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    try:
        page.route("**/*", screenshots._refuse_the_network)
        page.set_content(html)
        runs: list[dict[str, Any]] = page.evaluate(ALT_CONTRAST_JS)
        return runs
    finally:
        page.close()


@pytest.mark.skipif(
    not screenshots.available(), reason='measuring a render needs the "[qa]" extra and a Chromium'
)
class TestAltTextReadsOnItsGround:
    @pytest.mark.parametrize("name", list(all_fixtures()))
    def test_every_alt_text_meets_aa(self, browser, name) -> None:
        low = [
            run
            for run in _alt_contrast(browser, all_fixtures()[name]().render())
            if run["ratio"] < AA
        ]
        assert not low, f"{name}: alt text under {AA}:1: {low}"

    def test_without_the_macro_the_masthead_fails(self, browser, tmp_path: Path) -> None:
        """The negative control: the type stripped, the logo's alt text is dark on the band."""
        overlay = tmp_path / "common"
        overlay.mkdir()
        (overlay / "alt-text.html").write_text(
            "{% macro alt_type(ink, fine=False) %}{% endmacro %}", encoding="utf-8"
        )
        html = kitchen_sink.build(template_overlay=tmp_path).render()
        low = {run["alt"] for run in _alt_contrast(browser, html) if run["ratio"] < AA}
        assert any(alt.startswith("Hermes Research") for alt in low), low
