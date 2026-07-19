"""
Semantic analyzer for AUJava.

Two passes:
  1. `_collect_classes`   - register every class (name, superclass, fields,
     method signatures) so forward references work regardless of the order
     classes/methods are declared in the source file.
  2. `_check_*` methods   - walk every method body with a scope stack
     (List[Dict[name, type]]) checking variable definition, scoping, and
     type correctness; also validates control flow (break/continue only
     inside loops) and the "exactly one main" / "no duplicate class names"
     / "no cyclic inheritance" program-level rules.

Extend this file for: static field/method checks (bonus), and any type
rules you find missing. Keep raising `SemanticError(msg, line, col)` so
the CLI prints a uniform, useful message.
"""

from . import ast_nodes as A
from .errors import SemanticError

PRIMITIVE_TYPES = {"int", "boolean"}


class ClassInfo:
    def __init__(self, decl: A.ClassDecl):
        self.decl = decl
        self.name = decl.name
        self.superclass_name = decl.superclass
        self.superclass: "ClassInfo" = None  # resolved in pass 1.5
        self.fields = {f.name: f for f in decl.fields}
        self.methods = {m.name: m for m in decl.methods}

    def all_ancestors(self):
        c = self.superclass
        while c is not None:
            yield c
            c = c.superclass

    def find_field(self, name):
        if name in self.fields:
            return self, self.fields[name]
        for anc in self.all_ancestors():
            if name in anc.fields:
                return anc, anc.fields[name]
        return None, None

    def find_method(self, name):
        if name in self.methods:
            return self, self.methods[name]
        for anc in self.all_ancestors():
            if name in anc.methods:
                return anc, anc.methods[name]
        return None, None

    def is_subclass_of(self, other: "ClassInfo") -> bool:
        c = self
        while c is not None:
            if c is other:
                return True
            c = c.superclass
        return False


