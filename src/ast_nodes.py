"""
AST node definitions for AUJava.

Kept as plain, dumb data holders (dataclass-like) with a `line`/`col` for
error reporting. Visitors in semantic.py / codegen.py walk these trees.

Feel free to add fields as you extend the parser (e.g. static modifiers),
but try to keep names consistent since both teammates will touch this file.
"""

from dataclasses import dataclass, field
from typing import List, Optional


class Node:
    line: int = 0
    col: int = 0


# ---------- Program / declarations ----------


@dataclass
class Program(Node):
    classes: List["ClassDecl"]


@dataclass
class ClassDecl(Node):
    name: str
    superclass: Optional[str]
    fields: List["FieldDecl"]
    methods: List["MethodDecl"]
    is_public: bool = False
    line: int = 0
    col: int = 0


@dataclass
class FieldDecl(Node):
    type: str
    name: str
    is_static: bool = False
    line: int = 0
    col: int = 0


@dataclass
class Param(Node):
    type: str
    name: str
    line: int = 0
    col: int = 0


@dataclass
class MethodDecl(Node):
    return_type: str  # "int" | "boolean" | "void"
    name: str
    params: List[Param]
    body: "Block"
    is_static: bool = False
    is_main: bool = False  # true for `public static void main(String[] args)`
    line: int = 0
    col: int = 0


# ---------- Statements ----------


@dataclass
class Block(Node):
    statements: List[Node]
    line: int = 0
    col: int = 0


@dataclass
class VarDecl(Node):
    type: str
    name: str
    init: Optional[Node]
    line: int = 0
    col: int = 0


@dataclass
class ExprStmt(Node):
    expr: Node
    line: int = 0
    col: int = 0


@dataclass
class IfStmt(Node):
    condition: Node
    then_block: Node
    else_block: Optional[Node]
    line: int = 0
    col: int = 0


@dataclass
class WhileStmt(Node):
    condition: Node
    body: Node
    line: int = 0
    col: int = 0


@dataclass
class BreakStmt(Node):
    line: int = 0
    col: int = 0


@dataclass
class ContinueStmt(Node):
    line: int = 0
    col: int = 0


@dataclass
class ReturnStmt(Node):
    value: Optional[Node]
    line: int = 0
    col: int = 0


@dataclass
class PrintStmt(Node):
    """System.out.println(expr) — recognized specially by the parser/semantic
    analyzer since AUJava only supports this one built-in call."""

    expr: Node
    line: int = 0
    col: int = 0


# ---------- Expressions ----------


@dataclass
class IntLiteral(Node):
    value: int
    line: int = 0
    col: int = 0


@dataclass
class BoolLiteral(Node):
    value: bool
    line: int = 0
    col: int = 0


@dataclass
class Identifier(Node):
    name: str
    line: int = 0
    col: int = 0


@dataclass
class ThisExpr(Node):
    line: int = 0
    col: int = 0


@dataclass
class BinaryOp(Node):
    op: str
    left: Node
    right: Node
    line: int = 0
    col: int = 0


@dataclass
class UnaryOp(Node):
    op: str
    operand: Node
    line: int = 0
    col: int = 0


@dataclass
class Assign(Node):
    target: Node  # Identifier or FieldAccess
    value: Node
    line: int = 0
    col: int = 0


@dataclass
class FieldAccess(Node):
    obj: Node
    name: str
    line: int = 0
    col: int = 0


@dataclass
class MethodCall(Node):
    obj: Optional[Node]  # None => call on `this` (implicit)
    name: str
    args: List[Node]
    line: int = 0
    col: int = 0


@dataclass
class NewObject(Node):
    class_name: str
    line: int = 0
    col: int = 0
