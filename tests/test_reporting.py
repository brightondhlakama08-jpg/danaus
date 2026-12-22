# SPDX-License-Identifier: GPL-2.0-or-later
"""Partner reporting against a local stand-in for the AFINA API."""

import json
import zipfile
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from qgis.core import QgsVectorLayer
from qgis.PyQt.QtWidgets import QMessageBox

from danaus import roles
from danaus.account import api
from danaus.account.task import qgis_transport
from danaus.core import secrets
from danaus.core.model import AudioTrack, Chapter, Draft, Image, Intro, MapView, Story
from danaus.field import consent, survey
from danaus.reporting import forms
from danaus.ui import account_window
from danaus.ui.reporting_dialog import FORM, NOT_OPEN, REPORTS, REVIEW, SIGN_IN, ReportingDialog

from .fake_afina import CODE, TEMPLATE, TOKEN, FakeAfina
from .test_export import SCHEMA, wait_for
from .test_field_data import PHOTOS, REFUSED, WATER

EMAIL = "partner@example.org"
ALLOWED = PHOTOS / "WP-203_protected_well.jpg"
SECRET = "Do not send this"


@pytest.fixture
def afina():
    server = FakeAfina()
    yield server
    server.close()


@pytest.fixture
def points(project):
    """The survey as a layer, with columns nobody asked for, such as who collected it."""
    data = survey.read(str(WATER))
    layer = survey.to_layer(data, data.rows[3:7], "water_points")
    project.addMapLayer(layer)
    roles.set_role(layer, roles.POINTS)
    return layer


@pytest.fixture
def story(points):
    chapter = Chapter(
        title="Ward 2 this quarter", body_html="<p>We repaired four wells.</p>",
        view=MapView(31.8, -18.9, 32.1, -18.7, "EPSG:4326", 1e5, layers=[points.id()]),
        image=Image(path=str(ALLOWED), alt="A protected well"), notes=SECRET,
        audio=[AudioTrack(kind="narration", path=SECRET)],
        drafts=[Draft(target="body_html", text=SECRET)])
    out = Story(intro=Intro(title="Private title"), chapters=[chapter, Chapter(title=SECRET)])
    out.closing.contact = SECRET
    return out


@pytest.fixture
def open_dialog(afina, story, settings, auth_manager, qgis_parent, project, monkeypatch):
    settings.afina_api_url = afina.url
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: said.append(a[2]))
    made = []

    def add_chapter(title, notes):
        story.chapters.append(Chapter(title=title, notes=notes))
        return story.chapters[-1].id

    def make():
        dialog = ReportingDialog(lambda: story, add_chapter, qgis_parent, project, settings)
        dialog.said = said
        made.append(dialog)
        return dialog

    yield make
    for dialog in made:
        dialog.done(0)
    secrets.remove(secrets.ACCOUNT, settings)


def settle(dialog):
    assert wait_for(lambda: dialog.task is None and dialog.job is None)


def sign_in(dialog):
    dialog.email.setText(EMAIL)
    dialog.code_button.click()
    settle(dialog)
    dialog.code.setText(CODE)
    dialog.sign_in_button.click()
    settle(dialog)
    settle(dialog)


def fill(dialog, story, points):
    """Everything the template asks for."""
    dialog.chapter.setCurrentIndex(dialog.chapter.findData(story.chapters[0].id))
    dialog.editors["wells"].setText("4")
    dialog.editors["ward"].setCurrentIndex(2)
    combo = dialog.layer_combos["points"]
    combo.setCurrentIndex(combo.findData(points.id()))


def open_form(dialog):
    sign_in(dialog)
    dialog.open_button.click()
    settle(dialog)
    assert dialog.pages.currentIndex() == FORM


def to_review(dialog, story, points):
    open_form(dialog)
    fill(dialog, story, points)
    dialog.next_button.click()
    settle(dialog)
    assert dialog.pages.currentIndex() == REVIEW, dialog.status.text()


# Signing in -------------------------------------------------------------------------------

def test_without_a_server_it_says_so_and_sends_nothing(qgis_parent, settings, story, project):
    dialog = ReportingDialog(lambda: story, None, qgis_parent, project, settings)
    assert dialog.pages.currentIndex() == NOT_OPEN
    assert dialog.task is None


