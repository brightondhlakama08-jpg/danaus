# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin settings stored in QgsSettings.

No secrets live here. API keys and tokens are kept in the QGIS
Authentication Manager (see secrets.py); only the id of the auth
configuration is stored in settings.
"""

from __future__ import annotations

from qgis.core import QgsSettings

from ..constants import SETTINGS_PREFIX

PREFIX = SETTINGS_PREFIX

MODE_OWN_KEY = "own_key"
MODE_ACCOUNT = "account"

DEFAULT_DRAFT_MODEL = "claude-sonnet-5-5"
DEFAULT_FAST_MODEL = "claude-haiku-5-5"
DEFAULT_ANTHROPIC_URL = "https://api.anthropic.com"
DEFAULT_AFINA_API_URL = "[AFINA API URL]"

# US dollars per million tokens (input, output). Editable in settings
# because prices change; used only for the estimate shown before sending.
DEFAULT_PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5-5": (4.00, 20.00),
}

_DEFAULTS = {
    "connection_mode": MODE_OWN_KEY,
    "draft_model": DEFAULT_DRAFT_MODEL,
    "fast_model": DEFAULT_FAST_MODEL,
    "anthropic_url": DEFAULT_ANTHROPIC_URL,
    "afina_api_url": DEFAULT_AFINA_API_URL,
    "anthropic_authcfg": "",
    "account_authcfg": "",
    "export_limit_mb": 15,
    "ffmpeg_path": "",
    "timeout_s": 120,
    "debug": False,
    "show_welcome": True,
    "default_theme": "afina-classic",
    "show_footer": True,
    "comments_endpoint": "",
    "comments_email": "",
    "prices": "",
    "practice_project": "",
}


class Settings:
    """Typed access to Danaus's settings."""

    def __init__(self, settings: QgsSettings | None = None):
        self._s = settings or QgsSettings()

    def _get(self, key):
        default = _DEFAULTS[key]
        value = self._s.value(PREFIX + key, default)
        if isinstance(default, bool):
            if isinstance(value, str):
                return value.lower() in ("1", "true", "yes")
            return bool(value)
        if isinstance(default, int):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default
        return value if value is not None else default

    def _set(self, key, value) -> None:
        if key not in _DEFAULTS:
            raise KeyError(key)
        self._s.setValue(PREFIX + key, value)

    def __getattr__(self, key):
        if key in _DEFAULTS:
            return self._get(key)
        raise AttributeError(key)

    def __setattr__(self, key, value):
        if key == "_s":
            object.__setattr__(self, key, value)
        else:
            self._set(key, value)

    def prices(self) -> dict:
        """Price table, with any user overrides applied ('model=in,out;...')."""
        table = dict(DEFAULT_PRICES)
        for item in str(self._get("prices") or "").split(";"):
            if "=" not in item:
                continue
            model, _, pair = item.partition("=")
            try:
                inp, out = (float(x) for x in pair.split(","))
            except ValueError:
                continue
            table[model.strip()] = (inp, out)
        return table
