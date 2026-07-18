"""
Central place for compiler errors.

Every phase (lexer, parser, semantic analyzer) raises CompilerError with a
line/column so we can print a uniform, useful message to the user, e.g.:

    Error [Semantic] at line 4, col 20: 'x' is not defined
"""


class CompilerError(Exception):
    def __init__(self, phase: str, message: str, line: int = None, col: int = None):
        self.phase = phase
        self.message = message
        self.line = line
        self.col = col
        super().__init__(str(self))

    def __str__(self):
        loc = ""
        if self.line is not None:
            loc = f" at line {self.line}" + (
                f", col {self.col}" if self.col is not None else ""
            )
        return f"Error [{self.phase}]{loc}: {self.message}"


class LexError(CompilerError):
    def __init__(self, message, line=None, col=None):
        super().__init__("Lexical", message, line, col)


class ParseError(CompilerError):
    def __init__(self, message, line=None, col=None):
        super().__init__("Syntax", message, line, col)


class SemanticError(CompilerError):
    def __init__(self, message, line=None, col=None):
        super().__init__("Semantic", message, line, col)


class CodeGenError(CompilerError):
    def __init__(self, message, line=None, col=None):
        super().__init__("CodeGen", message, line, col)
