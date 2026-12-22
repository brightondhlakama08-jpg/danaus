# SPDX-License-Identifier: GPL-2.0-or-later
"""Keys live only in the QGIS Authentication Manager."""

import zipfile
from pathlib import Path

from qgis.core import QgsSettings

from danaus.core import log, secrets, storage
from danaus.core.model import Story

FAKE_KEY = "sk-ant-test-0123456789abcdefSECRET"


def test_key_round_trip_and_never_in_settings_or_project(
    auth_manager, settings, project, tmp_path
):
    authcfg = secrets.store(secrets.ANTHROPIC, FAKE_KEY, settings)
    assert authcfg and settings.anthropic_authcfg == authcfg
    assert secrets.read(secrets.ANTHROPIC, settings) == FAKE_KEY
    assert secrets.has_secret(secrets.ANTHROPIC, settings)

    qs = QgsSettings()
    qs.sync()
    assert FAKE_KEY not in Path(qs.fileName()).read_text(encoding="utf-8", errors="ignore")

    storage.save_to_project(Story(), project)
    path = tmp_path / "p.qgz"
    project.write(str(path))
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            assert FAKE_KEY.encode() not in z.read(name)

    assert FAKE_KEY not in log.mask(f"key={FAKE_KEY}")

    assert secrets.store(secrets.ANTHROPIC, FAKE_KEY + "2", settings) == authcfg
    assert secrets.read(secrets.ANTHROPIC, settings) == FAKE_KEY + "2"

    secrets.remove(secrets.ANTHROPIC, settings)
    assert settings.anthropic_authcfg == ""
    assert secrets.read(secrets.ANTHROPIC, settings) == ""


def test_hint_shows_only_last_four():
    assert secrets.hint(FAKE_KEY) == "••••CRET"
    assert secrets.hint("short") == "••••"
