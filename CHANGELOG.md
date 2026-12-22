# Changelog

## 0.2.0 (unreleased)
- Renamed from Ngano to Danaus, "Story maps for QGIS". Your settings, the story saved in a
  project, and published stories move over automatically the first time Danaus opens them.
  Nothing saved under the old name is changed or deleted.
- New icons from the Danaus brand kit.
- Layer roles: give each layer a role (Boundary, Zone, Points, Route, Lines, Background),
  colour points by a field, and get a warning before showing sensitive places as points.
- Themes: four free themes (AFINA Classic, Story Arc, Survey, Have Your Say) restyle the map by
  layer role and set the published story's colours and fonts. The old Dusk and Paper looks
  carry over as AFINA Classic with their colours. Published stories now follow their theme
  rather than the reader's dark mode; stories exported before themes are unchanged.
- Theme picker: the panel shows each theme as a picture. One click uses it for the story and
  restyles the map by layer role, in one undo step. **Preview themes** tries them without
  changing the project, and **Restore my styles** gives your layers back their own look.
- Six story layouts: Sidebar, Cinematic, Report, Before and after, Timeline and Field tour. Each
  theme has its own, and the panel suggests one that suits your data. Story Arc now opens as
  Cinematic and Survey as Report.
- **Make a route from points** (More menu) joins time-stamped points into a route, splits it where
  recording stopped, finds the stops and can add a chapter for each. Colour the route by time or
  speed, or play it with QGIS's Temporal Controller. Points nobody could have reached in time are
  left out as GPS errors, and the panel says how many.
- When points follow a person, the route hides at least 200 m around its start and end, and leaves
  out who it was. Routes that may follow a person now get the sensitive-places warning.
- Timeline and Field tour stories show the journey moving, with a time bar, a fading trail and
  **Compare journeys**. Nothing plays by itself. Journey times are published only in these two.
- Chapters can have a date, and average speed is a new mood driver.
- **Make a theme** (Theme panel): change the colours, fonts, map styles, layout, motion and background
  sound of any theme and see it at once on a sample map. Save it as your own, or share it as a
  `.danaus-theme` file.
- Claude can suggest a theme from a description or a logo, or a layout for your story. You see it
  beside the one you have, and nothing changes until you accept it. The logo stays on your computer:
  only its main colours are sent. You can also use those colours without AI, offline.
- Publish now checks that everyone can read the story: text contrast, map colours for colour-blind
  readers, captions for narration, and still maps for readers who turn off motion. **Fix it** makes
  the change in one undo step. The checks never stop you saving.
- The four built-in themes have slightly different map colours, so colour-blind readers can tell
  every pair apart. Click a theme again to restyle a map you styled earlier.
- **Check field data** (More menu) opens a survey from KoboToolbox or ODK Central (CSV), or QField
  (GeoPackage), and keeps the rows QGIS leaves out. It finds rows with no location, swapped latitude
  and longitude, repeats, test rows and points outside your boundary, with one-click fixes where
  they are safe and Undo for each. Type coordinates as the paper form has them, such as
  S 18° 30.000. The clean layer is saved to a GeoPackage; your original file is never changed.
- A photo marked "no" for consent in a survey can't be published: not in a web story, zip, preview,
  PDF or partner report, even if it is renamed or resized. The list is saved in the project.
- **Partner reporting** (More menu): sign in with an emailed code, fill in a lead organisation's
  template with a chapter, answers and layers, see everything that will be sent, then submit. Read
  comments and send it again. Leads can open the programme story. It opens when AFINA accounts do.
- **Save as PDF** in Publish makes an A4 report with a page for each chapter, in the theme's fonts
  and colours, with text that can be searched and copied.
- A theme's corner radius, spacing, picture transition, flight time and background sound now take
  effect in published stories. Before, they were saved but ignored.
- Colour points by now uses the theme's colours, and "One colour" takes the colouring off.
- Interactive maps keep a theme's point sizes, line widths, dashes and outline-only areas.
- Fixed: a layer added while the panel was open didn't get a role straight away.
- Fixed: chapters added in a project with no coordinate system had no map view. Danaus now uses
  the one the layers share, or explains how to set one.
- Published stories show "Made with Danaus" with the butterfly mark, which flaps twice as the
  story opens and then rests (still for readers who ask for reduced motion).
- **Get a link** (Publish) puts your story online through your AFINA account: it shows the upload,
  gives you the link, and lets you update the story or take it offline. You can ask readers for a
  password. Free stories online show "Made with Danaus". This opens when the AFINA server does.
- **Your account** (More menu) shows your plan, trial days and credits. If something needs a paid
  plan, one message says so and links to the plans. It never blocks saving or exporting.
- **AI voice…** (Sound) and **More themes…** (Theme) come from the AFINA server. Recording your own
  voice, the four themes and every layout stay free.
- Photos and sounds in your project's folder are now saved with relative paths, so you can move or
  share the folder.
- Recordings are kept in your QGIS profile, not in a temporary folder that could be emptied.
- Fixed: a background step could stay queued for good and leave a window waiting.
- **Learn** (Web > Danaus, and the More menu): the user guide, which works offline, and a link to
  the training page when it opens. **Open practice project** finds the Rukato practice pack you
  downloaded, unzips it if you say yes, and sets its map up.
- New README, user guide and contributing guide. The plugin lists other people's work it includes,
  and stories with interactive maps now carry MapLibre's licence.
- `scripts/package.py` builds the plugin zip and checks it against the QGIS plugin site's rules.
- New demo project, Monavale Vlei, made from open data and freely licensed photos. See
  `tests/data/monavale/SOURCES.md`.

## 0.1.0
- First experimental release, as Ngano.
