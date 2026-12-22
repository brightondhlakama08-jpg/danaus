# Plan: Ngano becomes Danaus

Status: **waiting for your OK.** Nothing is coded yet. The handoff pack is unpacked in `danaus-handoff/` and git-ignored until you say it can be committed.

## What I read
- **This repository:** Phases 1 to 4 are done (`ee8c37b`). 240 Python tests, 13 unit tests and 55 browser tests pass. The old name appears 220 times in 51 files.
- **`danaus-handoff/`:** the brand kit, theme schema, AFINA Classic, theme mock-ups, Rukato practice pack and trainer kit, and both PDFs.
- **Workbook names I will match exactly:** a panel titled **Danaus**, a **Layer roles** list with one drop-down per layer, and **Colour points by** under it. The six role names, and the advice to show sensitive places as a Zone, also come from the workbook.
- **Rukato practice project:** it already sets `danaus/role` on its six layers. Services are Points, roads and rivers are Lines, wards and district are Boundary, and OpenStreetMap is Background.
- **Answer key:** it agrees with your brief. Its answers are not written here, because this file will be public. Photo WP-404 is marked `no` and must never be published.

## Phase 1: Rename and icons
- **Rename:** the folder `ngano/` becomes `danaus/`, and `PRODUCT_NAME = "Danaus"`, `DESCRIPTION = "Story maps for QGIS"`. Also renamed: `metadata.txt` (experimental=True), menus, dock title, settings prefix `danaus/`, log tag, project scope `Danaus`, auth config names, and the story format id `danaus-story-v1`. The player's `ngano-` CSS and DOM ids become `danaus-`.
- **Processing provider:** the brief mentions renaming it, but there isn't one in this repository, so there is nothing to rename.
- **Migration** (`danaus/core/migrate_ngano.py`), run once:
  - QgsSettings `ngano/*` are copied to `danaus/*`, with a done flag.
  - The project's `Ngano/story` property is copied to `Danaus/story` when a project opens. The old entry stays.
  - Imported `ngano-story-v1` files are accepted, and new files are saved as `danaus-story-v1`. Old files on disk are never touched.
  - Tests cover each case, plus running it twice.
- **Icons:**

  | Where | File |
  |---|---|
  | Plugin manager | `danaus-plugin-icon-64.png` |
  | Toolbar and menu (16 to 24 px) | `danaus-mark-small.svg`, with the reversed version on dark themes |
  | Panel header | `danaus-mark-medium.svg` |
  | About dialog (128 px) | the full mark |

  The Phase 1 clipPath compositor stays only if these SVGs need it; I'll check pixels at each size.
- **Check:** all tests pass; the plugin loads in QGIS LTR; no "Ngano" remains outside the changelog and migration code (a test enforces it); screenshots of the plugin manager and toolbar, in light and dark.

## Phase 2: Layer roles
- `danaus/roles.py` keeps the six roles in the layer custom property `danaus/role`.
- **Suggestions:**
  - XYZ, WMS, WMTS and raster layers suggest Background.
  - Polygons suggest Boundary when the name has ward, district, boundary or park, and Zone otherwise.
  - Lines suggest Route when the name has route, trip or journey, and Lines otherwise.
  - Points suggest Points.
- **Panel:** a **Layer roles** list with one drop-down per layer, and **Colour points by** for a single field, built with the theme's `categorical_palette`.
- **Sensitive places:** if a Points layer or its fields mention shelter, safe house, survivor or refuge, a warning suggests showing it as a Zone at ward level.
- **Check:** role tests on the practice project match its stored roles. The water points can be coloured by `status`.

## Phase 3: Themes
- **Contract:** `danaus/themes/theme.schema.json`, kept byte-identical; a test compares hashes with the handoff copy. QGIS's Python has no `jsonschema`, so I'll bundle a small validator covering only the keywords this schema uses. It's tested against real `jsonschema` in the dev environment.
- **`.danaus-theme` packages:** each holds theme.json, six QML styles generated from each role's `web` style, a `.qpt` print layout, a thumbnail, fonts (OFL only) and optional sounds.
- **Four free themes**, matching the mock-ups:

  | Theme | Default layout |
  |---|---|
  | AFINA Classic | sidebar |
  | Story Arc | cinematic |
  | Survey | report |
  | Have Your Say | sidebar, with the comment form |

