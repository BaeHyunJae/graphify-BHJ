"""A graph built under an older Markdown link rule is re-extracted (fork-local).

The code-span wikilink rule (b49d3a45) changed what the Markdown extractor
emits without changing any file, so the AST cache schema, and with it the
extractor epoch stamped in the build state, must move: otherwise update --full
finds no relevant change and keeps the edge the old rule made.
"""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import graphify.cache as cache_mod

_OLD_RULE = textwrap.dedent(
    """
    import runpy, sys
    import graphify.cache as cache
    import graphify.extractors.markdown as md
    cache._AST_CACHE_SCHEMA = {schema}
    md._outside_code_spans = lambda spans, start, end: True
    sys.argv = ["graphify", "update", ".", "--full", "--no-cluster"]
    runpy.run_module("graphify", run_name="__main__")
    """
)

# The last schema before the code-span wikilink rule.
_SCHEMA_BEFORE_CODE_SPAN_RULE = 62


def _run(args, cwd):
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True)


def _references(root: Path) -> set:
    data = json.loads((root / "graphify-out" / "graph.json").read_text(encoding="utf-8"))
    labels = {n["id"]: n.get("label") for n in data["nodes"]}
    return {
        (labels.get(e["source"]), labels.get(e["target"]))
        for e in data["links"]
        if e.get("relation") == "references"
    }


def test_update_full_drops_a_code_span_link_from_a_graph_built_under_the_old_rule(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("def main():\n    return 1\n", encoding="utf-8")
    (project / "target.md").write_text("# Target\n", encoding="utf-8")
    (project / "doc.md").write_text("# Doc\n\nSee `[[target]]` here.\n", encoding="utf-8")

    old = _OLD_RULE.format(schema=_SCHEMA_BEFORE_CODE_SPAN_RULE)
    r = _run(["-c", old], project)
    assert r.returncode == 0, r.stderr
    assert ("doc.md", "target.md") in _references(project)
    r = _run(["-c", old], project)
    assert r.returncode == 0, r.stderr
    assert "No relevant changes" in r.stdout

    r = _run(["-m", "graphify", "update", ".", "--full", "--no-cluster"], project)
    assert r.returncode == 0, r.stderr
    assert ("doc.md", "target.md") not in _references(project)


def test_the_schema_moved_past_the_old_rule():
    assert cache_mod._AST_CACHE_SCHEMA > _SCHEMA_BEFORE_CODE_SPAN_RULE
