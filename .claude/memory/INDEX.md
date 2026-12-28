# MEMORY INDEX  ·  keep ≤ ~80 lines, ≤ ~200 chars per line

## State            (rewrite in place — current truth only, ≤ ~10 lines)
- inkfold (pyHermes until v0.4.0, octavo until v0.4.1) builds **documents** onto **media** (`email`,
  `document`, `brochure`, `deck`) from the shared `inkfold/builder` kit; exporters: `delivery`+`gmail`+`outlook`,
  and `pdf`. Rationale: CLAUDE.md, `media.md`. Repository: RorySullivan1/inkfold.
- **Merged through PR #513** (#494, #497, #498, 2026-12-13); #500 on `claude/500-alt-text-styled`; v0.9.0 left: #496, the unfiled
  frame-foot/rule_after finding, close-out.
  #219 DOCX, #300 PPTX not planned. The prose baseline is 43, may only shrink.
- **The roadmap is live** in `.meta/roadmap/` (5 stages), surfaced by `roadmap_status`; mapped in sessions/2026-10-27-0312-roadmap-mapping.md.
  Shipped: v0.2.0–v0.4.1 charter, reference reports, renames (#477–#480); v0.5.0 on PyPI (#481); v0.6.0 `Report`, `inkfold.run` (#483);
  v0.7.0 inputs, provenance (#485); v0.8.0 `inkfold.house` (#487). v0.9.0 waits on #496 in Outlook; cursor v0.10.0.

## Decisions        (append-only; supersede, never delete)
- Older entries, and epic #157's, are in sessions/ARCHIVE-2026.md.
- [2026-10-27] **pyHermes is a research-report generation framework: research publishing (B) is the identity,
  email (C) the first thing to master, a model as author (E) the access point; an app only on demand. No new
  medium or layout primitive without a reference report that needs it** — `.meta/roadmap/INDEX.md`
- [2026-10-27] **The six roadmap decisions: reference reports a mix (real daily email and product piece,
  `quarterly-review` standing in for long-form); open core (library MIT, service separate); deck kept, frozen;
  DOCX/PPTX closed until 2.5; content model in core; 2.1 spike before v0.7.0** — `.meta/roadmap/INDEX.md`
- [2026-10-28] **Superseded in part: the reference reports are all three stand-ins until Gate 1** (owner),
  in `reference/`; Gate N is stage N's milestone — `.meta/roadmap/INDEX.md`, `reference/README.md`
- [2026-10-29] **The project becomes octavo: `pyhermes` is Allegro's Hermes client on PyPI and as an import.
  The rename is v0.4.0, the first release v0.5.0 by trusted publishing; later versions moved up one** — `.meta/roadmap/`
- [2026-10-30] **The GitHub repository is renamed to octavo too** (owner); the repository's links point there
  from v0.4.0; superseded 2026-11-09 by inkfold — `.meta/roadmap/INDEX.md`
- [2026-11-09] **The project becomes inkfold: PyPI prohibits octavo as a project name (a hidden list), and
  accepted inkfold as a pending publisher first; the repository is RorySullivan1/inkfold. v0.4.1** — `.meta/roadmap/`

- [2026-11-09] **Freshness against the report's `as_of`, not the clock; provenance per exhibit and section** — `data-layer.md`
- [2026-11-09] **House templates ship in `inkfold.house`; a firm feeds one with loaders, not a file** (owner) — `house.md`

- [2026-11-11] **Dark mode is declared (`color-scheme: light only`), never forced; the old forcing left prose dark on dark (#501)** — `design-axes.md`

- [2026-11-11] **A filled ground no theme type reads on at `Config.min_text_contrast` (4.5) is refused when added (owner, #503)** — `design-axes.md`

- [2026-11-11] **new Outlook's per-message light/dark toggle restores grounds but not text colours: a client defect, not judged** — `qa/clients/MATRIX.md`

- [2026-11-11] **The masthead's v:rect fits its copy with no inset; in a v:textbox no table sits in a padded cell, which Word shifts one pad_x left (#490)** — `design-axes.md`

- [2026-11-11] **The masthead is two paired rows, a table each; a logo-less department no longer gets a word a line (#508)** — `builder-architecture.md`
- [2026-12-13] **Presets held to AA on every ground they draw type on (#497, goal-taken palette); bordered blocks Outlook-guarded (#494);
  the masthead title is the `h1` (#498)** — `design-axes.md`, `builder-architecture.md`
- [2026-12-13] **Every `img` styles its alt text (`alt_type`, ink per ground); `qa.screenshots` blocked nothing under
  Playwright 1.62 until #500** — `design-axes.md`, `qa-harness.md`

- [2026-12-28] **A batch promises at most once: an unanswered send is in doubt and never repeated until
  `resolve_in_doubt`; the batch owns the retry ladder, not the adapter (v0.10.0)** — `delivery.md`

## Threads          (open items; remove when closed)
- **The first outside user is not yet named** (a colleague or team); needed before Gate 1 — `.meta/roadmap/INDEX.md`.
- **#394's ruling (justify on paper only) was taken under a goal**; the owner may widen it.
- **#400's ruling: `skip_first` is opt-in, not the default under an `EmptyCover`** (goal-taken; `media.md`).
- **A share table holds its share in Word's engine** (owner, via COM, PR #371); a real Outlook client
  is still #288's. The measure is `ch`: in Georgia 75ch sets ~99 characters (`design-axes.md`).
- **Classic Outlook renders on the owner's machine** via `python -m qa.outlook_render` (v0.9.0). rtl split, VML arrow,
  connector, square badge and rule cells work; the dot and legend swatch draw in VML since #491. Matrix: `qa/clients/MATRIX.md`.
  A missing hairline is a finding only once read off the exported PDF's paths; the raster is supersampled since #494.
- **The suite runs on Windows since #372** (PR #371); no Windows CI job — the owner's run is the check.
- **`epic-autoclose` works** (closed #273, #354, #361, #346, #324, #329, #335). Still confirm each epic closed after its merge.
- **In this container, PDF byte-determinism tests flake** (no HarfBuzz-Subset), and screenshot
  tests skip unless `INKFOLD_CHROMIUM=/opt/pw-browsers/chromium-1194/chrome-linux/chrome`. On the owner's Windows
  machine use the `inkfold` conda env and point `INKFOLD_CHROMIUM` at Edge's `msedge.exe`; it has no WeasyPrint.
- **Every issue or PR body is written without angle brackets** — GitHub's sanitizer has
  emptied three.
- **A closing keyword closes only the issue it names, and this is now proven both ways.**
  #167 named only the epic and left all nine children open; #168, #191 and #192 named every
  issue and closed every one. One `Closes #N` per sub-issue, and check that summary after
  any epic merge.
- **Six optional extras:** `[pdf]`, `[qa]`, `[data]`, `[charts]`, `[math]`, `[qr]` (#344; `zxing-cpp` joined
  `[qa]` as the decoder). `[dev]` alone stays free of
  them; CI's `all-extras` fails on any skip naming one (#239), so a skip reason must name its extra.
- **CLAUDE.md is a router**; the detail is in path-scoped `.claude/rules/*.md`, which load
  only when a matching file is read. Add reasoning there, not back into the router.
- **Factory hand-off for #140 is in `.claude/README.md`** — what claudeBrain should take,
  and the four rules worth inheriting.
- **The baseline may only shrink.** #138 and #139 empty it; nothing may be added.
- **Everything in `.claude/` is a factory asset** except `agents/python-developer.md` and
  `agents/finance-quantitative-developer.md`. No project name may enter the others.

## Log              (append-only pointers)
- Older entries, and epic #157's, are in sessions/ARCHIVE-2026.md.
- [2026-11-10] client-matrix — v0.9.0: classic Outlook renders, #489–#498 filed — sessions/2026-11-10-0300-client-matrix.md
- [2026-11-11] client-matrix — PR #499 merged; hosted fixture images served from main; v0.9.0 stays in-progress.
- [2026-12-13] borders-contrast-h1 — #494 #497 #498 in one PR — sessions/2026-12-13-0845-borders-contrast-h1.md
- [2026-12-13] alt-text-styled — #500, and screenshots now really block hosted images — sessions/2026-12-13-1354-alt-text-styled.md
- [2026-12-27] outlook-prose — #496 fixed in markup, awaits a classic Outlook render — sessions/2026-12-27-2203-outlook-prose.md
- [2026-12-28] recipient-lists — v0.10.0 built; v0.9.0 still open on #496 — sessions/2026-12-28-0045-recipient-lists.md
