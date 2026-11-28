"""Content equality and link compatibility for the native help reader, without a window."""
from dataclasses import FrozenInstanceError
from html.parser import HTMLParser
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

import markdown
import pytest

from module.docs import reader
from module.docs.catalog import DOCUMENTS, RELATED, SIDEBAR, current_version, source_for, website_url
from module.docs.formats import release_for_anchor, split_faq, version_content
from module.docs.links import classify_link
from module.docs.markup import list_indentation
from module.docs.model import (Break, Callout, CodeBlock, Details, Divider, Heading, Image, Link,
                               ListBlock, Paragraph, SettingPath, Status, Table, Text, block_spans,
                               block_text, inline_text, walk_blocks)
from module.docs.paths import desktop_paths
from module.docs.reader import load_document, load_file, localized_anchor, outline, resolve_anchor
from module.docs.state import changelog_is_new, mark_changelog_seen
from module.docs.support import QQ_GROUP_URL, support_actions
from module.localization.languages import LANGS
from module.navigation import parse_link
from module.search.documents import heading_pairs
from module.settings_registry import SETTINGS, find_setting

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "tests/fixtures/docs/reader.md"


class VisibleHTML(HTMLParser):
    """Independent oracle: HTML text nodes and image alt text in DOM reading order."""
    def __init__(self):
        super().__init__()
        self.parts = []
        self.headings = []
        self.level = 0
        self.start = 0

    def handle_starttag(self, tag, attrs):
        if re.fullmatch(r"h[1-6]", tag):
            self.level, self.start = int(tag[1]), len(self.parts)
        elif tag == "img":
            self.parts.append(dict(attrs).get("alt", ""))

    def handle_data(self, text):
        self.parts.append(text)

    def handle_endtag(self, tag):
        if self.level and tag == f"h{self.level}":
            self.headings.append((self.level, " ".join("".join(self.parts[self.start:]).split())))
            self.level = 0


def literal(block):
    if isinstance(block, Callout):
        return block.marker + inline_text(block.title) + "".join(map(literal, block.blocks))
    if isinstance(block, ListBlock):
        return "".join(literal(b) for item in block.items for b in item)
    if isinstance(block, Details):
        return inline_text(block.summary) + "".join(map(literal, block.blocks))
    return block_text(block)


