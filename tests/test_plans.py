# SPDX-License-Identifier: GPL-2.0-or-later
"""Plans, hosted stories, premium themes and AI voices, against the local stand-in."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from qgis.PyQt.QtWidgets import QMessageBox

from danaus.account import api, moments
from danaus.account.plan import NAMES, account_from, plan_name
from danaus.core import secrets
from danaus.core.model import AudioTrack
from danaus.field import consent
from danaus.themes.library import ThemeLibrary
from danaus.themes.package import bundled_themes, pack
from danaus.ui import account_window
from danaus.ui.account_dialog import AccountDialog
from danaus.ui.account_window import NOT_OPEN, SIGN_IN
from danaus.ui.online_dialog import ONLINE, OnlineDialog
from danaus.ui.publish_dialog import PublishDialog
from danaus.ui.reporting_dialog import ReportingDialog
from danaus.ui.sound_tab import AI_VOICE, SoundTab
from danaus.ui.theme_store import ThemeStoreDialog
from danaus.ui.upgrade_dialog import UpgradeDialog
from danaus.ui.voice_dialog import VoiceDialog

from .fake_afina import TOKEN, FakeAfina
from .test_export import SCHEMA, wait_for
from .test_field_data import PHOTOS, REFUSED, WATER
from .test_reporting import SECRET, points, settle, story  # noqa: F401 (fixtures)

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)


@pytest.fixture
def afina():
    server = FakeAfina()
    yield server
    server.close()


@pytest.fixture
def upgrades(monkeypatch):
    """Every upgrade message shown. answer: what the user presses."""
    shown = []

    def run(dialog):
        shown.append(dialog)
        if shown_answer["instead"]:
            dialog._carry_on()

    shown_answer = {"instead": False}
    monkeypatch.setattr(UpgradeDialog, "exec", run)
    shown_list = type("Shown", (list,), {})
    out = shown_list()
    out.answer = shown_answer
    out.dialogs = shown
    return out


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(account_window.QDesktopServices, "openUrl",
                        lambda url: urls.append(url.toString()))
    return urls


@pytest.fixture
def signed_in(afina, settings, auth_manager, qgis_parent):
    """Make windows for someone who is already signed in."""
    settings.afina_api_url = afina.url
    secrets.store(secrets.ACCOUNT, TOKEN, settings)
    made = []

    def make(kind, *args, **more):
        dialog = kind(*args, parent=qgis_parent, settings=settings, **more)
        dialog.job = getattr(dialog, "job", None)
        made.append(dialog)
        settle(dialog)
        return dialog

    yield make
    for dialog in made:
        dialog.done(0)
    secrets.remove(secrets.ACCOUNT, settings)


def press_publish(dialog):
    dialog.publish_button.click()
    # check, build, then upload: each starts the next
    assert wait_for(lambda: dialog.task is None and dialog.job is None, 30)


def uploads(afina):
    return [r for r in afina.requests if r[:2] == ("POST", "/api/stories")]


# The account ------------------------------------------------------------------------------

@pytest.mark.parametrize("plan", list(NAMES))
def test_every_plan_has_a_name(plan):
    account = account_from({"plan": plan})
    assert account.lines(str, NOW)[0] == f"Your plan: {NAMES[plan]}"


def test_a_plan_added_later_still_reads_well():
    assert plan_name("city_council") == "City council"
    assert plan_name("") == "Free"


@pytest.mark.parametrize("ends, days", [
    ("2027-01-05T12:00:00Z", 14), ("2026-12-22T13:00:00Z", 1), ("2026-12-22T11:00:00Z", 0),
    ("2026-12-24T12:00:00", 2), ("soon", 0), (None, 0)])
def test_the_trial_counts_down_and_ends(ends, days):
    account = account_from({"plan": "free", "trial": {"plan": "pro", "ends_at": ends}})
    assert account.trial_days(NOW) == days
    said = " ".join(account.lines(str, NOW))
    assert ("Pro trial" in said) == bool(days)
    if days:
        assert "you're on Free, and you keep everything you made" in said


@pytest.mark.parametrize("odd", [
    {}, {"plan": None, "trial": "x", "stories": [], "organisations": {}, "credits": "many"},
    {"credits": True, "stories": {"online": -1}}])
def test_an_odd_account_is_read_without_guessing(odd):
    account = account_from(odd)
    assert account.lines(str, NOW) == ["Your plan: Free"]


def test_your_account_shows_what_the_server_says(signed_in, afina):
    afina.me["trial"] = {"plan": "pro", "ends_at": "2099-01-01T00:00:00Z"}
    dialog = signed_in(AccountDialog)
    said = dialog.lines.text()
    assert "Your plan: Free" in said and "Pro trial" in said
    assert "Stories online: 1 of 1" in said and "AI credits left: 5" in said
    assert "Hope Wells" in said and "Tariro M." in dialog.who.text()


def test_signed_out_windows_ask_for_sign_in_first(afina, settings, auth_manager, qgis_parent):
    settings.afina_api_url = afina.url
    for kind in (AccountDialog, ThemeStoreDialog):
        dialog = kind(parent=qgis_parent, settings=settings)
        assert dialog.pages.currentIndex() == SIGN_IN
        dialog.done(0)
    assert afina.requests == []


def test_without_a_server_every_window_says_so(settings, qgis_parent, story, project):  # noqa: F811
    made = [
        AccountDialog(qgis_parent, settings), ThemeStoreDialog(None, qgis_parent, settings),
        VoiceDialog("Hello", "en", qgis_parent, settings),
        OnlineDialog(story, qgis_parent, project, settings)]
    for dialog in made:
        assert dialog.pages.currentIndex() == NOT_OPEN
        dialog.done(0)


# The upgrade message ------------------------------------------------------------------------

@pytest.mark.parametrize("feature", list(moments.MOMENTS))
def test_each_moment_explains_and_links_to_the_plans(feature, qgis_parent, monkeypatch):
    from danaus.ui import upgrade_dialog

    urls = []
    monkeypatch.setattr(upgrade_dialog.QDesktopServices, "openUrl",
                        lambda url: urls.append(url.toString()))
    error = api.ApiError(api.PLAN, "No.", feature=feature, plans=["pro"])
    dialog = UpgradeDialog(error, "https://afina.example/pricing", qgis_parent)
    assert dialog.windowTitle() == moments.MOMENTS[feature].title
    assert dialog.about.text() and "{" not in dialog.about.text()
    assert dialog.plans.text() == "Included in: Pro"
    assert "still save and export" in dialog.safe.text()
    dialog.plans_button.click()
    assert urls == ["https://afina.example/pricing"]
    dialog.deleteLater()


def test_a_feature_added_later_uses_the_servers_words(qgis_parent):
    error = api.ApiError(api.PLAN, "Video needs Pro.", feature="video")
    dialog = UpgradeDialog(error, "https://afina.example/pricing", qgis_parent)
    assert dialog.about.text() == "Video needs Pro." and dialog.plans.isHidden()
    dialog.deleteLater()


def test_a_plain_refusal_is_not_an_upgrade_message():
    def reply(status, error):
        return api._error(status, json.dumps({"error": error}).encode())

    assert reply(403, {"code": "role", "message": "Ask your lead."}).kind == api.NOT_ALLOWED
    assert reply(500, {"code": "plan_required"}).kind == api.BUSY
    found = reply(403, {"code": "plan_required", "feature": "password", "plans": ["pro"]})
    assert (found.kind, found.feature, found.plans) == (api.PLAN, "password", ["pro"])


# Hosted stories -----------------------------------------------------------------------------

@pytest.fixture
def online(signed_in, story, project):  # noqa: F811
    story.chapters = story.chapters[:1]
    story.chapters[0].audio = []
    story.closing.contact = ""

    def make():
        return signed_in(OnlineDialog, story, project=project)

    return make


def test_nothing_is_uploaded_before_publish(online, afina):
    dialog = online()
    assert dialog.pages.currentIndex() == ONLINE and "Not online yet" in dialog.where.text()
    dialog.badge.setChecked(False)
    dialog.protect.setChecked(True)
    dialog.password.setText("secret-word")
    assert [r[:2] for r in afina.requests] == [("GET", f"/api/stories/{dialog.story.id}")]


def test_a_free_story_is_published_with_the_badge(online, afina, story, upgrades):  # noqa: F811
    dialog = online()
    press_publish(dialog)
    assert dialog.address.text() == afina.stories[story.id]["url"], dialog.status.text()
    assert "online" in dialog.status.text() and not upgrades.dialogs
    sent = afina.contents[story.id]
    assert sent["badge"] is True and sent["story"]["story"]["badge"] is True
    assert sent["password"] == {"mode": "none"} and "--ng-ink" in sent["theme_css"]
    Draft202012Validator(SCHEMA).validate(sent["story"])
    text = json.dumps(sent)
    assert SECRET not in text  # private notes and AI drafts
    assert str(PHOTOS.parent) not in text and str(Path.home()) not in text


def test_taking_the_badge_off_asks_before_anything_is_built(online, afina, upgrades):
    dialog = online()
    dialog.badge.setChecked(False)
    dialog.publish_button.click()
    settle(dialog)
    assert [d.windowTitle() for d in upgrades.dialogs] == ["Publish without the badge"]
    assert not uploads(afina) and not dialog.badge.isChecked()
    assert dialog.publish_button.isEnabled()


def test_the_badge_message_offers_the_free_way(online, afina, story, upgrades):  # noqa: F811
    dialog = online()
    said = []
    dialog.badgeChanged.connect(said.append)
    dialog.badge.setChecked(False)
    upgrades.answer["instead"] = True
    dialog.publish_button.click()
    assert wait_for(lambda: story.id in afina.stories and dialog.task is None, 30)
    assert len(upgrades.dialogs) == 1 and said == [True]
    assert afina.stories[story.id]["badge"] is True


def test_a_paid_plan_publishes_without_the_badge(online, afina, story, upgrades):  # noqa: F811
    afina.features.add("no_badge")
    dialog = online()
    said = []
    dialog.badgeChanged.connect(said.append)
    dialog.badge.setChecked(False)
    press_publish(dialog)
    assert said == [False] and not upgrades.dialogs
    assert afina.contents[story.id]["story"]["story"]["badge"] is False


def test_a_refused_password_never_publishes_openly(online, afina, upgrades):
    dialog = online()
    dialog.protect.setChecked(True)
    dialog.password.setText("secret-word")
    upgrades.answer["instead"] = False
    dialog.publish_button.click()
    settle(dialog)
    shown = upgrades.dialogs[0]
    assert shown.windowTitle() == "Ask readers for a password"
    assert shown.instead_button.isHidden()  # the free way would let anyone read it
    assert not uploads(afina) and dialog.protect.isChecked()


def test_the_password_is_sent_once_and_kept_nowhere(online, afina, story, project, settings):  # noqa: F811
    afina.features.add("password")
    dialog = online()
    dialog.protect.setChecked(True)
    dialog.password.setText("abc")
    press_publish(dialog)
    assert not uploads(afina) and "6 characters" in dialog.status.text()
    dialog.password.setText("secret-word")
    press_publish(dialog)
    assert afina.contents[story.id]["password"] == {"mode": "set", "value": "secret-word"}
    assert dialog.password.text() == ""
    assert "secret-word" not in json.dumps(afina.contents[story.id]["story"])
    press_publish(dialog)  # an update without typing it again keeps it
    assert afina.contents[story.id]["password"] == {"mode": "keep"}
    dialog.protect.setChecked(False)
    press_publish(dialog)
    assert afina.contents[story.id]["password"] == {"mode": "none"}


def test_updating_keeps_the_link_and_the_version_moves_on(online, afina, story):  # noqa: F811
    dialog = online()
    press_publish(dialog)
    first = dialog.address.text()
    again = online()
    assert again.address.text() == first and again.publish_button.text() == "Update it"
    press_publish(again)
    assert again.address.text() == first and afina.stories[story.id]["version"] == 2
    press_publish(dialog)  # still open on the older version
    assert "newer version" in dialog.status.text() and afina.stories[story.id]["version"] == 2


def test_taking_it_offline_asks_first(online, afina, story, monkeypatch):  # noqa: F811
    dialog = online()
    press_publish(dialog)
    buttons = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "question", lambda *a: buttons.No)
    dialog.down_button.click()
    assert story.id in afina.stories
    monkeypatch.setattr(QMessageBox, "question", lambda *a: buttons.Yes)
    dialog.down_button.click()
    settle(dialog)
    assert story.id not in afina.stories and dialog.link_box.isHidden()


def test_too_large_is_said_before_uploading(online, afina):
    afina.max_bytes = 1000
    dialog = online()
    press_publish(dialog)
    assert "over the limit" in dialog.status.text() and not uploads(afina)


def test_rejected_content_names_the_chapter(online, afina, story, monkeypatch):  # noqa: F811
    dialog = online()
    send = dialog._send

    def reject(hosted):
        afina.fail_next = (422, json.dumps({"error": {
            "message": "One chapter can't be published.",
            "fields": [{"id": story.chapters[0].id, "message": "Links to a blocked site."}]}
        }).encode())
        send(hosted)

    monkeypatch.setattr(dialog, "_send", reject)
    press_publish(dialog)
    assert dialog.status.text() == (
        "One chapter can't be published.\nWard 2 this quarter: Links to a blocked site.")


def test_a_retry_after_a_dropped_upload_uses_the_same_key(online, afina, story, monkeypatch):  # noqa: F811
    dialog = online()
    send, asked = dialog._send, []

    def drop_first(hosted):
        if not asked:
            afina.fail_next = (503, b"")
        send(hosted)

    monkeypatch.setattr(dialog, "_send", drop_first)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: (
        asked.append(a[2]), QMessageBox.StandardButton.Yes)[1])
    dialog.publish_button.click()
    assert wait_for(lambda: story.id in afina.stories and dialog.task is None, 30)
    keys = [r[2]["idempotency-key"] for r in uploads(afina)]
    assert len(asked) == 1 and len(keys) == 2 and keys[0] == keys[1]


def test_a_photo_marked_no_cannot_be_published_online(online, afina, story, project):  # noqa: F811
    consent.remember([REFUSED], str(WATER), project)
    story.chapters[0].image.path = str(PHOTOS / REFUSED)
    dialog = online()
    press_publish(dialog)
    assert "consent" in dialog.status.text()
    assert not [r for r in afina.requests if r[0] == "POST"]


def test_statistics_and_invitations_ask_the_server(online, afina, upgrades, opened):
    dialog = online()
    press_publish(dialog)
    for button, feature in ((dialog.stats_button, moments.STATISTICS),
                            (dialog.invite_button, moments.EDITOR)):
        button.click()
        settle(dialog)
        assert upgrades.dialogs[-1].windowTitle() == moments.MOMENTS[feature].title
        afina.features.add(feature)
        button.click()
        settle(dialog)
        assert opened[-1] == f"{afina.url}/page/{feature}"
    assert len(upgrades.dialogs) == 2


def test_leads_reach_exports_and_invitations(signed_in, afina, upgrades, opened, story, project):  # noqa: F811
    dialog = signed_in(ReportingDialog, lambda: story, None, project=project)
    assert dialog.lead_box.isHidden()  # the first report is a partner's
    dialog.list.setCurrentRow(1)
    assert not dialog.lead_box.isHidden()
    for feature, button in dialog.lead_buttons.items():
        button.click()
        settle(dialog)
        assert upgrades.dialogs[-1].windowTitle() == moments.MOMENTS[feature].title
    afina.features.add(moments.DONOR_PDF)
    dialog.lead_buttons[moments.DONOR_PDF].click()
    settle(dialog)
    assert opened == [f"{afina.url}/page/donor_pdf"]


# Free work never depends on any of this ----------------------------------------------------

def test_saving_a_story_works_signed_out_and_asks_nobody(story, project, settings, qgis_parent,  # noqa: F811
                                                         tmp_path, upgrades, afina):
    story.chapters = story.chapters[:1]
    story.chapters[0].audio = []
    settings.afina_api_url = afina.url
    dialog = PublishDialog(story, qgis_parent, settings, project)
    dialog.run(str(tmp_path / "story.html"))
    assert wait_for(lambda: dialog.job is None, 30)
    assert (tmp_path / "story.html").exists() and not upgrades.dialogs
    assert afina.requests == []
    dialog.deleteLater()


# Premium themes ------------------------------------------------------------------------------

@pytest.fixture
def premium(tmp_path, afina):
    """A made-up premium theme, packed the way AFINA would."""
    source = bundled_themes()[0]
    import shutil

    folder = tmp_path / "source"
    shutil.copytree(source.root, folder)
    data = json.loads((folder / "theme.json").read_text(encoding="utf-8"))
    data.update(id="test-premium", name="Test Premium", tier="premium")
    (folder / "theme.json").write_text(json.dumps(data), encoding="utf-8")
    package = pack(folder, tmp_path / "t.danaus-theme")
    afina.theme = {"package": Path(package).read_bytes(), "info": {
        "id": "test-premium", "name": "Test Premium", "version": data["version"],
        "description": "For tests."}}
    return ThemeLibrary(tmp_path / "themes")


def test_a_premium_theme_arrives_only_when_the_server_agrees(signed_in, afina, premium, upgrades):
    dialog = signed_in(ThemeStoreDialog, premium)
    assert dialog.list.item(0).text().startswith("Test Premium")
    dialog.add_button.click()
    settle(dialog)
    assert upgrades.dialogs[0].windowTitle() == "Use a premium theme"
    assert not premium.has("test-premium")
    afina.features.add("premium_theme")
    dialog.add_button.click()
    settle(dialog)
    assert premium.has("test-premium") and dialog.installed == "test-premium"
    assert "added" in dialog.list.item(0).text() and not dialog.add_button.isEnabled()


def test_a_damaged_theme_is_not_installed(signed_in, afina, premium):
    afina.features.add("premium_theme")
    afina.theme["sha256"] = "0" * 64
    dialog = signed_in(ThemeStoreDialog, premium)
    dialog.add_button.click()
    settle(dialog)
    assert "damaged" in dialog.status.text() and not premium.has("test-premium")


def test_no_premium_theme_ships_in_the_plugin():
    assert {t.tier for t in bundled_themes()} == {"free"}


# AI voices -------------------------------------------------------------------------------------

def test_a_voice_over_is_heard_before_it_is_used(signed_in, afina, upgrades):
    dialog = signed_in(VoiceDialog, "The well works again.", "en")
    assert not [r for r in afina.requests if r[1] == "/api/voice-overs"]
    dialog.make_button.click()
    settle(dialog)
    assert upgrades.dialogs[0].windowTitle() == "Add an AI voice-over" and not dialog.path
    afina.features.add("voice_over")
    dialog.make_button.click()
    settle(dialog)
    path = Path(dialog.path)
    try:
        assert path.read_bytes() == b"ID3 test" and path.suffix == ".mp3"
        assert dialog.use_button.isEnabled() and "Listen" in dialog.status.text()
        assert afina.requests[-1][3] == {"text": "The well works again.", "language": "en"}
    finally:
        path.unlink()


def test_a_voice_over_needs_words_and_suggests_people_for_shona(signed_in):
    dialog = signed_in(VoiceDialog, "  ", "sn")
    assert not dialog.make_button.isEnabled() and not dialog.advice.isHidden()


def test_the_sound_tab_uses_the_voice_the_author_accepts(sample_story, qgis_parent, monkeypatch):
    def accept(dialog):
        dialog.path = "C:/voice/x.mp3"
        return dialog.DialogCode.Accepted

    monkeypatch.setattr(VoiceDialog, "exec", accept)
    chapter = sample_story.chapters[0]
    tab = SoundTab(chapter, "en", qgis_parent)
    tab.script.setPlainText("The well works again.")
    tab.rows["narration"].voice.click()
    assert tab.rows["narration"].name.text() == "AI voice"
    tab.save()
    track = next(t for t in chapter.audio if t.kind == "narration")
    assert isinstance(track, AudioTrack) and track.source == AI_VOICE and track.captions
    tab.deleteLater()
