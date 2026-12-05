"""Recipe Formatter: paste a recipe, get a tabular recipe card."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="recipe-formatter")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the web app")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--db", help="SQLite file (default: $RF_DB or ./recipes.db)")

    r = sub.add_parser("render", help="render a recipe file to svg/png/jpg/pdf")
    r.add_argument("input", help="pasted recipe text, or a structure file with --structure ('-' = stdin)")
    r.add_argument("-o", "--output", required=True, help="output file; extension picks the format")
    r.add_argument("--structure", action="store_true", help="input is already in structure format")
    r.add_argument("--llm", action="store_true", help="parse with Ollama (falls back to heuristics)")
    r.add_argument("--scale", type=float, default=2.0, help="raster scale (png/jpg)")

    p = sub.add_parser("parse", help="print the structure text guessed from pasted recipe text")
    p.add_argument("input", help="recipe text file ('-' = stdin)")
    p.add_argument("--llm", action="store_true")

    args = ap.parse_args(argv)

    if args.cmd == "serve":
        import uvicorn

        from .app import create_app

        uvicorn.run(create_app(args.db), host=args.host, port=args.port)
        return 0

    from . import dsl, llm, render, textparse

    text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text()

    def guess(text: str):
        if args.llm:
            try:
                return llm.parse_with_llm(text)[0]
            except llm.LLMError as e:
                print(f"warning: {e}; using heuristic parser", file=sys.stderr)
        return textparse.parse_text(text)

    if args.cmd == "parse":
        sys.stdout.write(dsl.dump(guess(text)))
        return 0

    recipe = dsl.parse(text) if args.structure else guess(text)
    out = Path(args.output)
    fmt = out.suffix.lstrip(".").lower()
    if fmt not in render.FORMATS and fmt != "jpeg":
        ap.error(f"output extension must be one of {render.FORMATS}")
    out.write_bytes(render.export(render.render_svg(recipe), fmt, args.scale))
    return 0