def test_signing_in_keeps_the_token_in_the_authentication_manager(open_dialog, settings, project,
                                                                  tmp_path, afina):
    dialog = open_dialog()
    assert dialog.pages.currentIndex() == SIGN_IN and not dialog.sign_in_button.isEnabled()
    sign_in(dialog)
    assert dialog.pages.currentIndex() == REPORTS and dialog.list.count() == 2
    assert secrets.read(secrets.ACCOUNT, settings) == TOKEN
    path = tmp_path / "p.qgz"
    project.write(str(path))
    with zipfile.ZipFile(path) as z:
        saved = b"".join(z.read(n) for n in z.namelist())
    assert TOKEN.encode() not in saved and EMAIL.encode() not in saved
    again = open_dialog()  # no second sign-in
    settle(again)
    assert again.list.count() == 2


def test_a_wrong_code_shows_the_servers_words(open_dialog, settings):
    dialog = open_dialog()
    dialog.email.setText(EMAIL)
    dialog.ask_code()
    settle(dialog)
    dialog.code.setText("000000")
    dialog.sign_in()
    settle(dialog)
    assert dialog.status.text() == "That code is wrong or has expired."
    assert not secrets.has_secret(secrets.ACCOUNT, settings)


def test_an_expired_token_is_forgotten(open_dialog, settings, auth_manager):
    secrets.store(secrets.ACCOUNT, "an-old-token", settings)
    dialog = open_dialog()
    settle(dialog)
    assert dialog.pages.currentIndex() == SIGN_IN
    assert "sign in again" in dialog.status.text()
    assert not secrets.has_secret(secrets.ACCOUNT, settings)


def test_signing_out_forgets_the_token_even_offline(open_dialog, settings, afina):
    dialog = open_dialog()
    sign_in(dialog)
    afina.fail_next = (500, b"oops")
    dialog.sign_out_button.click()
    settle(dialog)
    assert dialog.pages.currentIndex() == SIGN_IN and not dialog.api.token
    assert not secrets.has_secret(secrets.ACCOUNT, settings)


# Filling in and submitting ----------------------------------------------------------------

def test_the_form_says_what_is_missing(open_dialog, story, points):
    dialog = open_dialog()
    open_form(dialog)
    assert not dialog.next_button.isEnabled()
    assert "Water points repaired: this needs an answer." in dialog.todo.text()
    fill(dialog, story, points)
    assert dialog.next_button.isEnabled(), dialog.todo.text()
    dialog.editors["wells"].setText("four")
    assert "type a number" in dialog.todo.text() and not dialog.next_button.isEnabled()


def test_nothing_is_uploaded_until_submit(open_dialog, story, points, afina):
    dialog = open_dialog()
    to_review(dialog, story, points)
    assert afina.uploads() == []
    text = "\n".join(dialog.review_lines)
    assert "Ward 2 this quarter" in text and "wp_name, status" in text and "4 places" in text
    dialog.submit_button.click()
    settle(dialog)
    settle(dialog)
    assert len(afina.uploads()) == 1 and "was sent" in dialog.said[0]
    assert "Sent, waiting for review" in dialog.list.item(0).text()


def test_only_what_was_shown_is_sent(open_dialog, story, points, afina):
    dialog = open_dialog()
    to_review(dialog, story, points)
    dialog.submit()
    settle(dialog)
    sent = afina.received[0]
    text = json.dumps(sent)
    assert SECRET not in text and "Private title" not in text
    assert "hopewells_enum" not in text and "enum1" not in text  # who collected it
    assert str(PHOTOS.name) + "/" not in text and ALLOWED.name not in text
    assert points.id() not in text
    features = sent["layers"][0]["geojson"]["features"]
    assert {k for f in features for k in f["properties"]} == {"wp_name", "status"}
    assert sent["values"] == {"wells": 4, "ward": "Ward 2"}
    chapter = Draft202012Validator(
        {**SCHEMA["properties"]["chapters"]["items"], "$defs": SCHEMA.get("$defs", {})})
    assert not list(chapter.iter_errors(sent["chapter"]))


def test_comments_come_back_and_the_report_can_be_sent_again(open_dialog, story, points, afina):
    dialog = open_dialog()
    to_review(dialog, story, points)
    dialog.submit()
    settle(dialog)
    settle(dialog)
    afina.comment("Which <b>month</b>?", "wells")
    dialog.refresh_button.click()
    settle(dialog)
    assert "Changes asked for" in dialog.list.item(0).text()
    dialog.open_report()
    settle(dialog)
    assert "Which <b>month</b>?" in dialog.comment_labels[0].text()  # shown as typed, not HTML
    assert "Water points repaired" in dialog.comment_labels[0].text()
    assert dialog.editors["wells"].text() == "4"
    dialog.editors["wells"].setText("5")
    dialog.next_button.click()
    settle(dialog)
    dialog.submit()
    settle(dialog)
    assert [p["replaces_version"] for p in afina.received] == [None, 1]
    assert afina.received[1]["values"]["wells"] == 5


