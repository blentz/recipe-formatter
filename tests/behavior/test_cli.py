"""Command-line workflows, run through the real entry point."""

import io
import sys

import pytest

import recipe_formatter
from recipe_formatter import llm


@pytest.fixture(autouse=True)
def no_ai(monkeypatch):
    monkeypatch.setenv("RF_OLLAMA_URL", "")


def run(*args):
    return recipe_formatter.main(list(args))


def test_parse_prints_structure(fixture_text, tmp_path, capsys):
    src = tmp_path / "r.txt"
    src.write_text(fixture_text("brownies_pasted.txt"))
    assert run("parse", str(src)) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Espresso Brownies\n") and "  fold in\n" in out


def test_parse_from_stdin(monkeypatch, capsys, fixture_text):
    monkeypatch.setattr(sys, "stdin", io.StringIO(fixture_text("cookies_pasted.txt")))
    run("parse", "-")
    assert "# The Best Chocolate Chip Cookies" in capsys.readouterr().out


@pytest.mark.parametrize("ext,magic", [("svg", b"<svg"), ("png", b"\x89PNG"), ("jpg", b"\xff\xd8"),
                                       ("jpeg", b"\xff\xd8"), ("pdf", b"%PDF")])
def test_render_pasted_text(tmp_path, fixture_text, ext, magic):
    src = tmp_path / "r.txt"
    src.write_text(fixture_text("brownies_pasted.txt"))
    out = tmp_path / f"card.{ext}"
    assert run("render", str(src), "-o", str(out), "--scale", "1") == 0
    assert out.read_bytes().startswith(magic)


def test_render_structure_file(tmp_path, fixture_text):
    out = tmp_path / "card.svg"
    run("render", "--structure", _write(tmp_path, fixture_text), "-o", str(out))
    assert "Espresso Brownies" in out.read_text() and "melt" in out.read_text()


def _write(tmp_path, fixture_text):
    p = tmp_path / "s.txt"
    p.write_text(fixture_text("brownies.txt"))
    return str(p)


def test_render_rejects_unknown_extension(tmp_path, fixture_text, capsys):
    with pytest.raises(SystemExit) as e:
        run("render", _write(tmp_path, fixture_text), "--structure", "-o", str(tmp_path / "card.gif"))
    assert e.value.code == 2 and "extension" in capsys.readouterr().err


def test_llm_falls_back_with_warning(tmp_path, fixture_text, capsys):
    src = tmp_path / "r.txt"
    src.write_text(fixture_text("cookies_pasted.txt"))
    run("parse", "--llm", str(src))
    cap = capsys.readouterr()
    assert "using heuristic parser" in cap.err and "dissolve in" in cap.out


def test_llm_used_when_available(tmp_path, monkeypatch, capsys):
    from recipe_formatter import dsl

    monkeypatch.setattr(llm, "parse_with_llm", lambda text: (dsl.parse("# AI card\nmix\n  a\n"), ""))
    src = tmp_path / "r.txt"
    src.write_text("whatever")
    run("parse", "--llm", str(src))
    assert capsys.readouterr().out == "# AI card\nmix\n  a\n"


def test_serve_starts_uvicorn(monkeypatch, tmp_path):
    import uvicorn

    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port: seen.update(app=app, host=host, port=port))
    assert run("serve", "--port", "9123", "--db", str(tmp_path / "s.db")) == 0
    assert seen["host"] == "127.0.0.1" and seen["port"] == 9123
    assert seen["app"].title == "Recipe Formatter"
    seen["app"].state.store.close()


def test_requires_a_command(capsys):
    with pytest.raises(SystemExit):
        run()
