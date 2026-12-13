# 2026-12-13 08:45 · borders-contrast-h1

**Goal:** Open a PR fixing #494, #497 and #498

## What happened
- #498: the masthead title is an `h1` in both banners; 54 Chromium screenshots (Edge) and 12 classic Outlook
  pages pixel-identical before and after, measured with the other changes stashed.
- #497: classic `secondary`/`light`/`fine_print`/`accent`/`negative` and slate's three muted inks darkened in
  their own hue (HLS lightness only) to the lightest value that clears the hardest ground; `tests/test_contrast.py`.
- #494: two causes. (1) `qa.outlook_render` rasterised Word's PDF at 1:1; Word draws a 1px border as a 0.8px
  rect with the next fill against it, and anti-aliasing erased rules that fell late in a pixel. Now supersampled x4.
  (2) Word repaints a filled cell's fill around a nested block, over the block's outer border. Fixed by
  `common/mso-guard.html` (Outlook-only ghost table, empty 1px rows above and below) on Callout, CardGroup,
  ContactBlock, FactList, AuthorBlock, email medium only.
- Goldens: 47 HTML moved, no text or asset golden; with guards stripped, h1 back to p and hexes mapped back,
  each equals main except 11 derived tints. Examples' HTML regenerated; their PDFs not (no WeasyPrint here).

## Gotchas & dead ends
- Read the exported PDF's paths before trusting a raster: scratch `overpaint.py` lists thin filled rects a later
  fill covers (44 -> 7 across the gallery). The 1:1 evidence in `outlook-classic/` shows false losses.
- `border-collapse: separate` does not help; a spacer table after the block fixes the foot but not the top.
- Jinja reloads templates mid-run: never edit a template while `qa.outlook_render` or `qa.screenshots` runs.
- Playwright has no Chromium on this machine; `INKFOLD_CHROMIUM` = Edge works.

## State at end
- Branch `claude/494-497-498-borders-contrast-h1`; PR opened for the three issues.

## Open threads
- Not fixed, found by the scan: a framed section's foot under the next section's fill (kitchen_sink's Bottom
  Line at modern/spacious) and `Column(rule_after=True)`'s first 12px in a header row. Worth an issue.
- `SERIES_TOKENS` 4th and 5th colours (secondary, light) are now close; owner may reorder.
- The two example PDFs (fund-factsheet, quarterly-review) need regenerating where WeasyPrint is installed.