def test_a_retry_after_a_failure_cannot_send_twice(open_dialog, story, points, afina):
    dialog = open_dialog()
    to_review(dialog, story, points)
    afina.fail_next = (503, b"<html>gateway</html>")
    dialog.submit()
    settle(dialog)
    assert dialog.pages.currentIndex() == REVIEW and "try again later" in (
        dialog.status.text().lower())
    dialog.submit()
    settle(dialog)
    keys = {r[2]["idempotency-key"] for r in afina.uploads()}
    assert len(afina.uploads()) == 2 and len(keys) == 1 and len(afina.received) == 1


def test_the_servers_corrections_name_the_question(open_dialog, story, points, afina):
    dialog = open_dialog()
    to_review(dialog, story, points)
    afina.fail_next = (422, json.dumps({"error": {
        "message": "Check one answer.",
        "fields": [{"id": "wells", "message": "That is more than there are."}]}}).encode())
    dialog.submit()
    settle(dialog)
    assert dialog.pages.currentIndex() == FORM
    assert "Water points repaired: That is more than there are." in dialog.status.text()


def test_answers_are_kept_in_the_project(open_dialog, story, points):
    dialog = open_dialog()
    open_form(dialog)
    fill(dialog, story, points)
    dialog.reject()
    again = open_dialog()
    settle(again)
    again.open_report()
    settle(again)
    assert again.editors["wells"].text() == "4" and again.next_button.isEnabled()


def test_a_chapter_can_be_added_from_the_template(open_dialog, story):
    dialog = open_dialog()
    open_form(dialog)
    dialog.new_chapter_button.click()
    assert story.chapters[-1].title == "Our ward this quarter"
    assert dialog.chapter.currentData() == story.chapters[-1].id


def test_an_approved_report_cannot_be_sent(open_dialog, afina):
    afina.template["status"] = "approved"
    dialog = open_dialog()
    open_form(dialog)
    assert "approved" in dialog.todo.text() and not dialog.next_button.isEnabled()


def test_a_photo_marked_no_cannot_be_submitted(open_dialog, story, points, project):
    consent.remember([REFUSED], str(WATER), project)
    story.chapters[0].image.path = str(PHOTOS / REFUSED)
    dialog = open_dialog()
    open_form(dialog)
    fill(dialog, story, points)
    assert "marked no for consent" in dialog.todo.text()
    assert not dialog.next_button.isEnabled()
    dialog.review()
    assert dialog.job is None and dialog.package is None


def test_leads_open_the_programme_story(open_dialog, afina, monkeypatch):
    opened = []
    monkeypatch.setattr(account_window.QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toString()))
    dialog = open_dialog()
    sign_in(dialog)
    assert dialog.story_button.isHidden()
    dialog.list.setCurrentRow(1)
    assert not dialog.story_button.isHidden() and not dialog.open_button.isEnabled()
    dialog.story_button.click()
    settle(dialog)
    assert opened == [f"{afina.url}/story/abc"]


def test_closing_while_busy_is_safe(open_dialog):
    dialog = open_dialog()
    dialog.email.setText(EMAIL)
    dialog.ask_code()
    dialog.reject()
    assert dialog.task is None


# The rules for a report -------------------------------------------------------------------

def test_layers_must_fit_the_template(project, points, story):
    template = forms.template_from(TEMPLATE)
    answers = forms.Answers(story.chapters[0].id, {"wells": "4", "ward": "Ward 1"},
                            {"points": points.id()})

    def said():
        return [p.sentence() for p in
                forms.problems(template, answers, story.chapters[0], project)]

    assert said() == []
    points.setName("GBV shelters")
    assert "people need kept hidden" in said()[0]
    points.setName("water_points")
    template.layers[0].columns.append("depth")
    assert said() == ["Water points: the layer water_points has no column called depth."]
    area = QgsVectorLayer("Polygon?crs=EPSG:4326", "Area", "memory")
    project.addMapLayer(area)
    answers.layers["points"] = area.id()
    assert said() == ["Water points: this layer is the wrong kind."]
    story.chapters[0].body_html = "<p>" + "word " * 61 + "</p>"
    assert "The limit is 60" in said()[0]


