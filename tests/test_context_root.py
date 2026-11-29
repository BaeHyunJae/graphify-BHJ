"""Fork-local ``--context-root``: bare wikilinks from Context resolve inside it.

A source under the root resolves ``[[name]]`` only among the root's own file
names (casefolded, ignore rules not applied, ``.git`` skipped); no match or
several matches make no edge and never fall back to the scan-wide lookup.
Sources outside the root keep today's resolution. The option persists for
flag-less updates, and a change in the root's Markdown names relinks every
Markdown file under it on an incremental update.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def _run(cwd: Path, out: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "GRAPHIFY_BACKEND": "none", "GRAPHIFY_OUT": str(out)}
    env.pop("GRAPHIFY_CONTEXT_ROOT", None)
    return subprocess.run(
        [sys.executable, "-m", "graphify", *args],
        cwd=cwd, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=300,
    )


def _graphify(cwd: Path, out: Path, *args: str) -> subprocess.CompletedProcess:
    result = _run(cwd, out, *args)
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _refs(out: Path) -> set[tuple[str, str]]:
    """(source file, target file) of every references edge between two files."""
    g = json.loads((out / "graph.json").read_text(encoding="utf-8"))
    files = {n["id"]: n.get("source_file") for n in g["nodes"]}
    return {
        (files.get(e["source"]), files.get(e["target"]))
        for e in g.get("links", g.get("edges", []))
        if e.get("relation") == "references"
    }


def _from(out: Path, source: str) -> set[str]:
    return {t for s, t in _refs(out) if s == source}


def _project(root: Path) -> None:
    # /Context/ is git-ignored, as in a project whose Context is its own repo.
    _write(root / ".gitignore", "/Context/\n")
    _write(root / "src" / "code.py", "def code_fn():\n    return 1\n")
    _write(root / "docs" / "term.md", "# Main Term\n")
    _write(root / "docs" / "missing.md", "# Main Missing\n")
    _write(root / "docs" / "main.md", "# Main\n\nSee [[term]] and [[missing]] and [[dup]].\n")
    _write(root / "docs" / "dup.md", "# Main Dup\n")
    _write(root / "Context" / "Scopes" / "term.md", "# Term\n")
    _write(root / "Context" / "Scopes" / "glossary-word.md", "# Glossary Word\n")
    _write(root / "Context" / "Scopes" / "dup.md", "# Dup A\n")
    _write(root / "Context" / "Tracks" / "dup.md", "# Dup B\n")
    _write(root / "Context" / "Tracks" / "ref.md",
           "# Ref\n\nSee [[term]], [[Glossary-WORD]], [[missing]] and [[dup]].\n")


def test_bare_wikilinks_from_context_resolve_only_inside_it(tmp_path):
    root = tmp_path / "proj"
    _project(root)
    out = tmp_path / "out" / "graphify-out"
    _graphify(root, out, "extract", ".", "--no-gitignore", "--context-root", "Context")
    _graphify(root, out, "update", ".")

    assert json.loads((out / ".graphify_build.json").read_text(encoding="utf-8"))[
        "context_root"] == "Context"
    # [[term]]: the Context file, not docs/term.md, though /Context/ is git-ignored.
    # [[Glossary-WORD]]: a case-only difference finds the same file.
    # [[missing]]: no Context file, so no edge (docs/missing.md is not a fallback).
    # [[dup]]: two Context files (one a sibling), so no edge.
    assert _from(out, "Context/Tracks/ref.md") == {
        "Context/Scopes/term.md", "Context/Scopes/glossary-word.md",
    }


def test_sources_outside_the_root_keep_todays_resolution(tmp_path):
    root = tmp_path / "proj"
    _project(root)
    with_root = tmp_path / "with" / "graphify-out"
    without = tmp_path / "without" / "graphify-out"
    _graphify(root, with_root, "extract", ".", "--no-gitignore", "--context-root", "Context")
    _graphify(root, with_root, "update", ".")
    _graphify(root, without, "extract", ".", "--no-gitignore")
    _graphify(root, without, "update", ".")

    outside = {(s, t) for s, t in _refs(without) if not str(s).startswith("Context/")}
    assert outside, _refs(without)
    assert {(s, t) for s, t in _refs(with_root) if not str(s).startswith("Context/")} == outside
    # Without the option, a Context source falls back to the scan-wide lookup.
    assert "docs/missing.md" in _from(without, "Context/Tracks/ref.md")


def test_update_inherits_the_stored_context_root(tmp_path):
    root = tmp_path / "proj"
    _project(root)
    out = tmp_path / "out" / "graphify-out"
    _graphify(root, out, "extract", ".", "--no-gitignore")
    _graphify(root, out, "update", ".", "--context-root", "Context")
    _write(root / "Context" / "Tracks" / "later.md", "# Later\n\nSee [[term]].\n")
    _graphify(root, out, "update", ".")

    assert _from(out, "Context/Tracks/later.md") == {"Context/Scopes/term.md"}


def test_unchanged_reference_follows_the_name_set_on_incremental_update(tmp_path):
    root = tmp_path / "proj"
    _write(root / "Context" / "Tracks" / "ref.md", "# Ref\n\nSee [[term]].\n")
    _write(root / "Context" / "Scopes" / "other.md", "# Other\n")
    _write(root / "docs" / "term.md", "# Main Term\n")
    out = tmp_path / "out" / "graphify-out"
    _graphify(root, out, "update", ".", "--context-root", "Context")
    ref = "Context/Tracks/ref.md"
    assert _from(out, ref) == set()

    _write(root / "Context" / "Scopes" / "term.md", "# Term\n")
    result = _graphify(root, out, "update", ".")
    assert "relinking" in result.stdout, result.stdout
    assert _from(out, ref) == {"Context/Scopes/term.md"}

    _write(root / "Context" / "Archive" / "Term.md", "# Archived Term\n")
    _graphify(root, out, "update", ".")
    assert _from(out, ref) == set()

    (root / "Context" / "Scopes" / "term.md").unlink()
    _graphify(root, out, "update", ".")
    assert _from(out, ref) == {"Context/Archive/Term.md"}


def test_adding_the_option_to_an_existing_graph_relinks_context(tmp_path):
    root = tmp_path / "proj"
    _project(root)
    out = tmp_path / "out" / "graphify-out"
    _graphify(root, out, "extract", ".", "--no-gitignore")
    _graphify(root, out, "update", ".")
    assert "docs/term.md" in _from(out, "Context/Tracks/ref.md")

    _graphify(root, out, "update", ".", "--context-root", "Context")
    assert _from(out, "Context/Tracks/ref.md") == {
        "Context/Scopes/term.md", "Context/Scopes/glossary-word.md",
    }


@pytest.mark.parametrize("value", ["../outside", "C:/abs" if os.name == "nt" else "/abs", "."])
@pytest.mark.parametrize("command", ["extract", "update"])
def test_context_root_outside_the_scan_root_is_refused(tmp_path, command, value):
    root = tmp_path / "proj"
    _project(root)
    out = tmp_path / "out" / "graphify-out"
    result = _run(root, out, command, ".", "--context-root", value)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "--context-root needs a relative folder inside the scan root" in result.stderr
    assert not (out / "graph.json").exists()


@pytest.mark.skipif(os.name != "nt", reason="directory junctions are Windows-only")
def test_a_junction_context_root_is_indexed_from_the_junction(tmp_path):
    shared = tmp_path / "shared_context"
    _write(shared / "Scopes" / "term.md", "# Term\n")
    _write(shared / "Tracks" / "ref.md", "# Ref\n\nSee [[term]].\n")
    root = tmp_path / "wt"
    _write(root / "src" / "code.py", "def code_fn():\n    return 1\n")
    _write(root / "docs" / "term.md", "# Main Term\n")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "Context"), str(shared)],
                   check=True, capture_output=True)
    out = tmp_path / "out" / "graphify-out"
    _graphify(root, out, "extract", ".", "--no-gitignore",
              "--follow-link", "Context", "--context-root", "Context")
    _graphify(root, out, "update", ".")

    assert _from(out, "Context/Tracks/ref.md") == {"Context/Scopes/term.md"}
