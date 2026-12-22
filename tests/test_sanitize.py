# SPDX-License-Identifier: GPL-2.0-or-later
import pytest

from danaus.core.sanitize import clean_html, plain_text, safe_url


@pytest.mark.parametrize(
    "dirty",
    [
        "<script>alert(1)</script>",
        "<SCRIPT SRC=//x.example/a.js></SCRIPT>",
        "<img src=x onerror=alert(1)>",
        "<svg onload=alert(1)><circle/></svg>",
        "<iframe src=javascript:alert(1)></iframe>",
        "<style>body{display:none}</style>",
        "<math><mi>x</mi></math>",
        "<template><script>alert(1)</script></template>",
        "<p onclick=alert(1) style='position:fixed'>x</p>",
        '<a href="javascript:alert(1)">x</a>',
        '<a href="JaVaScRiPt:alert(1)">x</a>',
        '<a href="java\tscript:alert(1)">x</a>',
        '<a href="&#106;avascript:alert(1)">x</a>',
        '<a href=" javascript:alert(1)">x</a>',
        '<a href="data:text/html,<script>alert(1)</script>">x</a>',
        '<a href="vbscript:msgbox(1)">x</a>',
        "<scr<script>ipt>alert(1)</scr</script>ipt>",
        "<<script>script>alert(1)<</script>/script>",
    ],
)
def test_injection_is_removed(dirty):
    out = clean_html(dirty).lower()
    assert "<script" not in out
    assert "onerror" not in out and "onload" not in out and "onclick" not in out
    assert "javascript:" not in out.replace("alert(1)", "") or "<a" not in out
    assert "<iframe" not in out and "<svg" not in out and "<style" not in out
    assert "href" not in out


def test_allowed_markup_survives():
    html = '<h2>A</h2><p><strong>b</strong> <em>c</em></p><ul><li>d</li></ul>'
    assert clean_html(html) == html


def test_links_keep_safe_urls_and_gain_rel():
    out = clean_html('<a href="https://afina.example/a?b=1&c=2" target="_blank">x</a>')
    assert out == (
        '<a href="https://afina.example/a?b=1&amp;c=2" rel="noopener noreferrer">x</a>'
    )
    assert 'href="mailto:a@b.example"' in clean_html('<a href="mailto:a@b.example">m</a>')


def test_unsafe_link_keeps_text_and_balance():
    assert clean_html('<p><a href="javascript:x">t</a> u</p>') == "<p>t u</p>"


def test_qt_rich_text_becomes_plain_tags():
    qt = (
        '<!DOCTYPE HTML><html><head><style>p{}</style></head><body style="font-size:9pt">'
        '<p style="margin:0"><span style=" font-weight:700;">bold</span> and '
        '<span style=" font-style:italic;">it</span></p></body></html>'
    )
    assert clean_html(qt) == "<p><strong>bold</strong> and <em>it</em></p>"


def test_unknown_tags_keep_text_and_old_tags_rename():
    assert clean_html("<div><b>x</b></div>") == "<strong>x</strong>"
    assert clean_html("<h1>t</h1>") == "<h2>t</h2>"


def test_unclosed_tags_are_closed():
    assert clean_html("<p><strong>x") == "<p><strong>x</strong></p>"


def test_text_is_escaped():
    assert clean_html("a &lt;script&gt; b") == "a &lt;script&gt; b"
    assert plain_text('<b>"x"</b>') == "&lt;b&gt;&quot;x&quot;&lt;/b&gt;"


def test_safe_url():
    assert safe_url("https://a.example") == "https://a.example"
    assert safe_url("/relative") == ""
    assert safe_url("") == ""
