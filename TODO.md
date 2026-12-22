# Danaus TODO

The rename is described in CHANGELOG.md.

Running list of what is stubbed, skipped or waiting on a decision.

## Needs your decision or input
- [ ] Replace placeholders: `[REPO URL]`, `[TRACKER URL]` and `[CONTACT EMAIL]` in `danaus/metadata.txt`, `[TRAINING URL]` in `danaus/constants.py`, `[AFINA API URL]` in `danaus/core/settings.py`. `scripts/package.py` won't make a release zip until the ones in `metadata.txt` are real, because plugins.qgis.org needs them.
- [x] Q7: ffmpeg 9.0.2 is installed for this user with winget, as a dev tool only. It doesn't ship in the plugin. Shells opened before the install need restarting to find it.
- [ ] **Download 11 CC0 sounds by hand.** BigSoundBank's policy bars automated tools from its audio files, so a person must do this. Steps and links: `docs/sound-library.md`. Until then the library holds only generated room tone, and ambience suggestions find nothing.
- [ ] Listen to each sound before shipping. They are not African recordings: the market is French, the birds aren't local, and there are no frogs. See `docs/sound-library.md`.
- [ ] Music: the brief's library list has no music, so none is bundled and no music is suggested from the mood. Authors can import their own. Needs CC0 music, or the premium packs.
- [ ] Q8: which text-to-speech provider? The AI voice-over window is built, but the voice comes from the AFINA server, which has to pick one. Check how well it speaks chiShona and isiNdebele: the window suggests a person's voice for those.
- [ ] Q6: would AFINA record Southern African ambience? Foreign bird or frog sounds would be false in a Harare story.
- [ ] Q11: legal review for the Cyber and Data Protection Act: email sign-in, comment consent wording, sending text through AFINA's server, and transfer to Anthropic.
- [ ] **The real AFINA API address.** Accounts, publishing to a link, premium themes and AI voices are built and tested only against the stand-in on this computer. Until an address is set, each window says it isn't open yet. A GitHub repo would also let CI and `security-review` run.

- [ ] AFINA Classic has no `sad` or `unsettled` mood variant, so those chapters use its sky accent. Its theme.json must stay identical to the website's copy, so new variants need adding in both places. Your call.
- [ ] AFINA Classic, Survey and Have Your Say name OpenStreetMap's tile server as their basemap. The exporter never publishes a theme's basemap, so no story uses it. When online basemaps are built, they must use OpenFreeMap instead (Q6).
- [ ] **The practice project opens with no coordinate system.** `rukato_practice.qgz` lacks the `ProjectionsEnabled` setting, so QGIS ignores its EPSG:3857. With OpenStreetMap showing, trainees must set the project CRS before they add chapters (Danaus now tells them). Better to open it, set the CRS, save, and publish the pack again.

- [ ] The QGIS panel shows the still mark: QGIS can't play the Flap animation. Say if you want a rendered animation there too.
- [ ] **Copy AFINA Classic's new red to the website:** in the site's `afina-classic.theme.json`, `negative` and the third colour of `categorical_palette` are now `#B7441D` (were `#C9542F`), so colour-blind readers can tell it from the green. The plugin and `danaus-handoff/shared/` already have it.
- [ ] Trajectories: may Danaus use MovingPandas when it is already installed (an optional extra, never required)? See PLAN-danaus.md, Time series and travel.

- [ ] Please review `prompts/library.json`: the brief names 25 prompts and I wrote the other 35.
- [ ] Please review `danaus/emotion/moods.json`: the mood positions and tones are my starting values, not research findings.

- [ ] **The AFINA server still has to be built.** The plugin side follows `docs/afina-api.md` and is tested only against a local stand-in (`tests/fake_afina.py`). Please review that contract first. The server must check every paid feature itself: the plugin only shows its answer.
- [ ] Partner reporting: every partner's answers and layers will pass through AFINA. Q11's legal review should cover this too.

## Decisions taken from the approved plan
- Q1 dev dependencies allowed (player only, plus `jsonschema` in `.venv`). Q2 two player builds. Q3 Lucide icons. Q4 MIT for `player/`, GPL for the plugin. Q5 ESIA defaults to facts mode. Q9 one story credit covers its regenerates, server-set cap. Q10 OpenFreeMap with a configurable URL, Satellite off.

## Stubbed for now (will be replaced in a later phase)
- [x] Themes, Phases 3A to 3E done. The theme builder is free: it runs on this computer and isn't one of the brief's upgrade moments. Say if you want it paid, which would need a server check.
- [ ] Story Arc's heading font is Georgia, a system font. Linux machines without it fall back to their serif font.
- [ ] "Publish to my profile" isn't built. The brief's Phase 5 doesn't ask for it.
- [ ] The dock shows the chapter list, moods, arc and suggestions. The real preview opens in the browser, from More.
- [x] `scripts/package.py` copies `prompts/library.json` to `danaus/ai/library.json`.
- [ ] CI (`.github/workflows/ci.yml`) has never run: it needs the GitHub repository. Its first run may need fixes, above all on QGIS 3.28.
- [ ] `supportsQt6` is gone from `metadata.txt`, as the plugin site asks, and QGIS 4 doesn't need it. The rarer QGIS 3 builds made with Qt 6 still look for it and will call Danaus incompatible.
- [ ] The user guide is in English only.
- [ ] AI text through the Danaus account (credits) isn't built. The account window shows the credits, and Settings says to use your own key.
- [ ] Template chapter hints are stored in the chapter's private notes, so the AI can read them. Their suggested layers aren't shown yet.
- [ ] Templates have no mood drivers of their own. Make my story suggests drivers from layer names, and the user checks them.
- [ ] Applying a map theme to the canvas sets layer visibility only, not the theme's styles.
- [ ] Chapters that use a QGIS map theme (including before and after swipes) keep the layer styles saved in that map theme, so a Danaus theme doesn't restyle them until the map theme is updated in QGIS.

