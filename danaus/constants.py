# SPDX-License-Identifier: GPL-2.0-or-later
"""Product naming. Change PRODUCT_NAME and DESCRIPTION to rename what users see.

The identifiers below name stored data. Changing them needs a migration like
core/migrate_legacy.py, which moved everything over from the previous name.
"""

PRODUCT_NAME = "Danaus"
DESCRIPTION = "Story maps for QGIS"
COMPANY_SHORT = "AFINA"
COMPANY = "AFINA Environmental and Marketing Consultants"

# The AFINA training page, where people download the practice pack. Until it has a real address,
# Danaus says that the page isn't open yet.
TRAINING_URL = "[TRAINING URL]"

# Stored identifiers.
PACKAGE_ID = "danaus"
TRANSLATION_CONTEXT = "Danaus"
STORAGE_SCOPE = "Danaus"
SETTINGS_PREFIX = "danaus/"
STORY_FORMAT_ID = "danaus-story-v1"
LAYER_ROLE_KEY = "danaus/role"
