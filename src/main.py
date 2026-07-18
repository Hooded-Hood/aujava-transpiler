#!/usr/bin/env python3
"""
AUJava -> C transpiler.

Usage:
    python3 main.py <input.aujava> [-o output.c] [--emit-tokens] [--emit-ast]

Pipeline:
    source text --lexer--> tokens --parser--> AST
                --semantic analyzer--> annotated AST + class table
                --codegen--> C source

Any error at any stage is a `CompilerError` (see src/errors.py) and is
printed as a single, uniform, line/column-aware message -- no Python
tracebacks should ever reach the user for a *bad AUJava program*. Python
tracebacks are still fine (expected!) for actual bugs in our compiler.
"""

import argparse
import sys

from src.lexer import tokenize
from src.parser import parse
from src.semantic import analyze
from src.codegen import generate
from src.errors import CompilerError


def compile_source(source: str, emit_tokens=False, emit_ast=False) -> str:
    tokens = tokenize(source)
    if emit_tokens:
        for t in tokens:
            print(t, file=sys.stderr)

    ast = parse(tokens)
    if emit_ast:
        import pprint

        pprint.pprint(ast, stream=sys.stderr)

    classes = analyze(ast)
    c_source = generate(ast, classes)
    return c_source


def main():
    ap = argparse.ArgumentParser(description="Transpile AUJava source to C.")
    ap.add_argument("input", help="path to a .aujava source file")
    ap.add_argument("-o", "--output", help="output .c path (default: <input>.c)")
    ap.add_argument(
        "--emit-tokens", action="store_true", help="print tokens to stderr (debugging)"
    )
    ap.add_argument(
        "--emit-ast", action="store_true", help="print the AST to stderr (debugging)"
    )
    args = ap.parse_args()

    with open(args.input, "r") as f:
        source = f.read()

    try:
        c_source = compile_source(
            source, emit_tokens=args.emit_tokens, emit_ast=args.emit_ast
        )
    except CompilerError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    out_path = args.output or (args.input.rsplit(".", 1)[0] + ".c")
    with open(out_path, "w") as f:
        f.write(c_source)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()