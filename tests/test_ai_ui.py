# SPDX-License-Identifier: GPL-2.0-or-later
"""The assistant's dialogs, driven with real objects and a local fake server."""

import json

import pytest
from qgis.core import QgsApplication

from danaus.ai import prompts, validate
from danaus.core import secrets
from danaus.core.model import DRAFT_ACCEPTED, DRAFT_REJECTED, Chapter, Draft, Story
from danaus.core.settings import MODE_OWN_KEY

from .test_ai import GOOD, KEY, Handler, boreholes, reply_json, server  # noqa: F401


@pytest.fixture
def story():
    return Story(chapters=[Chapter(id="c1", title="Study area"), Chapter(id="c2", title="Results")])


def wait_for(condition, timeout_ms=8000):
    import time

    end = time.time() + timeout_ms / 1000
    while time.time() < end:
        QgsApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_review_accept_edit_reject_only_change_accepted_fields(qgis_parent, story):
    from danaus.ui.review_dialog import ReviewDialog

    validate.add_drafts(story, GOOD, prompts.DRAFT_STORY, "en", "m")
    dialog = ReviewDialog(story, qgis_parent)
    assert story.chapters[0].title == "Study area"
    chapter_rows = [r for r in dialog.rows if r.owner is story.chapters[0]]
    title = next(r for r in chapter_rows if r.draft.target == "title")
    body = next(r for r in dialog.rows if r.draft.target == "body_html")
    title.reject()
    body.accept()
    assert title.draft.status == DRAFT_REJECTED and story.chapters[0].title == "Study area"
    assert body.draft.status == DRAFT_ACCEPTED and story.chapters[0].body_html == "<p>Hello</p>"
    assert not title.controls[0].isEnabled()


def test_accept_all_is_deliberate(qgis_parent, story):
    from danaus.ui.review_dialog import ReviewDialog

    validate.add_drafts(story, GOOD, prompts.DRAFT_STORY, "en", "m")
    dialog = ReviewDialog(story, qgis_parent)
    assert story.pending_drafts()
    dialog.accept_all()
    assert not story.pending_drafts()
    assert story.intro.title == "Water under Harare"


def test_non_english_drafts_show_the_warning(qgis_parent, story):
    from qgis.PyQt.QtWidgets import QLabel

    from danaus.ui.review_dialog import ReviewDialog

    story.chapters[0].drafts.append(Draft(target="title", text="Nyaya", language="sn"))
    dialog = ReviewDialog(story, qgis_parent)
    texts = [w.text() for w in dialog.findChildren(QLabel)]
    assert prompts.FLUENT_WARNING in texts


def test_dialog_warns_for_non_english_and_shows_preview(qgis_parent, story, project, settings):
    from danaus.ui.ai_dialog import AiDialog

    settings.connection_mode = MODE_OWN_KEY
    dialog = AiDialog(story, "", qgis_parent, settings)
    dialog.show()
    assert wait_for(lambda: dialog.context_text is not None)
    assert dialog.warning.isHidden()
    dialog.language.setCurrentIndex(dialog.language.findData("sn"))
    assert not dialog.warning.isHidden()
    assert "US$" in dialog.cost_label.text()
    assert dialog._request().preview.count("</project_data>") == 1
    dialog.close()


def test_changing_a_privacy_tick_rebuilds_the_preview(qgis_parent, story, project, settings):
    from danaus.ui.ai_dialog import AiDialog

    story.chapters[0].notes = "secret note"
    settings.connection_mode = MODE_OWN_KEY
    dialog = AiDialog(story, "", qgis_parent, settings)
    assert wait_for(lambda: dialog.context_text is not None)
    assert "secret note" in dialog._request().preview
    dialog.use_notes.setChecked(False)
    assert not dialog.send_button.isEnabled()  # no stale text can be sent
    assert wait_for(lambda: dialog.context_text is not None)
    assert "secret note" not in dialog._request().preview
    dialog.close()


def test_chapter_action_needs_a_selected_chapter(qgis_parent, story, project, settings):
    from danaus.ui.ai_dialog import AiDialog

    dialog = AiDialog(story, "", qgis_parent, settings)
    dialog.action.setCurrentIndex(dialog.action.findData(prompts.DRAFT_CHAPTER))
    assert "Select a chapter" in dialog.status.text()
    dialog.close()


def test_no_key_message(qgis_parent, story, project, settings, auth_manager):
    from danaus.ui.ai_dialog import AiDialog

    settings.connection_mode = MODE_OWN_KEY
    dialog = AiDialog(story, "", qgis_parent, settings)
    assert wait_for(lambda: dialog.context_text is not None)
    dialog._send()
    assert "No API key" in dialog.status.text()
    dialog.close()


def test_end_to_end_send_through_a_real_task(
    qgis_parent, story, project, settings, auth_manager, server  # noqa: F811
):
    from danaus.ui.ai_dialog import AiDialog

    Handler.status, Handler.payload = 200, reply_json(GOOD)
    settings.connection_mode = MODE_OWN_KEY
    settings.anthropic_url = server
    secrets.store(secrets.ANTHROPIC, KEY, settings)
    got = []
    dialog = AiDialog(story, "", qgis_parent, settings)
    dialog.resultReady.connect(lambda *a: got.append(a))
    assert wait_for(lambda: dialog.context_text is not None)
    dialog._send()
    assert wait_for(lambda: bool(got))
    result, action, language, model = got[0]
    assert result["story_title"] == "Water under Harare"
    assert (action, language, model) == ("draft_story", "en", "claude-sonnet-5-5")
    assert json.loads(Handler.seen["body"])["model"] == "claude-sonnet-5-5"
    secrets.remove(secrets.ANTHROPIC, settings)


def test_server_error_keeps_the_dialog_open_with_a_message(
    qgis_parent, story, project, settings, auth_manager, server  # noqa: F811
):
    from danaus.ui.ai_dialog import AiDialog

    Handler.status, Handler.payload = 401, b'{"error":{"message":"nope"}}'
    settings.connection_mode = MODE_OWN_KEY
    settings.anthropic_url = server
    secrets.store(secrets.ANTHROPIC, KEY, settings)
    dialog = AiDialog(story, "", qgis_parent, settings)
    assert wait_for(lambda: dialog.context_text is not None)
    dialog._send()
    assert wait_for(lambda: dialog.task is None)
    assert "didn't accept this API key" in dialog.status.text()
    assert dialog.send_button.isEnabled()
    secrets.remove(secrets.ANTHROPIC, settings)
