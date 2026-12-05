"""A [[wikilink]] inside an inline code span is code, not a link (fork-local).

Obsidian renders a code span's text literally and does not index a wikilink in
it. The extractor follows CommonMark's code-span rules: a run of N backticks
opens a span that only a run of exactly N backticks closes, the span may run
over a line break inside one paragraph, a backslash-escaped backtick opens
nothing, and an unclosed run is literal text.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from graphify.extractors.markdown import extract_markdown


def _linked(tmp_path: Path, body: str) -> set[str]:
    for name in ("a", "b"):
        (tmp_path / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    doc = tmp_path / "doc.md"
    doc.write_text(body, encoding="utf-8")
    return {
        Path(edge["target_file"]).stem
        for edge in extract_markdown(doc)["edges"]
        if edge["relation"] == "references" and edge.get("target_file")
    }


@pytest.mark.parametrize(
    "body, expected",
    [
        ("See `[[a]]` and [[b]].\n", {"b"}),
        ("See ``x ` [[a]]`` and [[b]].\n", {"b"}),
        ("See ```[[a]]``` and [[b]].\n", {"b"}),
        ("Start `code\n[[a]] end` then [[b]].\n", {"b"}),
        ("- item `code\n  [[a]]` and [[b]]\n", {"b"}),
        ("## Title `[[a]]` and [[b]]\n", {"b"}),
    ],
    ids=["single", "double-holding-single", "triple-inline", "over-a-line-break",
         "list-item-continuation", "heading"],
)
def test_a_wikilink_inside_a_code_span_is_not_a_link(tmp_path, body, expected):
    assert _linked(tmp_path, body) == expected


@pytest.mark.parametrize(
    "body",
    [
        "A lone ` then [[a]] and [[b]].\n",
        "Unequal ``[[a]]` runs and [[b]].\n",
        "Escaped \\`[[a]]` and [[b]].\n",
        "Open `code\n\n[[a]] close` and [[b]].\n",
        "Closed `x` then [[a]] and `y` [[b]].\n",
    ],
    ids=["unclosed", "unequal-runs", "escaped-backtick", "blank-line-ends-paragraph",
         "between-spans"],
)
def test_a_wikilink_outside_any_code_span_stays_a_link(tmp_path, body):
    assert _linked(tmp_path, body) == {"a", "b"}


@pytest.mark.parametrize(
    "body, expected",
    [
        ("Para ` [[a]]\n> quoted ` [[b]]\n", {"a", "b"}),
        ("> quoted ` [[a]]\n> > nested ` [[b]]\n", {"a", "b"}),
        ("> one ` [[a]]\n>\n> two ` [[b]]\n", {"a", "b"}),
        ("> text ` [[a]]\n> - item ` [[b]]\n", {"a", "b"}),
        ("Text ` [[a]]\n1. item ` [[b]]\n", {"a", "b"}),
        ("- one ` [[a]]\n- two ` [[b]]\n", {"a", "b"}),
        ("Text ` [[a]]\n***\nmore ` [[b]]\n", {"a", "b"}),
        ("> quoted `x\n[[a]] lazy` and [[b]]\n", {"b"}),
        ("Year ` [[a]]\n1990. then ` [[b]]\n", {"b"}),
    ],
    ids=["paragraph-then-quote", "deeper-quote", "blank-quote-line", "list-item-in-quote",
         "ordered-one-interrupts", "sibling-items", "thematic-break",
         "lazy-quote-continuation", "ordered-not-one-continues"],
)
def test_a_code_span_ends_at_the_block_that_holds_it(tmp_path, body, expected):
    """CommonMark: a block quote, a list item or a thematic break that interrupts
    a paragraph ends it, and a backtick run cannot close across that boundary.
    A lazy continuation line, an ordered item not starting at 1, and an empty
    item do not interrupt a paragraph."""
    assert _linked(tmp_path, body) == expected


def test_fenced_code_stays_skipped(tmp_path):
    assert _linked(tmp_path, "```\n[[a]]\n```\n[[b]]\n") == {"b"}
