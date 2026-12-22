# SPDX-License-Identifier: GPL-2.0-or-later
"""API keys and tokens in the QGIS Authentication Manager.

Each secret is a "Basic" auth configuration whose password holds the key.
Only the configuration id is kept in QgsSettings. Nothing here is written to
the project file or the log.
"""

from __future__ import annotations

from qgis.core import QgsApplication, QgsAuthMethodConfig

from ..constants import PRODUCT_NAME
from . import log

ANTHROPIC = "anthropic_authcfg"
ACCOUNT = "account_authcfg"

_NAMES = {
    ANTHROPIC: f"{PRODUCT_NAME} - Anthropic API key",
    ACCOUNT: f"{PRODUCT_NAME} - account token",
}


class SecretStoreError(Exception):
    pass


def _manager():
    return QgsApplication.authManager()


def _ensure_unlocked() -> None:
    manager = _manager()
    if manager.isDisabled():
        raise SecretStoreError(
            "The QGIS Authentication Manager is not available: "
            + manager.disabledMessage()
        )
    # Prompts for the master password the first time, as QGIS does elsewhere.
    if not manager.setMasterPassword(True):
        raise SecretStoreError(
            "The QGIS master password was not entered, so the key cannot be stored or read."
        )


def _result(value):
    """Some PyQGIS versions return (ok, config) tuples, others a bool."""
    return value[0] if isinstance(value, tuple) else bool(value)


def store(slot: str, secret: str, settings=None) -> str:
    """Save a secret and return its auth configuration id."""
    from .settings import Settings

    settings = settings or Settings()
    secret = (secret or "").strip()
    if not secret:
        raise SecretStoreError("The key is empty.")
    _ensure_unlocked()
    manager = _manager()
    existing = getattr(settings, slot)
    config = QgsAuthMethodConfig()
    if existing and existing in manager.configIds():
        _result(manager.loadAuthenticationConfig(existing, config, True))
    config.setName(_NAMES[slot])
    config.setMethod("Basic")
    config.setConfig("username", "danaus")
    config.setConfig("password", secret)
    if config.id():
        ok = _result(manager.updateAuthenticationConfig(config))
    else:
        result = manager.storeAuthenticationConfig(config)
        ok = _result(result)
        if isinstance(result, tuple) and len(result) > 1 and result[1] is not None:
            config = result[1]
    if not ok or not config.id():
        raise SecretStoreError("QGIS could not save the key in the Authentication Manager.")
    setattr(settings, slot, config.id())
    log.register_secret(secret)
    return config.id()


def read(slot: str, settings=None) -> str:
    """Return the stored secret, or '' if none is stored."""
    from .settings import Settings

    settings = settings or Settings()
    authcfg = getattr(settings, slot)
    if not authcfg:
        return ""
    manager = _manager()
    if authcfg not in manager.configIds():
        return ""
    _ensure_unlocked()
    config = QgsAuthMethodConfig()
    result = manager.loadAuthenticationConfig(authcfg, config, True)
    if isinstance(result, tuple) and len(result) > 1 and result[1] is not None:
        config = result[1]
    secret = config.config("password", "")
    log.register_secret(secret)
    return secret


def has_secret(slot: str, settings=None) -> bool:
    from .settings import Settings

    settings = settings or Settings()
    authcfg = getattr(settings, slot)
    return bool(authcfg) and authcfg in _manager().configIds()


def remove(slot: str, settings=None) -> None:
    from .settings import Settings

    settings = settings or Settings()
    authcfg = getattr(settings, slot)
    if authcfg and authcfg in _manager().configIds():
        _ensure_unlocked()
        _manager().removeAuthenticationConfig(authcfg)
    setattr(settings, slot, "")


def hint(secret: str) -> str:
    """A safe hint such as '••••1a2b' to show which key is saved."""
    return "••••" + secret[-4:] if len(secret) >= 8 else "••••"