def test_docsify_duplicates_current_language_and_round_trip(tmp_path, monkeypatch):
    path = tmp_path / "assets/docs/Tutorial.md"
    path.parent.mkdir(parents=True)
    path.write_text("# Title\n\n## 4. 中文（ABC） / word!\n\n## 4. 中文（ABC） / word!", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    doc = load_document("Tutorial")
    for i, h in enumerate(doc.toc):
        url = website_url(doc.id, h.anchor)
        web = parse_qs(urlsplit(urlsplit(url).fragment).query)["id"][0]
        assert web == "_4-中文（abc）-word" + ("-1" if i else "")
        assert classify_link(url, source_for(doc.id)).target == f"doc:Tutorial#{h.anchor}"
    assert doc.toc[-1].anchor.endswith("~2")


def test_version_directory_is_lazy_and_preserves_global_subheading_ids(tmp_path, monkeypatch):
    p = tmp_path / "Changelog.md"
    p.write_text("# 记录\n\n## v2.0-beta\n\n### 修复\n\n```text\n## example\n```\n\n## v1\n\n### 修复\n\n内容", encoding="utf-8")
    from module.docs import formats
    calls = []
    original = formats.prepare_article
    def counted(*args, **kwargs):
        calls.append(args[1])
        return original(*args, **kwargs)
    monkeypatch.setattr(formats, "prepare_article", counted)
    doc = load_file(p, doc_id="Changelog")
    assert not calls and [v.prerelease for v in doc.versions] == [True, False]
    assert "example" not in repr(doc.blocks) and [h.title for h in doc.toc] == ["v2.0-beta", "v1"]
    last = doc.versions[-1]
    assert release_for_anchor(doc, "修复~2") == last
    content = version_content(doc, last.anchor)
    assert len(calls) == 1 and "example" not in calls[0]
    assert content.blocks[0].anchor == "修复~2"
    assert version_content(doc, last) is version_content(doc, last.version) is content and len(calls) == 1
    assert version_content(doc, "missing") is None


def test_file_changes_failure_fallback_and_log(tmp_path, monkeypatch, caplog):
    p = tmp_path / "local.md"
    p.write_text("# Header\n\n## First", encoding="utf-8")
    doc = load_file(p)
    assert load_file(p) is doc
    p.write_text("# Header\n\n## Second heading", encoding="utf-8")
    assert load_file(p).toc[0].anchor == "second-heading"
    p.write_text("# 再次变化\n\n完整的 **原文**", encoding="utf-8")
    monkeypatch.setattr(reader.Builder, "content", lambda self: 1 / 0)
    failed = load_file(p)
    assert failed.degraded and block_text(failed.blocks[0]) == p.read_text(encoding="utf-8")
    assert load_file(p) is failed
    assert len([r for r in caplog.records if str(p) in r.message]) == 1
    assert load_file(tmp_path / "missing.md").degraded


@pytest.mark.parametrize("prefix,kind", [("Tip:", "tip"), ("重要：", "danger"), ("警告：", "warning"),
                                         ("危険：", "danger"), ("참고:", "info"), ("[!WARNING]", "warning")])
def test_callout_keywords_preserve_styling(tmp_path, prefix, kind):
    path = tmp_path / "s.md"
    path.write_text(f"# Test\n\n> {prefix} **Title!** Normal", encoding="utf-8")
    callout = load_file(path).blocks[-1]
    assert callout.kind == kind and inline_text(callout.title) == "Title!"
    assert block_text(callout.blocks[0]).strip() == "Normal"


def test_seen_version_install_upgrade_rollback_and_io_failure(tmp_path):
    file = tmp_path / "state/help.sqlite3"
    assert not changelog_is_new("v1", file) and file.is_file()
    assert changelog_is_new("v2", file) and changelog_is_new("v2", file)
    assert mark_changelog_seen("v2", file) and not changelog_is_new("v2", file)
    assert mark_changelog_seen("v1", file) and not changelog_is_new("v2", file)
    assert not changelog_is_new("v2", file / "bad") and not mark_changelog_seen("v2", file / "bad")
    file.write_bytes(b"damaged")
    assert not changelog_is_new("v2", file) and not mark_changelog_seen("v2", file)


def test_traditional_vocabulary_and_no_optional_renderer_dependencies():
    from opencc import OpenCC
    from module.docs.traditional import TRADITIONAL
    convert = OpenCC("s2twp").convert
    assert all(convert(word) == value for word, value in TRADITIONAL.items())
    subprocess.run([sys.executable, "-B", "-c", """
import sys
sys.modules['pygments'] = None
from module.docs.reader import load_document
assert not load_document('Tutorial').degraded
assert not {'PySide6', 'qfluentwidgets', 'module.config'} & sys.modules.keys()
"""], check=True)


def test_bare_breadcrumb_keeps_surrounding_prose_and_unknown_submenu(tmp_path):
    path = tmp_path / "menus.md"
    path.write_text("# Menu\n\n可以在设置 → 关于中查看版本。\n\n设置 → 关于 → 新菜单。", encoding="utf-8")
    doc = load_file(path)
    assert [s.text for s in doc.blocks[1].spans] == ["可以在", "设置 → 关于", "中查看版本。"]
    assert doc.blocks[1].spans[1].target == "category:about"
    assert doc.plain_paths == ("设置 → 关于 → 新菜单",)


@pytest.mark.parametrize("raw,kind,target", [
    ("/assets/docs/Background.md", "doc", "doc:Background"), ("./FAQ.md", "doc", "doc:FAQ"),
    ("FAQ_en_US.md", "doc", "doc:FAQ"), ("doc:FAQ", "doc", "doc:FAQ"),
    ("Tutorial.md#定时运行", "doc", "doc:Tutorial#定时运行"), ("#运行前准备", "doc", "doc:Tutorial#运行前准备"),
    ("https://docs.example.org/docs/#/assets/docs/Tutorial_en_US?id=before-you-run", "doc", "doc:Tutorial#运行前准备"),
    ("https://docs.example.org/#/assets/docs/FAQ", "doc", "doc:FAQ"), ("#/assets/docs/Workflow?id=gone", "doc", "doc:Workflow"),
    ("setting:local_control_mode", "app", "setting:local_control_mode"), ("run:schedule", "app", "run:schedule"),
    ("category:game", "app", "category:game"),
    ("page:help", "app", "page:help"), ("tool:screenshot", "app", "tool:screenshot"),
    ("https://example.org/help", "external", "https://example.org/help"), ("http://example.org", "external", "http://example.org"),
    ("mailto:a@example.org", "external", "mailto:a@example.org"),
    ("missing.md", "", ""), ("FAQ.md#absent", "", ""), ("#missing", "", ""), ("file:///tmp/test", "", ""),
    ("javascript:void(0)", "", ""), ("setting:unknown", "", ""), ("//example.org/x", "", ""),
    ("https://docs.example.org/docs/#/assets/docs/Unknown", "", ""),
])
def test_classification(raw, kind, target):
    assert classify_link(raw, source_for("Tutorial", "zh_CN")) == (Link(kind, target) if kind else None)

