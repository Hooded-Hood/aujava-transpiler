"""
Code generator: AST (annotated by semantic.py) -> C source.

Design (read this before extending):

* Every AUJava class becomes a C struct. Inheritance is modeled by
  EMBEDDING the superclass struct as the first member, named `super`
  (matches the classic "C struct inheritance" trick):

      struct A { int x; int (*function_test)(void*); };
      struct B { struct A super; int y; int (*function_test)(void*); };

  Only fields/methods a class *declares itself* (including overrides)
  get their own struct member. Inherited-but-not-overridden members are
  reached through the `.super` chain (e.g. `self->super.x`).

* Every method (incl. overrides) becomes a free C function named
  `<Class>_function_<name>`, taking the object pointer as an untyped
  `void* self_raw` first argument (classic OOP-in-C). Each class also
  stores, for every method slot it has, a pointer to the correct
  (possibly overridden) implementation -- set up once in the
  constructor `new_<Class>()`. That gives us dynamic dispatch: calling
  `obj->function_foo(obj, ...)` always runs the right override,
  regardless of the static type of `obj`.

* Expressions are lowered TAC-style: every literal/operation gets a
  fresh `_t_N` temporary, e.g. `1 + 2` becomes:
      int _t_1 = 1;
      int _t_2 = 2;
      int _t_3 = _t_1 + _t_2;
  Local variable reads are NOT copied into a temp (that would be
  wasteful busywork, not real TAC) -- they're referenced directly.

* Control flow (if/else/while/break/continue) is emitted using goto/label
  TAC as required by the project spec:
      if/else  ->  if (!cond) goto if_else_N; if_then_N: ... goto if_end_N; if_else_N: ... if_end_N:
      while    ->  loop_start_N: if (!cond) goto loop_end_N; ... goto loop_start_N; loop_end_N:
      break    ->  goto loop_end_N;
      continue ->  goto loop_start_N;
  A stack of (start_label, end_label) pairs tracks nested loops.
"""

from . import ast_nodes as A
from .semantic import ClassInfo
from .errors import CodeGenError

PRIMITIVE_CTYPES = {"int": "int", "boolean": "int", "void": "void"}


def ctype_of(type_name: str) -> str:
    if type_name in PRIMITIVE_CTYPES:
        return PRIMITIVE_CTYPES[type_name]
    if type_name == "String[]":
        return "char**"
    return f"struct {type_name}*"


def super_path(from_cls: ClassInfo, to_cls: ClassInfo) -> str:
    """Dotted `.super.super...` path to walk from `from_cls` down to the
    struct level owned by `to_cls`. Empty string if they're the same class."""
    if from_cls is to_cls:
        return ""
    parts = []
    c = from_cls
    while c is not to_cls:
        if c is None:
            raise CodeGenError(f"{to_cls.name} is not an ancestor of {from_cls.name}")
        parts.append("super")
        c = c.superclass
    return ".".join(parts)


