# 2026-12-13 13:54 · alt-text-styled

**Goal:** Fix #500: an image's alt text in the theme's type, on its ground

## What happened
- PR #513 (#494, #497, #498) was merged this morning; switched to `main`, deleted that branch.
- #500: `common/alt-text.html`'s `alt_type(ink, fine=False)` writes label face, secondary (or
  micro), secondary_line and the ink into all 13 `img` tags in 12 templates, email and paper.
  Ink per ground: `banner_palette.subtitle`, `footer_text` (fine), `theme.text.secondary`,
  `cover_text`, `title_slide_text`. Masthead logo alt 1.25:1 -> 10.4:1.
- `tests/test_alt_text.py`: template scan, render scan over all four galleries, browser AA check
  per email with a negative control (empty macro via `template_overlay`).
- 29 HTML goldens moved, 148 declarations; each equals main with them stripped. 3 examples' HTML
  regenerated (no WeasyPrint here, so the factsheet PDF was not).
- Found and fixed: `qa/screenshots.py` routed `http://**`/`https://**`, which match nothing in
  Playwright 1.62, so every hosted image loaded into screenshots (CI too). Now `_offline_context`
  routes `**/*`; `TestACaptureLoadsNothingFromTheNetwork` fails on the old patterns.

## Gotchas & dead ends
- A Playwright route handler with two parameters gets `(route, request)`: a `lambda r, hits=hits`
  silently receives the Request as `hits`.
- The browser contrast check ignores background images on purpose: with images off, the ground
  colour is what shows behind alt text.

## State at end
- Branch `claude/500-alt-text-styled`; see the PR for status.

## Open threads
- Whether classic Outlook's blocked-picture placeholder takes the alt style is unchecked.
- #496 is the last v0.9.0 bug; the unfiled frame-foot / `rule_after` finding from #494 still needs an issue.