class SemanticAnalyzer:
    def __init__(self, program: A.Program):
        self.program = program
        self.classes: dict[str, ClassInfo] = {}
        self.current_class: ClassInfo = None
        self.current_method: A.MethodDecl = None
        self.scopes: list[dict] = []
        self.loop_depth = 0

    # ---------- public entry point ----------

    def analyze(self):
        self._collect_classes()
        self._link_superclasses()
        self._check_no_cyclic_inheritance()
        self._check_exactly_one_main()
        for cls in self.classes.values():
            self.current_class = cls
            for method in cls.decl.methods:
                self._check_method(method)
        return self.classes

    # ---------- pass 1: collect ----------

    def _collect_classes(self):
        for cls in self.program.classes:
            if cls.name in self.classes:
                raise SemanticError(
                    f"class '{cls.name}' is already defined", cls.line, cls.col
                )
            self.classes[cls.name] = ClassInfo(cls)

    def _link_superclasses(self):
        for info in self.classes.values():
            if info.superclass_name is not None:
                parent = self.classes.get(info.superclass_name)
                if parent is None:
                    raise SemanticError(
                        f"class '{info.name}' extends unknown class '{info.superclass_name}'",
                        info.decl.line,
                        info.decl.col,
                    )
                info.superclass = parent

    def _check_no_cyclic_inheritance(self):
        for info in self.classes.values():
            seen = set()
            c = info
            while c is not None:
                if c.name in seen:
                    raise SemanticError(
                        "cyclic inheritance detected", info.decl.line, info.decl.col
                    )
                seen.add(c.name)
                c = c.superclass

    def _check_exactly_one_main(self):
        mains = []
        for cls in self.classes.values():
            for m in cls.decl.methods:
                if m.is_main:
                    mains.append((cls, m))
        if len(mains) == 0:
            raise SemanticError(
                "no 'public static void main(String[] args)' method found"
            )
        if len(mains) > 1:
            cls, m = mains[1]
            raise SemanticError("multiple 'main' entry points found", m.line, m.col)

    # ---------- pass 2: per-method checking ----------

    def _check_method(self, method: A.MethodDecl):
        self.current_method = method
        self.push_scope()
        for p in method.params:
            self.declare(p.name, p.type, p.line, p.col)
        self._check_block(method.body, new_scope=False)
        self.pop_scope()
        self.current_method = None

    # ----- scope helpers -----

    def push_scope(self):
        self.scopes.append({})

    def pop_scope(self):
        self.scopes.pop()

    def declare(self, name, type_, line, col):
        scope = self.scopes[-1]
        if name in scope:
            raise SemanticError(f"'{name}' is already defined in this scope", line, col)
        scope[name] = type_

    def lookup(self, name):
        """Search block scopes (innermost first). Returns type or None."""
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    # ---------- statements ----------

    def _check_block(self, block: A.Block, new_scope=True):
        if new_scope:
            self.push_scope()
        for stmt in block.statements:
            self._check_stmt(stmt)
        if new_scope:
            self.pop_scope()

    def _check_stmt(self, stmt):
        if isinstance(stmt, A.Block):
            self._check_block(stmt)
        elif isinstance(stmt, A.VarDecl):
            self._check_var_decl(stmt)
        elif isinstance(stmt, A.ExprStmt):
            self.type_of(stmt.expr)
        elif isinstance(stmt, A.PrintStmt):
            t = self.type_of(stmt.expr)
            if t not in ("int", "boolean"):
                raise SemanticError(
                    f"System.out.println expects an int or boolean argument, got {t}",
                    stmt.line,
                    stmt.col,
                )
        elif isinstance(stmt, A.IfStmt):
            self._require_type(stmt.condition, "boolean")
            self._check_stmt(stmt.then_block)
            if stmt.else_block is not None:
                self._check_stmt(stmt.else_block)
        elif isinstance(stmt, A.WhileStmt):
            self._require_type(stmt.condition, "boolean")
            self.loop_depth += 1
            self._check_stmt(stmt.body)
            self.loop_depth -= 1
        elif isinstance(stmt, A.BreakStmt):
            if self.loop_depth == 0:
                raise SemanticError(
                    "'break' used outside of a loop", stmt.line, stmt.col
                )
        elif isinstance(stmt, A.ContinueStmt):
            if self.loop_depth == 0:
                raise SemanticError(
                    "'continue' used outside of a loop", stmt.line, stmt.col
                )
        elif isinstance(stmt, A.ReturnStmt):
            ret_t = self.current_method.return_type
            if stmt.value is None:
                if ret_t != "void":
                    raise SemanticError(
                        f"method '{self.current_method.name}' must return a {ret_t}",
                        stmt.line,
                        stmt.col,
                    )
            else:
                val_t = self.type_of(stmt.value)
                if ret_t == "void" or not self.is_assignable(ret_t, val_t):
                    raise SemanticError(
                        f"cannot return {val_t} from method returning {ret_t}",
                        stmt.line,
                        stmt.col,
                    )
        else:
            raise SemanticError(
                f"unhandled statement type {type(stmt).__name__}",
                getattr(stmt, "line", None),
            )

    def _check_var_decl(self, decl: A.VarDecl):
        if decl.type not in PRIMITIVE_TYPES and decl.type not in self.classes:
            raise SemanticError(f"unknown type '{decl.type}'", decl.line, decl.col)
        if decl.init is not None:
            init_t = self.type_of(decl.init)
            if not self.is_assignable(decl.type, init_t):
                raise SemanticError(
                    f"cannot assign {init_t} to variable '{decl.name}' of type {decl.type}",
                    decl.line,
                    decl.col,
                )
        self.declare(decl.name, decl.type, decl.line, decl.col)

    def _require_type(self, expr, expected):
        t = self.type_of(expr)
        if t != expected:
            raise SemanticError(f"expected {expected} but got {t}", expr.line, expr.col)

    # ---------- expressions -> type ----------
    #
    # NOTE for codegen: every expression node gets annotated with
    # `.resolved_type` here. Nodes that resolve to a field/method also get
    # `.owner_class` set to the name of the class that actually *declares*
    # that member (which may be an ancestor) -- codegen uses this to build
    # the correct chain of `.super.super....` accesses.

    def _settype(self, expr, t, owner_class=None):
        expr.resolved_type = t
        if owner_class is not None:
            expr.owner_class = owner_class
        return t

    def type_of(self, expr) -> str:
        if isinstance(expr, A.IntLiteral):
            return self._settype(expr, "int")
        if isinstance(expr, A.BoolLiteral):
            return self._settype(expr, "boolean")
        if isinstance(expr, A.ThisExpr):
            if self.current_method.is_static:
                raise SemanticError(
                    "'this' cannot be used in a static method", expr.line, expr.col
                )
            return self._settype(expr, self.current_class.name)
        if isinstance(expr, A.Identifier):
            return self._type_of_identifier(expr)
        if isinstance(expr, A.FieldAccess):
            return self._type_of_field_access(expr)
        if isinstance(expr, A.Assign):
            return self._type_of_assign(expr)
        if isinstance(expr, A.BinaryOp):
            return self._type_of_binop(expr)
        if isinstance(expr, A.UnaryOp):
            return self._type_of_unary(expr)
        if isinstance(expr, A.MethodCall):
            return self._type_of_call(expr)
        if isinstance(expr, A.NewObject):
            if expr.class_name not in self.classes:
                raise SemanticError(
                    f"unknown class '{expr.class_name}'", expr.line, expr.col
                )
            return self._settype(expr, expr.class_name)
        raise SemanticError(
            f"unhandled expression type {type(expr).__name__}",
            getattr(expr, "line", None),
        )

    def _type_of_identifier(self, expr: A.Identifier):
        # 1. local variable / parameter (innermost scope wins)
        t = self.lookup(expr.name)
        if t is not None:
            expr.is_local = True
            return self._settype(expr, t)
        # 2. instance field of the current class (implicit `this.`)
        owner, field = self.current_class.find_field(expr.name)
        if field is not None:
            if self.current_method.is_static and not field.is_static:
                raise SemanticError(
                    f"cannot access instance field '{expr.name}' from a static method",
                    expr.line,
                    expr.col,
                )
            expr.is_local = False
            return self._settype(expr, field.type, owner_class=owner.name)
        raise SemanticError(f"'{expr.name}' is not defined", expr.line, expr.col)

    def _type_of_field_access(self, expr: A.FieldAccess):
        obj_t = self.type_of(expr.obj)
        cls = self.classes.get(obj_t)
        if cls is None:
            raise SemanticError(
                f"cannot access field '{expr.name}' on non-object type {obj_t}",
                expr.line,
                expr.col,
            )
        owner, field = cls.find_field(expr.name)
        if field is None:
            raise SemanticError(
                f"'{expr.name}' is not a field of {obj_t}", expr.line, expr.col
            )
        return self._settype(expr, field.type, owner_class=owner.name)

    def _type_of_assign(self, expr: A.Assign):
        target_t = self.type_of(expr.target)
        value_t = self.type_of(expr.value)
        if not self.is_assignable(target_t, value_t):
            raise SemanticError(
                f"cannot assign {value_t} to {target_t}", expr.line, expr.col
            )
        return self._settype(expr, target_t)

    def _type_of_binop(self, expr: A.BinaryOp):
        lt = self.type_of(expr.left)
        rt = self.type_of(expr.right)
        op = expr.op

        arithmetic = {"+", "-", "*", "/", "%"}
        relational = {"<", ">", "<=", ">="}
        equality = {"==", "!="}
        logical = {"&&", "||"}

        if op in arithmetic:
            if lt != "int" or rt != "int":
                raise SemanticError(
                    f"operator '{op}' requires int operands, got {lt} and {rt}",
                    expr.line,
                    expr.col,
                )
            return self._settype(expr, "int")
        if op in relational:
            if lt != "int" or rt != "int":
                raise SemanticError(
                    f"operator '{op}' requires int operands, got {lt} and {rt}",
                    expr.line,
                    expr.col,
                )
            return self._settype(expr, "boolean")
        if op in equality:
            if not (self.is_assignable(lt, rt) or self.is_assignable(rt, lt)):
                raise SemanticError(
                    f"cannot compare {lt} and {rt}", expr.line, expr.col
                )
            return self._settype(expr, "boolean")
        if op in logical:
            if lt != "boolean" or rt != "boolean":
                raise SemanticError(
                    f"operator '{op}' requires boolean operands, got {lt} and {rt}",
                    expr.line,
                    expr.col,
                )
            return self._settype(expr, "boolean")
        raise SemanticError(f"unknown operator '{op}'", expr.line, expr.col)

    def _type_of_unary(self, expr: A.UnaryOp):
        t = self.type_of(expr.operand)
        if expr.op == "!":
            if t != "boolean":
                raise SemanticError(
                    f"'!' requires a boolean operand, got {t}", expr.line, expr.col
                )
            return self._settype(expr, "boolean")
        if expr.op == "-":
            if t != "int":
                raise SemanticError(
                    f"unary '-' requires an int operand, got {t}", expr.line, expr.col
                )
            return self._settype(expr, "int")
        raise SemanticError(f"unknown unary operator '{expr.op}'", expr.line, expr.col)

    def _type_of_call(self, expr: A.MethodCall):
        if expr.obj is None:
            cls = self.current_class
        else:
            obj_t = self.type_of(expr.obj)
            cls = self.classes.get(obj_t)
            if cls is None:
                raise SemanticError(
                    f"cannot call method on non-object type {obj_t}",
                    expr.line,
                    expr.col,
                )

        owner, method = cls.find_method(expr.name)
        if method is None:
            raise SemanticError(
                f"'{expr.name}' is not a method of {cls.name}", expr.line, expr.col
            )

        if len(method.params) != len(expr.args):
            raise SemanticError(
                f"'{expr.name}' expects {len(method.params)} argument(s) but got {len(expr.args)}",
                expr.line,
                expr.col,
            )
        for param, arg in zip(method.params, expr.args):
            arg_t = self.type_of(arg)
            if not self.is_assignable(param.type, arg_t):
                raise SemanticError(
                    f"argument for '{param.name}' expected {param.type} but got {arg_t}",
                    arg.line,
                    arg.col,
                )
        # remember the *static* type of the receiver and where the method is
        # actually declared -- codegen needs both to build the right
        # `obj->super.super...->function_x(obj_as_owner, args)` call.
        expr.receiver_static_class = cls.name
        return self._settype(expr, method.return_type, owner_class=owner.name)

    # ---------- type compatibility ----------

    def is_assignable(self, target_t, value_t) -> bool:
        if target_t == value_t:
            return True
        if target_t in PRIMITIVE_TYPES or value_t in PRIMITIVE_TYPES:
            return False
        target_cls = self.classes.get(target_t)
        value_cls = self.classes.get(value_t)
        if target_cls is None or value_cls is None:
            return False
        return value_cls.is_subclass_of(target_cls)


def analyze(program: A.Program):
    return SemanticAnalyzer(program).analyze()
