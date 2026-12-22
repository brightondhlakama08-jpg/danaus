# Contributing to Danaus

Thank you for helping. Bug reports, translations and tests on real field data are especially useful.

## Report a problem

Say what you did, what you expected and what happened. Add your QGIS version from **Help > About**,
and your operating system. Remove names, phone numbers and exact locations from any data you attach.

## Set up

The plugin has no dependencies beyond QGIS. The tests need a few Python packages, in a virtual
environment made with the same Python version as your QGIS:

```
python -m venv .venv --system-site-packages
.venv/Scripts/python -m pip install pytest pytest-qgis jsonschema ruff
```

On Windows, `scripts/qgis-python.bat` starts that Python inside QGIS. Set `QGIS_ROOT` to choose a QGIS
version. The LTR uses `.venv-ltr`.

## Test

```
scripts\qgis-python.bat -m pytest
scripts\smoke_qgis.bat output_folder light
```

The first runs the unit tests. The second opens a real QGIS with an empty profile, uses the plugin,
and saves screenshots and a report. Set `DANAUS_SMOKE_PART=plans` for the second half.

The story player is TypeScript. Its tests open real stories, so make those first with
`scripts\qgis-python.bat scripts\export_fixtures.py`. Then, in `player/`:

```
npm ci
npm run typecheck
npm test
npm run build
npx playwright test
```

`npm run build` also copies the player into the plugin. Commit both.

## Rules for changes

- Put every visible string through `tr()`, in plain language.
- Keep free features working offline. Never check a licence in the plugin: the server decides.
- Keep keys and tokens in the QGIS Authentication Manager. Never write them to settings, logs or
  the project.
- Text written by AI stays a draft until a person accepts it.
- Don't add a Python dependency that QGIS doesn't ship.
- Give the source and licence of any data, photo, font or sound you add.
- Run `ruff check danaus tests scripts` before you commit.

## Build the plugin zip

```
python scripts/package.py
```

It packs only files that are in git, checks them against the rules of the QGIS plugin site, and
writes the zip to `dist/`. Until every address in `metadata.txt` is real, it stops. Add `--draft` to
build a zip for testing anyway.