- **Premium themes:** Fireside, Postcard and Explorer only download after the server confirms the entitlement. They aren't stored in this repository.
- **Theme picker:** thumbnails with one-click apply. Every layer is restyled by its role, and the story content never changes. The live preview uses QtWebEngine when present (QGIS 4 has it); otherwise it opens in the browser.
- **Layouts:** the player gains six story layouts: sidebar, cinematic, report, swipe, timeline and fieldtour. One is suggested from the data: a date field suggests timeline, two survey years suggest swipe, and impact zones suggest report. A chapter's own layout (side, full, swipe) still applies inside it.
### Time series and travel (timeline and fieldtour layouts)
Inspired by Anita Graser's *Movement data in GIS* series and her MovingPandas and Trajectools work. The ideas are reimplemented in plain PyQGIS and the player; no code is copied and MovingPandas is not required, since it isn't in the standard QGIS Python environment.

- **Tracks from points.** "Make a route from points" orders time-stamped points by time, groups them by a track field, and builds a LineStringM whose M values are the timestamps. The layer gets the Route role.
- **Split where the story splits.** As MovingPandas' splitters do, a track splits at observation gaps (no point for longer than a set time) and at stops (staying within a radius for longer than a set time). In the fieldtour layout each stop becomes a chapter, for example "Day 2 · Chilojo Cliffs", with its arrival time and the distance from the last stop.
- **Speed and direction.** Computed per segment from M values and shown in Why this mood? as drivers, for example the average speed on a monitoring trip.
- **In QGIS.** Route styles use a geometry generator that splits the track into segments and colours them by time (start to end) or by speed. The layer's temporal properties are set so the Temporal Controller can animate it. Several tracks can be synchronised by start time, as in Movement data in GIS #30.
- **In the player.** The timeline layout has a time scrubber. A marker is interpolated along the route at the current time, and its trail fades with age, after the fadeout animations. A "compare journeys" option starts every track at zero. With reduced motion there is no autoplay: the scrubber still works, and the route shows as a static time gradient.
- **Privacy.** A track can lead to someone's home. Person tracks are trimmed at both ends (200 m by default) and generalised before publishing, and the sensitive-places warning covers Route layers too.
- **Open question.** Should Danaus use MovingPandas when it is already installed, for example by Trajectools users, for its more complete splitters? That would be an optional extra, never required, and needs your OK under the dependency rule.

- **Moods:** each chapter gets a theme mood variant (see Q5); a missing variant falls back to the theme's accent colour.
- **Story file:** gains `theme {id, version, overrides}`, `layers[].role` and `chapters[].mood.variant`. Older files open with AFINA Classic.
- **Theme builder (Pro):** tabs Look, Map, Layout, and Motion and sound. It saves, imports and exports `.danaus-theme` files and is gated by entitlement (Phase 5).
- **Checks before publishing:**
  - text contrast at least 4.5:1
  - palette safe for colour-blind readers, using the validator from the `dataviz` skill
  - captions when there is narration
  - reduced motion respected
- **Claude helpers:** theme from a description, theme from a logo (with contrast fixed afterwards) and layout suggestions. Each shows a before and after, and you accept or reject it.
- **PDF export:** uses the theme's `.qpt`.

## Phase 4: Field data checks and partner reporting
- **Import:** KoboToolbox CSV (`*_latitude`/`*_longitude` columns, or the combined `gps` column), ODK Central CSV, and QField GeoPackage.
- **Checks**, in plain language: no location (with a jump to the row and a converter from degrees and decimal minutes), swapped coordinates, duplicate `_uuid` (keeping the first), test rows, and points outside the boundary. It saves the cleaned layer to a GeoPackage.
- **Photos:** `consent_photo = no` blocks the photo from any published chapter. The exporter refuses it, and a test proves it.
- **Partner reporting:** sign in, open a template, fill in your chapter, submit, read comments and resubmit; leads open the compiled story. It all goes through the AFINA API, and nothing uploads until you press Submit. The server doesn't exist yet, so I'll write the API contract in `docs/afina-api.md` and test against a local mock.

