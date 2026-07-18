"""
Recursive-descent / precedence-climbing parser for AUJava.

Covers the full grammar described in the project spec:
  - class declarations (+ extends)
  - fields & methods (+ static)
  - if/else, while, break, continue, return, blocks, var decls
  - System.out.println(...)
  - expressions with Java operator precedence:
      assignment (right assoc)
      ||
      &&
      == !=
      < > <= >=
      + -
      * / %
      unary ! -
      primary (literals, identifiers, this, new, (), field access, method call)

If you need to extend the grammar, the pattern is: add/adjust a `parse_x`
method and wire it in from its caller. Every node gets .line/.col set from
the token that starts it so error messages stay accurate.
"""

from .lexer import Token
from .errors import ParseError
from . import ast_nodes as A

TYPE_KEYWORDS = {"int", "boolean", "void"}


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    # ---------- token helpers ----------

    def peek(self, offset=0) -> Token:
        return self.tokens[min(self.pos + offset, len(self.tokens) - 1)]

    def at(self, *types) -> bool:
        return self.peek().type in types

    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def expect(self, type_) -> Token:
        tok = self.peek()
        if tok.type != type_:
            raise ParseError(
                f"expected {type_} but got {tok.type} ({tok.value!r})",
                tok.line,
                tok.col,
            )
        return self.advance()

    # ---------- entry point ----------

    def parse_program(self) -> A.Program:
        classes = []
        while not self.at("EOF"):
            classes.append(self.parse_class())
        return A.Program(classes=classes)

    # ---------- declarations ----------

    def parse_class(self) -> A.ClassDecl:
        start = self.peek()
        is_public = False
        if self.at("PUBLIC"):
            self.advance()
            is_public = True
        self.expect("CLASS")
        name_tok = self.expect("IDENT")
        superclass = None
        if self.at("EXTENDS"):
            self.advance()
            superclass = self.expect("IDENT").value
        self.expect("LBRACE")

        fields, methods = [], []
        while not self.at("RBRACE"):
            member = self.parse_member()
            if isinstance(member, A.FieldDecl):
                fields.append(member)
            else:
                methods.append(member)
        self.expect("RBRACE")

        return A.ClassDecl(
            name=name_tok.value,
            superclass=superclass,
            fields=fields,
            methods=methods,
            is_public=is_public,
            line=start.line,
            col=start.col,
        )

    def parse_member(self):
        start = self.peek()
        is_public = False
        is_static = False
        if self.at("PUBLIC"):
            self.advance()
            is_public = True
        if self.at("STATIC"):
            self.advance()
            is_static = True

        return_type = self.parse_type_name(allow_void=True)
        name_tok = self.expect("IDENT")

        if self.at("LPAREN"):
            # method
            self.advance()
            params = self.parse_param_list()
            self.expect("RPAREN")
            body = self.parse_block()
            is_main = (
                is_public
                and is_static
                and return_type == "void"
                and name_tok.value == "main"
                and len(params) == 1
                and params[0].type == "String[]"
            )
            return A.MethodDecl(
                return_type=return_type,
                name=name_tok.value,
                params=params,
                body=body,
                is_static=is_static,
                is_main=is_main,
                line=start.line,
                col=start.col,
            )
        else:
            # field
            if return_type == "void":
                raise ParseError("field cannot have type 'void'", start.line, start.col)
            self.expect("SEMI")
            return A.FieldDecl(
                type=return_type,
                name=name_tok.value,
                is_static=is_static,
                line=start.line,
                col=start.col,
            )

    def parse_type_name(self, allow_void=False) -> str:
        tok = self.peek()
        if tok.type == "INT":
            self.advance()
            return "int"
        if tok.type == "BOOLEAN":
            self.advance()
            return "boolean"
        if tok.type == "VOID" and allow_void:
            self.advance()
            return "void"
        if tok.type == "STRING":
            # only meaningful as `String[] args` in main's signature
            self.advance()
            self.expect("LBRACKET")
            self.expect("RBRACKET")
            return "String[]"
        if tok.type == "IDENT":
            self.advance()
            return tok.value  # class type
        raise ParseError(
            f"expected a type but got {tok.type} ({tok.value!r})", tok.line, tok.col
        )

    def parse_param_list(self):
        params = []
        if self.at("RPAREN"):
            return params
        params.append(self.parse_param())
        while self.at("COMMA"):
            self.advance()
            params.append(self.parse_param())
        return params

    def parse_param(self) -> A.Param:
        start = self.peek()
        type_ = self.parse_type_name()
        name_tok = self.expect("IDENT")
        return A.Param(type=type_, name=name_tok.value, line=start.line, col=start.col)

    # ---------- statements ----------

    def parse_block(self) -> A.Block:
        start = self.expect("LBRACE")
        stmts = []
        while not self.at("RBRACE"):
            stmts.append(self.parse_statement())
        self.expect("RBRACE")
        return A.Block(statements=stmts, line=start.line, col=start.col)

    def parse_statement(self):
        tok = self.peek()

        if tok.type == "LBRACE":
            return self.parse_block()
        if tok.type == "IF":
            return self.parse_if()
        if tok.type == "WHILE":
            return self.parse_while()
        if tok.type == "BREAK":
            self.advance()
            self.expect("SEMI")
            return A.BreakStmt(line=tok.line, col=tok.col)
        if tok.type == "CONTINUE":
            self.advance()
            self.expect("SEMI")
            return A.ContinueStmt(line=tok.line, col=tok.col)
        if tok.type == "RETURN":
            self.advance()
            value = None
            if not self.at("SEMI"):
                value = self.parse_expr()
            self.expect("SEMI")
            return A.ReturnStmt(value=value, line=tok.line, col=tok.col)
        if tok.type in ("INT", "BOOLEAN") or self._looks_like_local_class_decl():
            return self.parse_var_decl()
        if self._looks_like_println():
            return self.parse_print_stmt()

        # otherwise: expression statement (assignment or method call)
        expr = self.parse_expr()
        self.expect("SEMI")
        return A.ExprStmt(expr=expr, line=tok.line, col=tok.col)

    def _looks_like_println(self) -> bool:
        return (
            self.peek().type == "IDENT"
            and self.peek().value == "System"
            and self.peek(1).type == "DOT"
            and self.peek(2).type == "IDENT"
            and self.peek(2).value == "out"
            and self.peek(3).type == "DOT"
            and self.peek(4).type == "IDENT"
            and self.peek(4).value == "println"
        )

    def _looks_like_local_class_decl(self) -> bool:
        # `Foo x = ...;` or `Foo x;`  -> IDENT IDENT
        return self.peek().type == "IDENT" and self.peek(1).type == "IDENT"

    def parse_print_stmt(self) -> A.PrintStmt:
        start = self.peek()
        for _ in range(5):  # System . out . println
            self.advance()
        self.expect("LPAREN")
        expr = self.parse_expr()
        self.expect("RPAREN")
        self.expect("SEMI")
        return A.PrintStmt(expr=expr, line=start.line, col=start.col)

    def parse_var_decl(self) -> A.VarDecl:
        start = self.peek()
        type_ = self.parse_type_name()
        name_tok = self.expect("IDENT")
        init = None
        if self.at("ASSIGN"):
            self.advance()
            init = self.parse_expr()
        self.expect("SEMI")
        return A.VarDecl(
            type=type_, name=name_tok.value, init=init, line=start.line, col=start.col
        )

    def parse_if(self) -> A.IfStmt:
        start = self.expect("IF")
        self.expect("LPAREN")
        cond = self.parse_expr()
        self.expect("RPAREN")
        then_block = self.parse_statement()
        else_block = None
        if self.at("ELSE"):
            self.advance()
            else_block = self.parse_statement()
        return A.IfStmt(
            condition=cond,
            then_block=then_block,
            else_block=else_block,
            line=start.line,
            col=start.col,
        )

    def parse_while(self) -> A.WhileStmt:
        start = self.expect("WHILE")
        self.expect("LPAREN")
        cond = self.parse_expr()
        self.expect("RPAREN")
        body = self.parse_statement()
        return A.WhileStmt(condition=cond, body=body, line=start.line, col=start.col)

    # ---------- expressions (precedence climbing) ----------
    # assignment > || > && > eq > rel > add > mul > unary > primary/postfix

    def parse_expr(self):
        return self.parse_assignment()

    def parse_assignment(self):
        left = self.parse_or()
        if self.at("ASSIGN"):
            tok = self.advance()
            if not isinstance(left, (A.Identifier, A.FieldAccess)):
                raise ParseError(
                    "left-hand side of '=' must be a variable or field",
                    tok.line,
                    tok.col,
                )
            value = self.parse_assignment()  # right-associative
            return A.Assign(target=left, value=value, line=tok.line, col=tok.col)
        return left

    def _binary_level(self, next_level, ops):
        left = next_level()
        while self.peek().type in ops:
            tok = self.advance()
            right = next_level()
            left = A.BinaryOp(
                op=tok.value, left=left, right=right, line=tok.line, col=tok.col
            )
        return left

    def parse_or(self):
        return self._binary_level(self.parse_and, {"OR"})

    def parse_and(self):
        return self._binary_level(self.parse_equality, {"AND"})

    def parse_equality(self):
        return self._binary_level(self.parse_relational, {"EQ", "NEQ"})

    def parse_relational(self):
        return self._binary_level(self.parse_additive, {"LT", "GT", "LE", "GE"})

    def parse_additive(self):
        return self._binary_level(self.parse_multiplicative, {"PLUS", "MINUS"})

    def parse_multiplicative(self):
        return self._binary_level(self.parse_unary, {"STAR", "SLASH", "PERCENT"})

    def parse_unary(self):
        tok = self.peek()
        if tok.type in ("NOT", "MINUS"):
            self.advance()
            operand = self.parse_unary()
            return A.UnaryOp(op=tok.value, operand=operand, line=tok.line, col=tok.col)
        return self.parse_postfix()

    def parse_postfix(self):
        expr = self.parse_primary()
        while True:
            if self.at("DOT"):
                self.advance()
                name_tok = self.expect("IDENT")
                if self.at("LPAREN"):
                    self.advance()
                    args = self.parse_arg_list()
                    self.expect("RPAREN")
                    expr = A.MethodCall(
                        obj=expr,
                        name=name_tok.value,
                        args=args,
                        line=name_tok.line,
                        col=name_tok.col,
                    )
                else:
                    expr = A.FieldAccess(
                        obj=expr,
                        name=name_tok.value,
                        line=name_tok.line,
                        col=name_tok.col,
                    )
            else:
                break
        return expr

    def parse_arg_list(self):
        args = []
        if self.at("RPAREN"):
            return args
        args.append(self.parse_expr())
        while self.at("COMMA"):
            self.advance()
            args.append(self.parse_expr())
        return args

    def parse_primary(self):
        tok = self.peek()

        if tok.type == "NUMBER":
            self.advance()
            return A.IntLiteral(value=int(tok.value), line=tok.line, col=tok.col)
        if tok.type == "TRUE":
            self.advance()
            return A.BoolLiteral(value=True, line=tok.line, col=tok.col)
        if tok.type == "FALSE":
            self.advance()
            return A.BoolLiteral(value=False, line=tok.line, col=tok.col)
        if tok.type == "THIS":
            self.advance()
            return A.ThisExpr(line=tok.line, col=tok.col)
        if tok.type == "NEW":
            self.advance()
            name_tok = self.expect("IDENT")
            self.expect("LPAREN")
            self.expect("RPAREN")  # AUJava only supports the default constructor
            return A.NewObject(class_name=name_tok.value, line=tok.line, col=tok.col)
        if tok.type == "LPAREN":
            self.advance()
            expr = self.parse_expr()
            self.expect("RPAREN")
            return expr
        if tok.type == "IDENT":
            self.advance()
            # bare call like foo(args) means "call on this"
            if self.at("LPAREN"):
                self.advance()
                args = self.parse_arg_list()
                self.expect("RPAREN")
                return A.MethodCall(
                    obj=None, name=tok.value, args=args, line=tok.line, col=tok.col
                )
            return A.Identifier(name=tok.value, line=tok.line, col=tok.col)

        raise ParseError(
            f"unexpected token {tok.type} ({tok.value!r})", tok.line, tok.col
        )


def parse(tokens) -> A.Program:
    return Parser(tokens).parse_program()