class MethodBodyGen:
    """Generates the C statements for a single method body."""

    def __init__(self, classes, cls: ClassInfo, method: A.MethodDecl):
        self.classes = classes
        self.cls = cls
        self.method = method
        self.lines = []
        self.temp_count = 0
        self.label_count = 0
        self.loop_stack = []
        self.level = 1  # indentation level (1 = inside the function braces)

    def new_temp(self):
        self.temp_count += 1
        return f"_t_{self.temp_count}"

    def new_label(self, prefix=""):
        self.label_count += 1
        return f"{prefix}_{self.label_count}"

    def emit(self, text):
        self.lines.append(("    " * self.level) + text)

    # ---------- statements ----------

    def gen_stmts_flat(self, block: A.Block):
        """Emit a block's statements without adding an extra brace pair
        (used when the caller already opened one, e.g. method/if/while bodies)."""
        for stmt in block.statements:
            self.gen_stmt(stmt)

    def gen_stmt(self, stmt):
        if isinstance(stmt, A.Block):
            self.emit("{")
            self.level += 1
            self.gen_stmts_flat(stmt)
            self.level -= 1
            self.emit("}")
        elif isinstance(stmt, A.VarDecl):
            ctype = ctype_of(stmt.type)
            if stmt.init is not None:
                val = self.gen_expr(stmt.init)
                self.emit(f"{ctype} {stmt.name} = {val};")
            else:
                self.emit(f"{ctype} {stmt.name};")
        elif isinstance(stmt, A.ExprStmt):
            self.gen_expr(stmt.expr)  # side effects only; discard the value
        elif isinstance(stmt, A.PrintStmt):
            val = self.gen_expr(stmt.expr)
            self.emit(f'printf("%d\\n", {val});')
        elif isinstance(stmt, A.IfStmt):
            cond = self.gen_expr(stmt.condition)
            else_label = self.new_label("if_else")
            end_label = self.new_label("if_end")
            if stmt.else_block is not None:
                self.emit(f"if (!({cond})) goto {else_label};")
                then_label = self.new_label("if_then")
                self.emit(f"{then_label}:")
                self._gen_body(stmt.then_block)
                self.emit(f"goto {end_label};")
                self.emit(f"{else_label}:")
                self._gen_body(stmt.else_block)
                self.emit(f"{end_label}:")
            else:
                self.emit(f"if (!({cond})) goto {end_label};")
                self._gen_body(stmt.then_block)
                self.emit(f"{end_label}:")
        elif isinstance(stmt, A.WhileStmt):
            start_label = self.new_label("loop_start")
            end_label = self.new_label("loop_end")
            self.loop_stack.append((start_label, end_label))
            self.emit(f"{start_label}:")
            cond = self.gen_expr(stmt.condition)
            self.emit(f"if (!({cond})) goto {end_label};")
            self._gen_body(stmt.body)
            self.emit(f"goto {start_label};")
            self.emit(f"{end_label}:")
            self.loop_stack.pop()
        elif isinstance(stmt, A.BreakStmt):
            if not self.loop_stack:
                raise CodeGenError("'break' used outside of a loop")
            _, end_label = self.loop_stack[-1]
            self.emit(f"goto {end_label};")
        elif isinstance(stmt, A.ContinueStmt):
            if not self.loop_stack:
                raise CodeGenError("'continue' used outside of a loop")
            start_label, _ = self.loop_stack[-1]
            self.emit(f"goto {start_label};")
        elif isinstance(stmt, A.ReturnStmt):
            if stmt.value is None:
                self.emit("return;")
            else:
                val = self.gen_expr(stmt.value)
                self.emit(f"return {val};")
        else:
            raise CodeGenError(f"unhandled statement {type(stmt).__name__}")

    def _gen_body(self, node):
        """Body of if/while: flatten a Block, or just emit a single statement."""
        if isinstance(node, A.Block):
            self.gen_stmts_flat(node)
        else:
            self.gen_stmt(node)

    # ---------- expressions ----------

    def gen_expr(self, expr) -> str:
        if isinstance(expr, A.IntLiteral):
            t = self.new_temp()
            self.emit(f"int {t} = {expr.value};")
            return t
        if isinstance(expr, A.BoolLiteral):
            t = self.new_temp()
            self.emit(f"int {t} = {1 if expr.value else 0};")
            return t
        if isinstance(expr, A.ThisExpr):
            return "self"
        if isinstance(expr, A.Identifier):
            return self._gen_identifier(expr)
        if isinstance(expr, A.FieldAccess):
            return self._gen_field_access(expr)
        if isinstance(expr, A.Assign):
            return self._gen_assign(expr)
        if isinstance(expr, A.BinaryOp):
            return self._gen_binop(expr)
        if isinstance(expr, A.UnaryOp):
            return self._gen_unary(expr)
        if isinstance(expr, A.MethodCall):
            return self._gen_call(expr)
        if isinstance(expr, A.NewObject):
            t = self.new_temp()
            self.emit(f"struct {expr.class_name}* {t} = new_{expr.class_name}();")
            return t
        raise CodeGenError(f"unhandled expression {type(expr).__name__}")

    def _gen_identifier(self, expr: A.Identifier) -> str:
        if getattr(expr, "is_local", True):
            return expr.name
        owner = self.classes[expr.owner_class]
        field = owner.fields[expr.name]
        if field.is_static:
            return f"{owner.name}__{expr.name}"
        path = super_path(self.cls, owner)
        return f"self->{(path + '.') if path else ''}{expr.name}"

    def _gen_field_access(self, expr: A.FieldAccess) -> str:
        obj_val = self.gen_expr(expr.obj)
        obj_static_cls = self.classes[expr.obj.resolved_type]
        owner = self.classes[expr.owner_class]
        field = owner.fields[expr.name]
        if field.is_static:
            return f"{owner.name}__{expr.name}"
        path = super_path(obj_static_cls, owner)
        return f"{obj_val}->{(path + '.') if path else ''}{expr.name}"

    def _gen_assign(self, expr: A.Assign) -> str:
        target = self.gen_expr(expr.target)
        val = self.gen_expr(expr.value)
        self.emit(f"{target} = {val};")
        return target

    def _gen_binop(self, expr: A.BinaryOp) -> str:
        left = self.gen_expr(expr.left)
        right = self.gen_expr(expr.right)
        t = self.new_temp()
        self.emit(f"int {t} = {left} {expr.op} {right};")
        return t

    def _gen_unary(self, expr: A.UnaryOp) -> str:
        val = self.gen_expr(expr.operand)
        t = self.new_temp()
        self.emit(f"int {t} = {expr.op}{val};")
        return t

    def _gen_call(self, expr: A.MethodCall) -> str:
        static_cls = self.classes[expr.receiver_static_class]
        owner = self.classes[expr.owner_class]
        method = owner.methods[expr.name]

        arg_vals = [self.gen_expr(a) for a in expr.args]

        if method.is_static:
            call = f"{owner.name}_function_{expr.name}(" + ", ".join(arg_vals) + ")"
        else:
            receiver = "self" if expr.obj is None else self.gen_expr(expr.obj)
            path = super_path(static_cls, owner)
            fn_ptr = f"{receiver}->{(path + '.') if path else ''}function_{expr.name}"
            args = ", ".join([receiver] + arg_vals)
            call = f"{fn_ptr}({args})"

        if expr.resolved_type == "void":
            self.emit(f"{call};")
            return "0"  # dummy: void calls should never have their "value" used
        t = self.new_temp()
        self.emit(f"{ctype_of(expr.resolved_type)} {t} = {call};")
        return t