## Phase 5: Plans and upgrade moments
- **Plans:** read from `/api/me`: free, story_pass, pro, organisation, partner_reporting, enterprise, and the 14-day reverse trial. There is no licence check in plugin code.
- **Upgrade dialog:** appears only at your five moments (badge or password, AI voice-over or premium theme, invite, donor PDF or reporting export, reader statistics). It links to the pricing page and never blocks local save or export.
- **Badge:** free published stories show "Made with Danaus".

## Phase 6: Learn and packaging
- **Learn:** the menu gets a **Learn** item (training page) and **Open practice project**, which finds the downloaded pack or explains where to get it.
- **Docs:** README, user guide, CHANGELOG (with the rename) and CONTRIBUTING.
- **Packaging:** `scripts/package.py` builds the zip. It leaves out `danaus-handoff/`, tests and the player source, copies in the prompt library, and checks the 25 MB limit and the plugins.qgis.org rules.
- **CI:** GitHub Actions, as soon as there's a repository.

## Questions before I start

1. **QGIS LTR.** Only QGIS 4.0.3 is installed here; the "QGISQT6 3.44.3" folder holds just an installer. Which LTR do you mean? May I install it (about 1 GB from qgis.org)? Without it I can test only on 4.0.3.
2. **Trainer answers in a public repository.** Hard-coding the answer indices, or committing `rukato_answer.gpkg`, would publish the answer key. I recommend the tests read the trainer kit from the git-ignored `danaus-handoff/` folder and skip when it's missing, with CI given the kit privately. The practice pack (CC BY 4.0, already a public download) can go into `tests/fixtures/rukato/`. OK?
3. **The old Phases 5 to 7.** These are still undone: sign-in and hosted publishing, comment forms, time travel, Monavale, TTS and video stubs, and CI. I'd fold sign-in, the API client and the badge into new Phases 4 and 5, and CI and packaging into Phase 6. The rest stays in TODO.md, after Danaus. OK?
4. **Fonts.** AFINA Classic names `fonts/Jost-Variable.ttf`. QGIS print layouts need a TTF, but I only have web subsets. May I download Jost's variable TTF and its OFL from the google/fonts GitHub repository?
5. **Mood mapping.** The Emotion Engine has 10 moods and themes have 7. I propose: calm→calm, hope→hope, resolve→hope, wonder→joy, joy→joy, triumph→triumph, tension→unsettled, fear→tense, grief→sad, longing→sad. AFINA Classic has no `sad` or `unsettled` variant, so those chapters would use its base accent. Change any?
6. **OpenStreetMap basemap.** AFINA Classic uses `tile.openstreetmap.org`. That's fine inside QGIS, but OSM's tile policy rules out heavy use, which popular published stories could become. For published stories I'd keep the earlier choice (OpenFreeMap, or no basemap offline) and keep OSM for QGIS only. OK?
7. **Theme thumbnails.** May I render them from the Rukato sample data rather than crop your mock-up pictures?
8. **Old installs.** The plugin id changes from `ngano` to `danaus`, so QGIS will see a new plugin. Anyone with the old one keeps both until they remove it. That seems fine while experimental. Agree?

## Skills I expect to use
`dataviz` (palette checks), `design:accessibility-review` (themes and player), `ui-ux-pro-max` (theme picker and layouts), `design:ux-copy` (data-check messages and upgrade dialog), `claude-api` (theme and layout helpers), `anthropic-skills:built-in-browser` (preview), `writing-skills:plain-language` and `google-dev-docs` (docs), and `security-review` once there's a git remote. I'll list the ones actually used at the end.
