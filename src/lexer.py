"""
Lexer (tokenizer) for AUJava.

Design notes for the team:
- Hand-written, regex-driven scanner. No external tooling needed.
- Every Token carries (type, value, line, col) so later phases can produce
  precise error messages, as required by the project spec.
- Comments (// and /* */) are skipped here and never reach the parser.
- Add new keywords/operators to the tables below; you should rarely need to
  touch the scanning loop itself.
"""

import re
from .errors import LexError

KEYWORDS = {
    "class",
    "extends",
    "public",
    "static",
    "void",
    "int",
    "boolean",
    "String",
    "if",
    "else",
    "while",
    "break",
    "continue",
    "return",
    "new",
    "this",
    "true",
    "false",
}

# Ordered list of (TOKEN_TYPE, regex). Order matters: longer operators must
# come before their prefixes (e.g. "==" before "=").
TOKEN_SPEC = [
    ("WHITESPACE", r"[ \t\r]+"),
    ("NEWLINE", r"\n"),
    ("COMMENT_ML", r"/\*.*?\*/"),  # multi-line, non-greedy
    ("COMMENT_SL", r"//[^\n]*"),
    ("NUMBER", r"\d+"),
    ("IDENT", r"[A-Za-z_][A-Za-z0-9_]*"),
    ("EQ", r"=="),
    ("NEQ", r"!="),
    ("LE", r"<="),
    ("GE", r">="),
    ("AND", r"&&"),
    ("OR", r"\|\|"),
    ("ASSIGN", r"="),
    ("LT", r"<"),
    ("GT", r">"),
    ("NOT", r"!"),
    ("PLUS", r"\+"),
    ("MINUS", r"-"),
    ("STAR", r"\*"),
    ("SLASH", r"/"),
    ("PERCENT", r"%"),
    ("LPAREN", r"\("),
    ("RPAREN", r"\)"),
    ("LBRACE", r"\{"),
    ("RBRACE", r"\}"),
    ("LBRACKET", r"\["),
    ("RBRACKET", r"\]"),
    ("SEMI", r";"),
    ("COMMA", r","),
    ("DOT", r"\."),
]

MASTER_RE = re.compile(
    "|".join(f"(?P<{name}>{pattern})" for name, pattern in TOKEN_SPEC), re.DOTALL
)


class Token:
    __slots__ = ("type", "value", "line", "col")

    def __init__(self, type_, value, line, col):
        self.type = type_
        self.value = value
        self.line = line
        self.col = col

    def __repr__(self):
        return f"Token({self.type}, {self.value!r}, {self.line}:{self.col})"


def tokenize(source: str):
    """Turn source text into a list of Tokens, ending with an EOF token."""
    tokens = []
    line = 1
    col = 1
    pos = 0
    length = len(source)

    while pos < length:
        match = MASTER_RE.match(source, pos)
        if not match:
            raise LexError(f"unexpected character {source[pos]!r}", line, col)

        kind = match.lastgroup
        text = match.group()

        if kind == "NEWLINE":
            line += 1
            col = 1
            pos = match.end()
            continue
        if kind in ("WHITESPACE", "COMMENT_SL"):
            pos = match.end()
            col += len(text)
            continue
        if kind == "COMMENT_ML":
            # advance line/col across the (possibly multi-line) comment
            newlines = text.count("\n")
            if newlines:
                line += newlines
                col = len(text) - text.rfind("\n")
            else:
                col += len(text)
            pos = match.end()
            continue

        start_col = col
        if kind == "IDENT" and text in KEYWORDS:
            kind = text.upper()  # e.g. "if" -> IF, "class" -> CLASS
        elif kind == "IDENT" and text in ("True", "False"):
            pass  # not used in AUJava, kept for clarity

        tokens.append(Token(kind, text, line, start_col))
        col += len(text)
        pos = match.end()

    tokens.append(Token("EOF", None, line, col))
    return tokens


if __name__ == "__main__":
    import sys

    with open(sys.argv[1]) as f:
        for tok in tokenize(f.read()):
            print(tok)
