# SPDX-License-Identifier: GPL-2.0-or-later
from danaus.core import log


def test_mask_patterns():
    assert "sk-ant-api03-abcdef" not in log.mask("using sk-ant-api03-abcdef now")
    masked = log.mask('{"x-api-key": "abc123secret", "other": 1}')
    assert "abc123secret" not in masked and '"other": 1' in masked
    assert "tok999" not in log.mask("Authorization: tok999")


def test_registered_secret_masked():
    log.register_secret("cloud-token-xyz")
    try:
        assert log.mask("sent cloud-token-xyz") == "sent •••"
    finally:
        log.forget_secret("cloud-token-xyz")


def test_debug_respects_toggle(settings, monkeypatch):
    seen = []
    monkeypatch.setattr(
        log.QgsMessageLog, "logMessage", lambda msg, tag, level: seen.append(msg), raising=False
    )
    settings.debug = False
    log.debug("hidden")
    settings.debug = True
    log.debug("shown sk-ant-zzzzzzzz")
    log.warning("always sk-ant-zzzzzzzz")
    assert seen == ["[debug] shown sk-ant-•••", "always sk-ant-•••"]
