# Danaus

**Story maps for QGIS.** Danaus turns a QGIS project into a scrolling story that opens on any phone
or laptop, even offline. It is made in Harare, Zimbabwe, by AFINA Environmental and Marketing
Consultants.

![The Danaus panel in QGIS](docs/images/panel.png)

## What it does

- Makes a story from your layers: chapters, map views, text, photos and sound.
- Styles your map and your story together, with four free themes and six layouts.
- Checks survey data from KoboToolbox, ODK and QField before you publish it.
- Refuses to publish a photo when its subject said no.
- Makes routes and journeys from points with times.
- Saves one web page, a zip folder or a PDF report.
- Can write drafts with your own Anthropic API key. Nothing it writes is published until you accept
  it.

Building, saving and exporting are free and work offline. Hosting, partner reporting, premium themes
and AI voice-over will need an AFINA account. Those services aren't open yet.

## Install

Danaus is experimental. It needs QGIS 3.28 or later, and is tested on QGIS 3.44 LTR and 4.0 for
Windows. It has nothing else to install.

1. Build or download the plugin zip.
2. In QGIS, choose **Plugins > Manage and Install Plugins… > Install from ZIP**.
3. Choose the zip and click **Install Plugin**.

## Learn

- [User guide](danaus/help/user-guide.md), also in QGIS under **Web > Danaus > Learn…**
- [Changelog](CHANGELOG.md)
- A demo project: open `tests/data/monavale/monavale.qgz` in QGIS. It tells the story of a Harare
  wetland with open data. Its [sources](tests/data/monavale/SOURCES.md) keep their own licences.

## Privacy

Danaus sends nothing anywhere unless you ask it to. AI writing shows what it will send first. Keys
are stored in the QGIS Authentication Manager.

## Build and contribute

See [CONTRIBUTING.md](CONTRIBUTING.md). To build the zip:

```
python scripts/package.py --draft
```

## Licence

The plugin is free software under the [GNU GPL, version 2 or later](LICENSE). The story player in
`player/` is under the [MIT licence](player/LICENSE). Other people's work inside the plugin is listed
in [THIRD_PARTY.txt](danaus/THIRD_PARTY.txt).
