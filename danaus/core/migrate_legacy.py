# SPDX-License-Identifier: GPL-2.0-or-later
"""Move data saved under the plugin's previous name, Ngano, to Danaus.

Each move copies and never deletes, so the old settings, project entries and
files stay as they were. Settings move once; projects and story documents are
upgraded as they are opened.
"""

from __future__ import annotations

from qgis.core import QgsApplication, QgsAuthMethodConfig, QgsSettings

from ..constants import PRODUCT_NAME, SETTINGS_PREFIX, STORAGE_SCOPE, STORY_FORMAT_ID

OLD_SETTINGS_PREFIX = "ngano/"
OLD_STORAGE_SCOPE = "Ngano"
OLD_STORY_FORMAT_ID = "ngano-story-v1"
OLD_NAME = "Ngano"
DONE_FLAG = SETTINGS_PREFIX + "migrated_from_ngano"
STORY_KEY = "story"


def migrate_settings(settings: QgsSettings | None = None) -> int:
    """Copy every old setting the new prefix doesn't have yet. Runs once."""
    settings = settings or QgsSettings()
    if settings.value(DONE_FLAG, False, type=bool):
        return 0
    copied = 0
    settings.beginGroup(OLD_SETTINGS_PREFIX.rstrip("/"))
    old = {key: settings.value(key) for key in settings.allKeys()}
    settings.endGroup()
    for key, value in old.items():
        target = SETTINGS_PREFIX + key
        if not settings.contains(target):
            settings.setValue(target, value)
            copied += 1
    settings.setValue(DONE_FLAG, True)
    if copied:
        _rename_auth_configs(settings)
    return copied


def _rename_auth_configs(settings: QgsSettings) -> None:
    """Saved keys keep their id. Only the label people see in QGIS changes."""
    manager = QgsApplication.authManager()
    if manager is None or manager.isDisabled() or not manager.masterPasswordIsSet():
        return  # renaming must never ask for the master password
    for slot in ("anthropic_authcfg", "account_authcfg"):
        authcfg = settings.value(SETTINGS_PREFIX + slot, "")
        if not authcfg or authcfg not in manager.configIds():
            continue
        config = QgsAuthMethodConfig()
        result = manager.loadAuthenticationConfig(authcfg, config, True)
        if isinstance(result, tuple) and len(result) > 1 and result[1] is not None:
            config = result[1]
        if config.name().startswith(OLD_NAME):
            config.setName(PRODUCT_NAME + config.name()[len(OLD_NAME):])
            manager.updateAuthenticationConfig(config)


def migrate_project(project) -> bool:
    """Copy an old story into the project's new entry. The old entry is kept."""
    new_text, has_new = project.readEntry(STORAGE_SCOPE, STORY_KEY, "")
    if has_new and new_text:
        return False
    old_text, has_old = project.readEntry(OLD_STORAGE_SCOPE, STORY_KEY, "")
    if not (has_old and old_text):
        return False
    project.writeEntry(STORAGE_SCOPE, STORY_KEY, old_text)
    return True


def upgrade_document(doc: dict) -> dict:
    """Read a story published under the old format id as the current one."""
    if doc.get("format") == OLD_STORY_FORMAT_ID:
        doc = dict(doc)
        doc["format"] = STORY_FORMAT_ID
    return doc