## Known limits
- [ ] Fireside, Postcard and Explorer don't exist yet. The window that downloads premium themes is tested with a made-up one.
- [ ] Statistics, invitations, donor PDFs and data exports are pages on the AFINA website, opened from the plugin. Those pages have to be built.
- [ ] Photos and sounds outside the project's folder keep their full path, so they don't travel with it. Danaus doesn't copy them in.
- [ ] Monavale demo: OpenStreetMap has no outline for the vlei, so the map shows the Ramsar point. The wording is mine; please have someone who knows the site read it. It is in the repository, not in the plugin zip.
- [ ] Photo consent: a refused photo is recognised by name, contents and look, but not after heavy cropping or editing. Two near-identical photos of one scene are both blocked if either is marked no.
- [ ] A refused photo's list lives in the QGIS project. A story exported as JSON and opened in another project doesn't carry it.
- [ ] ODK Central and QField files are tested with small made-up samples in their formats, not real exports. Please try one of each.
- [ ] The field data window has no map of its own. "Outside the boundary" and "Inside the boundary" are given in words.
- [ ] PDF reports on the LTR show Jost headings in regular weight, because Qt 5 can't use a variable font's bold. QGIS 4 shows them bold.
- [ ] PDF text can be searched, but the file has no accessibility tags: QGIS and Qt can't write them. The web story is the accessible version.
- [ ] The story page can't show inside QGIS 4.0.3 on Windows: that build's QtWebEngine page process crashes (DLL not found), probably because its DLLs are in a folder the sandboxed process can't search. Danaus shows the map picture and offers the browser instead. The page view inside QGIS is therefore tested only with a stand-in; check it on a build where QtWebEngine works.
- [ ] Captions are timed from word counts, not aligned to the voice, so they drift from a real recording.
- [ ] Recording in QGIS is built but untested with a real microphone: tests only cover the check and the fallback.
- [ ] Sound can't be heard by me. Tests prove tracks start, duck, fade and mute, but nobody has judged how the mix sounds.
- [ ] Sound is tested in real Edge only. Playwright's Chromium lacks AAC, and its WebKit lacks Web Audio, so those two prove the fallback message. Real Safari, Chrome and phones are untested.
- [ ] Sound stays inside index.html even in a zip, because browsers can't read local audio files from file://.
- [ ] Opening and closing tracks work in the exporter and player, but no dialog sets them yet.
- [ ] Firefox is untested on this machine: Windows blocks Playwright's unsigned `firefox.exe`. It stays in `playwright.config.ts`, but CI doesn't run browser tests yet either.
- [ ] Accessibility is checked with axe (automated) and keyboard tests. No real screen reader (NVDA, VoiceOver) has been tried.
- [ ] Raster layers in map mode aren't exported yet: only vector layers. The exporter warns by name when it leaves one out, and the author can choose pictures instead. `native:tilesxyzdirectory` tiles for zips are still to do.
- [ ] PMTiles aren't supported yet. I removed the dependency until it's used.
- [ ] Online basemap code exists, but nothing sets `basemap` yet, so all exports are offline, and the Satellite, Terrain and Labels switch isn't built. Needs a settings choice.
- [ ] The mood grade is the edge vignette only. Saturation and warmth values are stored but unused, because no raster basemap exists to apply them to.
- [ ] Per-layer popup fields and simplification work in the exporter, but there's no dialog to choose them yet. Popups are off by default, so no attributes are published.
- [ ] Image stories use one fixed aspect ratio, letterboxed to avoid cropping the extent.
- [ ] Labels in map mode show only for simple labels on a plain field, and only the first 200.
- [ ] Renderers other than single, categorised and graduated fall back to grey in map mode. Picture mode always matches QGIS.
- [ ] Make my story's first run shows the Write with AI dialog so the author sees what is sent; later runs on that project send directly with the saved choices. Changing those choices means using Write with AI from the More menu.
- [ ] Driver suggestions read layer names only, in English. They can be wrong, so the user must tick them.
- [ ] Layer selection and drivers are not yet remembered between Make my story runs.
- [ ] Mean slope is estimated from a 48 by 48 sample grid, not a full slope calculation.
- [ ] No real Claude reply has been tested: all AI tests use a local fake server. A live test needs your key and your OK to spend.
- [ ] Real message-log delivery is unverified. In headless QGIS even a direct `QgsMessageLog.logMessage` call does not reach a `messageReceived` listener, and the smoke test could not find the log panel, so `tests/test_log.py` uses a mock and proves only the toggle and masking. Check it by hand in the Log Messages panel.
- [ ] QtSvg ignores `clipPath`, so the plugin renders brand SVGs through `brand.render_svg()`. `metadata.txt` points to the generated `icons/danaus.png` because the Plugin Manager reads that file directly. Regenerate it with `scripts/render_icons.py` if the SVG changes.
- [ ] The dock's wordmark uses the system font unless Jost is installed; bundled Jost applies to exported stories only.
- [ ] QGIS 3.28 / Qt5 is covered by CI only, not tested on this machine.
- [ ] `security-review` can't load without a git remote; security checks are manual until then.
- [ ] `sample_harare` is built in test fixtures as memory layers rather than stored as files.