class CodeGenerator:
    def __init__(self, program: A.Program, classes: dict):
        self.program = program
        self.classes = classes

    def generate(self) -> str:
        order = self._topo_order()
        lines = ["#include <stdio.h>", "#include <stdlib.h>", ""]

        for cls in order:
            lines.append(f"struct {cls.name};")
        lines.append("")

        static_field_lines = self._static_field_globals(order)
        if static_field_lines:
            lines.extend(static_field_lines)
            lines.append("")

        for cls in order:
            lines.extend(self._emit_struct(cls))
            lines.append("")

        for cls in order:
            lines.append(f"struct {cls.name}* new_{cls.name}(void);")
            for m in cls.decl.methods:
                lines.append(self._method_prototype(cls, m) + ";")
        lines.append("")

        for cls in order:
            lines.extend(self._emit_constructor(cls))
            lines.append("")

        main_cls, main_method = self._find_main(order)
        for cls in order:
            for m in cls.decl.methods:
                lines.extend(self._emit_method(cls, m))
                lines.append("")

        lines.extend(self._emit_main_wrapper(main_cls, main_method))
        return "\n".join(lines) + "\n"

    # ---------- ordering ----------

    def _topo_order(self):
        order = []
        placed = set()
        remaining = list(self.classes.values())
        while remaining:
            progressed = False
            for cls in list(remaining):
                if cls.superclass is None or cls.superclass.name in placed:
                    order.append(cls)
                    placed.add(cls.name)
                    remaining.remove(cls)
                    progressed = True
            if not progressed:
                raise CodeGenError("could not order classes (unexpected cycle)")
        return order

    def _find_main(self, order):
        for cls in order:
            for m in cls.decl.methods:
                if m.is_main:
                    return cls, m
        raise CodeGenError(
            "no main method found (should have been caught by semantic analysis)"
        )

    # ---------- struct / prototypes ----------

    def _static_field_globals(self, order):
        lines = []
        for cls in order:
            for f in cls.decl.fields:
                if f.is_static:
                    lines.append(f"{ctype_of(f.type)} {cls.name}__{f.name};")
        return lines

    def _emit_struct(self, cls: ClassInfo):
        lines = [f"struct {cls.name} {{"]
        if cls.superclass is not None:
            lines.append(f"    struct {cls.superclass.name} super;")
        for f in cls.decl.fields:
            if f.is_static:
                continue
            lines.append(f"    {ctype_of(f.type)} {f.name};")
        for m in cls.decl.methods:
            if m.is_static:
                continue
            param_types = ", ".join(ctype_of(p.type) for p in m.params)
            sig = "void*" + (", " + param_types if param_types else "")
            lines.append(f"    {ctype_of(m.return_type)} (*function_{m.name})({sig});")
        lines.append("};")
        return lines

    def _method_prototype(self, cls: ClassInfo, m: A.MethodDecl) -> str:
        params = ", ".join(f"{ctype_of(p.type)} {p.name}" for p in m.params)
        if m.is_static:
            sig = params
        else:
            sig = "void* self_raw" + (", " + params if params else "")
        return f"{ctype_of(m.return_type)} {cls.name}_function_{m.name}({sig})"

    # ---------- constructor ----------

    def _emit_constructor(self, cls: ClassInfo):
        lines = [f"struct {cls.name}* new_{cls.name}(void) {{"]
        lines.append(
            f"    struct {cls.name}* self = (struct {cls.name}*) malloc(sizeof(struct {cls.name}));"
        )

        chain = [cls]
        c = cls.superclass
        while c is not None:
            chain.append(c)
            c = c.superclass

        for owner_level in chain:
            path = super_path(cls, owner_level)
            prefix = "self->" + (path + "." if path else "")
            for m in owner_level.decl.methods:
                if m.is_static:
                    continue
                impl_owner, _ = cls.find_method(m.name)
                lines.append(
                    f"    {prefix}function_{m.name} = {impl_owner.name}_function_{m.name};"
                )

        lines.append("    return self;")
        lines.append("}")
        return lines

    # ---------- method bodies ----------

    def _emit_method(self, cls: ClassInfo, m: A.MethodDecl):
        gen = MethodBodyGen(self.classes, cls, m)
        lines = [self._method_prototype(cls, m) + " {"]
        if not m.is_static:
            lines.append(
                f"    struct {cls.name}* self = (struct {cls.name}*) self_raw;"
            )
        gen.gen_stmts_flat(m.body)
        lines.extend(gen.lines)
        lines.append("}")
        return lines

    def _emit_main_wrapper(self, main_cls: ClassInfo, main_method: A.MethodDecl):
        return [
            "int main(int argc, char** argv) {",
            "    (void)argc;",
            f"    {main_cls.name}_function_{main_method.name}(argv);",
            "    return 0;",
            "}",
        ]


def generate(program: A.Program, classes: dict) -> str:
    return CodeGenerator(program, classes).generate()