@pytest.mark.parametrize("kind, text, value", [
    ("number", "4", 4), ("number", "4,5", 4.5), ("number", " ", None),
    ("date", "2026-03-04", "2026-03-04"), ("text", " Yes ", "Yes")])
def test_answers_get_their_type(kind, text, value):
    assert forms.value_of(forms.Question("a", "A", kind), text) == value


@pytest.mark.parametrize("kind, text", [
    ("number", "four"), ("number", "nan"), ("date", "4 March"), ("choice", "Ward 9")])
def test_bad_answers_are_refused(kind, text):
    with pytest.raises(ValueError):
        forms.value_of(forms.Question("a", "A", kind, options=["Ward 1"]), text)


def test_a_malformed_template_is_read_as_far_as_possible():
    template = forms.template_from({
        "id": "t", "fields": [None, {"label": "no id"}, {"id": "a", "type": "magic"}],
        "layers": [{"id": "l", "geometry": "blob"}], "submission": [], "chapter": "x"})
    assert [q.type for q in template.questions] == ["text"]
    assert template.layers[0].geometry == "any" and template.submitted_version is None


# The client -------------------------------------------------------------------------------

@pytest.mark.parametrize("url, safe", [
    ("https://api.example.org", True), ("http://127.0.0.1:80", True), ("http://localhost", True),
    ("http://api.example.org", False), ("[AFINA API URL]", False), ("", False),
    ("file:///etc", False), ("ftp://localhost", False), ("http://localhost.evil.org", False),
    ("https://", False)])
def test_only_https_or_this_computer(url, safe):
    assert api.is_safe_address(url) is safe


def test_an_unsafe_address_is_never_contacted():
    def transport(*args):
        raise AssertionError("contacted")

    with pytest.raises(api.ApiError) as err:
        api.Api("http://api.example.org", transport, TOKEN).send(api.templates())
    assert err.value.kind == api.NOT_SET_UP


@pytest.mark.parametrize("status, kind", [
    (0, api.OFFLINE), (401, api.SIGNED_OUT), (403, api.NOT_ALLOWED), (404, api.NOT_FOUND),
    (409, api.CONFLICT), (413, api.TOO_LARGE), (422, api.REJECTED), (429, api.RATE_LIMIT),
    (500, api.BUSY), (302, api.UNEXPECTED)])
def test_every_failure_has_a_plain_sentence(status, kind):
    client = api.Api("https://a.org", lambda *a: (status, {}, b"<html>"), TOKEN)
    with pytest.raises(api.ApiError) as err:
        client.send(api.templates())
    assert err.value.kind == kind and str(err.value).endswith(".")


def test_a_reply_that_is_not_json_is_unexpected():
    client = api.Api("https://a.org", lambda *a: (200, {}, b"<html>"), TOKEN)
    with pytest.raises(api.ApiError) as err:
        client.send(api.templates())
    assert err.value.kind == api.UNEXPECTED


def test_the_token_does_not_follow_a_redirect(afina, qgis_app):
    other = FakeAfina()
    try:
        afina.redirect_to = f"{other.url}/api/reporting/templates"
        client = api.Api(afina.url, qgis_transport(10), TOKEN)
        with pytest.raises(api.ApiError):
            client.send(api.templates())
        assert afina.requests[0][2]["authorization"] == f"Bearer {TOKEN}"
        assert all("authorization" not in r[2] for r in other.requests)
    finally:
        other.close()


def test_offline_is_a_calm_message(qgis_app):
    with pytest.raises(api.ApiError) as err:
        api.Api("http://127.0.0.1:9", qgis_transport(5), TOKEN).send(api.templates())
    assert err.value.kind == api.OFFLINE and "Nothing was lost" in str(err.value)


def test_the_plugin_never_checks_a_licence():
    """The server decides. Only plan.py may read the plan or credits, and only one window,
    Your account, may use what it read."""
    root = Path(api.__file__).resolve().parent.parent
    readers, users = set(), set()
    for path in root.rglob("*.py"):
        code = path.read_text(encoding="utf-8")
        if '"plan"' in code or ('"credits"' in code and path.name != "story_format.py"):
            readers.add(path.name)
        if "account_from" in code:
            users.add(path.name)
    assert readers == {"plan.py"}
    assert users == {"plan.py", "account_dialog.py"}
