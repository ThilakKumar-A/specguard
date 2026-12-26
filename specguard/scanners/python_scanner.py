"""Python scanner built on the standard-library AST.

It extracts symbols with a *semantic* hash (whitespace, comments and docstrings
do not change it) and candidate behaviour rules backed by evidence:

* guard clauses      ``if cond: raise / abort / return 4xx``
* business branches  ``if total > 1000: discount = 0.1``
* constants          ``MAX_DISCOUNT = 0.3``
* routes             ``@router.post("/invoices", status_code=201)``
* permissions        ``@require_role("admin")`` / ``Depends(require_role("admin"))``
* model fields       ``amount: Decimal = Field(gt=0)`` in ORM / Pydantic models
"""
from __future__ import annotations

import ast
import copy
import re
from collections import defaultdict

from ..model import ExtractedRule, Route, ScanResult, Symbol, sha

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
ROUTE_ATTRS = HTTP_METHODS | {"route", "api_route", "websocket"}
MODEL_BASES = {"Base", "Model", "SQLModel", "BaseModel", "Document", "DeclarativeBase", "TypedDict"}
MODEL_NAME_RE = re.compile(r"(Model|Schema|Entity|DTO|Record)(Mixin)?$|^\w*Base$")
PERM_RE = re.compile(r"(role|permission|perm|scope|admin|authori[sz]e|requires?_|_required|login|authenticated)", re.I)
REJECT_CALLS = {"abort", "HTTPException", "PermissionDenied", "Forbidden", "BadRequest",
                "ValidationError", "Http404", "NotFound", "Unauthorized"}
TEST_FILE_RE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$|(^|/)tests?/")


def is_test_path(path: str) -> bool:
    return bool(TEST_FILE_RE.search(path))


def _docstring_owners(node: ast.AST) -> list:
    out = []
    for n in ast.walk(node):
        body = getattr(n, "body", None)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) and body:
            if isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                out.append((n, body))
    return out


def _strip_docstrings(node: ast.AST) -> ast.AST:
    node = copy.deepcopy(node)
    for n, body in _docstring_owners(node):
        n.body = body[1:] or [ast.Pass()]
    return node


def semantic_hash(node: ast.AST) -> str:
    # Same text as ast.dump(_strip_docstrings(node)), without copying the tree: docstrings are
    # taken out in place for the dump and put back. Copying every function was most of the
    # scan time on large apps.
    owners = _docstring_owners(node)
    try:
        for n, body in owners:
            n.body = body[1:] or [ast.Pass()]
        return sha(ast.dump(node, include_attributes=False), 16)
    finally:
        for n, body in owners:
            n.body = body


def _call_name(func: ast.AST) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _short(text: str, n: int = 140) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _subject(test: ast.AST) -> str:
    names = set()
    for n in ast.walk(test):
        if isinstance(n, ast.Attribute):
            d = _dotted(n)
            if d:
                names.add(d)
        elif isinstance(n, ast.Name) and n.id not in {"True", "False", "None"}:
            names.add(n.id)
    # drop prefixes that are covered by a longer dotted name (user + user.role -> user.role)
    keep = {x for x in names if not any(o != x and o.startswith(x + ".") for o in names)}
    return ",".join(sorted(keep)) or "_"


def _has_const_compare(test: ast.AST) -> bool:
    for n in ast.walk(test):
        if isinstance(n, ast.Compare):
            for side in [n.left, *n.comparators]:
                if isinstance(side, ast.Constant) or (
                        isinstance(side, ast.UnaryOp) and isinstance(side.operand, ast.Constant)):
                    return True
                if isinstance(side, (ast.List, ast.Tuple, ast.Set)) and all(
                        isinstance(e, ast.Constant) for e in side.elts):
                    return True
                if isinstance(side, ast.Name) and side.id.isupper():
                    return True
    return False


def _status_from_return(node: ast.Return) -> int | None:
    v = node.value
    if isinstance(v, ast.Tuple):
        for e in v.elts:
            if isinstance(e, ast.Constant) and isinstance(e.value, int) and 400 <= e.value < 600:
                return e.value
    if isinstance(v, ast.Call):
        for kw in v.keywords:
            if kw.arg in ("status_code", "status") and isinstance(kw.value, ast.Constant) \
                    and isinstance(kw.value.value, int) and kw.value.value >= 400:
                return kw.value.value
    return None


def _rejection(stmts: list) -> str | None:
    """If a block rejects (raise / abort / 4xx return) describe how."""
    for s in stmts:
        if isinstance(s, ast.Raise):
            exc = s.exc
            if exc is None:
                return "re-raises"
            name = _call_name(exc.func) if isinstance(exc, ast.Call) else _dotted(exc)
            msg = ""
            if isinstance(exc, ast.Call):
                for a in [*exc.args, *[k.value for k in exc.keywords]]:
                    if isinstance(a, ast.Constant) and isinstance(a.value, (str, int)):
                        msg += f" {a.value!r}"
            return f"raises {name}{msg}".strip()
        if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and _call_name(s.value.func) in REJECT_CALLS:
            args = " ".join(repr(a.value) for a in s.value.args if isinstance(a, ast.Constant))
            return f"{_call_name(s.value.func)} {args}".strip()
        if isinstance(s, ast.Return):
            code = _status_from_return(s)
            if code:
                return f"returns HTTP {code}"
            if isinstance(s.value, ast.Call) and _call_name(s.value.func) in REJECT_CALLS:
                return f"returns {_call_name(s.value.func)}"
    return None


def _is_dispatch(test: ast.AST) -> bool:
    src = ast.unparse(test)
    return bool(re.fullmatch(r"(request|req|self\.request)\.method\s*(==|!=|in)\s*.+", src))


def _validation_error(stmts: list) -> str | None:
    """Form-style validation: `error = 'Username is required.'` / `flash('...')` / `errors.append('...')`."""
    for s in stmts:
        if isinstance(s, ast.Assign) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str):
            if any(isinstance(t, ast.Name) and re.search(r"err|message|msg", t.id, re.I) for t in s.targets):
                return f"error {s.value.value!r}"
        if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call):
            name = _call_name(s.value.func)
            if name in ("flash", "append", "add_error") and s.value.args and isinstance(s.value.args[0], ast.Constant):
                if name != "append" or re.search(r"err", _dotted(s.value.func), re.I):
                    return f"{name} {s.value.args[0].value!r}"
    return None


def _effects(stmts: list) -> str:
    out = []
    for s in stmts:
        if isinstance(s, ast.AnnAssign):
            # a type annotation is not behaviour: `x: Lifespan = f()` behaves like `x = f()`
            out.append(f"{ast.unparse(s.target)} = {ast.unparse(s.value)}" if s.value is not None else "")
        elif isinstance(s, (ast.Assign, ast.AugAssign, ast.Return)):
            out.append(ast.unparse(s))
    return "; ".join(o for o in out if o)


class _Ctx:
    def __init__(self, path: str, text: str):
        self.path = path
        self.lines = text.splitlines()
        self.res = ScanResult()
        self.prefixes: dict[str, str] = {}
        self.ordinals: dict = defaultdict(int)
        self.is_test = is_test_path(path)
        self.models: set[str] = set()

    def src(self, node) -> str:
        end = getattr(node, "end_lineno", node.lineno)
        return "\n".join(self.lines[node.lineno - 1:end])

    def add_rule(self, kind, statement, fingerprint, subject, symbol, node):
        k = (symbol, kind, subject)
        ordinal = self.ordinals[k]
        self.ordinals[k] += 1
        self.res.rules.append(ExtractedRule(
            kind=kind, statement=_short(statement, 220), fingerprint=sha(fingerprint, 16),
            subject=subject, symbol=symbol, file=self.path, line=node.lineno,
            code=_short(self.src(node), 400), ordinal=ordinal))


def _collect_prefixes(tree: ast.Module, ctx: _Ctx) -> None:
    """router = APIRouter(prefix="/x") / Blueprint("x", __name__, url_prefix="/x")"""
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            for kw in node.value.keywords:
                if kw.arg in ("prefix", "url_prefix") and isinstance(kw.value, ast.Constant):
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            ctx.prefixes[t.id] = str(kw.value.value).rstrip("/")


def _walk_body(stmts, visit):
    """Visit statements recursively without entering nested function / class definitions."""
    for s in stmts:
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        visit(s)
        for attr in ("body", "orelse", "finalbody"):
            sub = getattr(s, attr, None)
            if isinstance(sub, list):
                _walk_body(sub, visit)
        for h in getattr(s, "handlers", []) or []:
            _walk_body(h.body, visit)
        for c in getattr(s, "cases", []) or []:
            _walk_body(c.body, visit)


def _function(node, qual: str, ctx: _Ctx, kind: str) -> None:
    calls, refs, strings = set(), set(), []
    plain, own, other = set(), set(), set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            nm = _call_name(n.func)
            if nm:
                calls.add(nm)
                if isinstance(n.func, ast.Name):
                    plain.add(nm)
                elif isinstance(n.func, ast.Attribute):
                    v = n.func.value
                    if (isinstance(v, ast.Name) and v.id in ("self", "cls")) or \
                            (isinstance(v, ast.Call) and _call_name(v.func) == "super"):
                        own.add(nm)
                    else:
                        other.add(nm)
        if isinstance(n, ast.Name):
            refs.add(n.id)
        elif isinstance(n, ast.Attribute):
            refs.add(n.attr)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 200:
            strings.append(n.value)
        elif isinstance(n, ast.JoinedStr):   # f"/invoices/{id}/refund" -> "/invoices/1/refund"
            strings.append("".join(v.value if isinstance(v, ast.Constant) else "1" for v in n.values))
    sym = Symbol(file=ctx.path, qualname=qual, kind=kind, start=node.lineno,
                 end=getattr(node, "end_lineno", node.lineno), norm_hash=semantic_hash(node),
                 lang="python", calls=sorted(calls), refs=sorted(refs), strings=strings[:200],
                 plain_calls=sorted(plain), self_calls=sorted(own), attr_calls=sorted(other),
                 is_test=ctx.is_test, source=ctx.src(node))
    ctx.res.symbols.append(sym)
    if ctx.is_test:
        return

    # routes & permissions from decorators
    for dec in node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        name = _call_name(target)
        if isinstance(dec, ast.Call) and name in ROUTE_ATTRS and dec.args \
                and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
            owner = _dotted(target.value) if isinstance(target, ast.Attribute) else ""
            path = ctx.prefixes.get(owner, "") + dec.args[0].value
            methods = [name.upper()] if name in HTTP_METHODS else ["GET"]
            status = ""
            for kw in dec.keywords:
                if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                    methods = [str(e.value).upper() for e in kw.value.elts if isinstance(e, ast.Constant)]
                if kw.arg == "status_code" and isinstance(kw.value, ast.Constant):
                    status = f" -> {kw.value.value}"
            for m in methods:
                ctx.res.routes.append(Route(method=m, path=path or "/", handler=sym.key,
                                            file=ctx.path, line=node.lineno))
                ctx.add_rule("route", f"Exposes {m} {path}{status}", f"{m} {path}{status}",
                             f"{m} {path}", qual, dec)
        if isinstance(dec, ast.Call) and name not in ROUTE_ATTRS and PERM_RE.search(name or ""):
            args = [repr(a.value) for a in dec.args if isinstance(a, ast.Constant)]
            ctx.add_rule("permission", f"Requires {name}({', '.join(args)})",
                         f"{name}({','.join(sorted(args))})", "permission", qual, dec)
        elif isinstance(dec, ast.Name) and PERM_RE.search(dec.id):
            ctx.add_rule("permission", f"Requires {dec.id}", dec.id, "permission", qual, dec)

    # permissions injected as dependencies:  user = Depends(require_role("admin"))
    for default in [*node.args.defaults, *node.args.kw_defaults]:
        if default is None:
            continue
        for n in ast.walk(default):
            if isinstance(n, ast.Call) and PERM_RE.search(_call_name(n.func) or ""):
                args = [repr(a.value) for a in n.args if isinstance(a, ast.Constant)]
                if args:
                    ctx.add_rule("permission", f"Requires {_call_name(n.func)}({', '.join(args)})",
                                 f"{_call_name(n.func)}({','.join(sorted(args))})", "permission", qual, n)

    def visit(s):
        if isinstance(s, ast.If):
            cond = ast.unparse(s.test)
            if _is_dispatch(s.test):     # `if request.method == "POST"`: plumbing, not a business rule
                return
            rej = _rejection(s.body) or _validation_error(s.body)
            if rej:
                ctx.add_rule("guard", f"Rejects when `{cond}`: {rej}",
                             ast.dump(s.test) + "|" + rej, _subject(s.test), qual, s)
            elif _has_const_compare(s.test):
                eff = _effects(s.body)
                if eff:
                    ctx.add_rule("branch", f"When `{cond}`: {eff}",
                                 ast.dump(s.test) + "|" + eff, _subject(s.test), qual, s)
        elif isinstance(s, ast.Assert):
            cond = ast.unparse(s.test)
            ctx.add_rule("guard", f"Requires `{cond}` (assert)", ast.dump(s.test),
                         _subject(s.test), qual, s)

    _walk_body(node.body, visit)


def _model_class(node: ast.ClassDef, qual: str, ctx: _Ctx) -> None:
    bases = {_call_name(b) or _dotted(b) for b in node.bases}
    # project model bases (RWModel, DBModelMixin, OrderSchema...) count, not only the library ones
    last = {(b or "").rsplit(".", 1)[-1] for b in bases}
    if not (last & MODEL_BASES or last & ctx.models or any(MODEL_NAME_RE.search(b) for b in last)):
        return
    ctx.models.add(node.name)
    for s in node.body:
        if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name):
            fname, ann = s.target.id, ast.unparse(s.annotation)
            val = f" = {ast.unparse(s.value)}" if s.value is not None else ""
        elif isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) \
                and isinstance(s.value, ast.Call):
            fname, ann, val = s.targets[0].id, "", f" = {ast.unparse(s.value)}"
        else:
            continue
        if fname.startswith("_") or fname in ("model_config", "Config", "__tablename__"):
            continue
        text = f"{fname}: {ann}{val}" if ann else f"{fname}{val}"
        ctx.add_rule("field", f"{node.name}.{text}", text, fname, qual, s)


def _visit_defs(stmts, prefix: str, ctx: _Ctx, in_class: bool = False) -> None:
    for node in stmts:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qual = f"{prefix}{node.name}"
            _function(node, qual, ctx, "method" if in_class else "function")
            _visit_defs(node.body, qual + ".", ctx)
        elif isinstance(node, ast.ClassDef):
            qual = f"{prefix}{node.name}"
            ctx.res.symbols.append(Symbol(
                file=ctx.path, qualname=qual, kind="class", start=node.lineno,
                end=getattr(node, "end_lineno", node.lineno), lang="python",
                norm_hash=semantic_hash(node), is_test=ctx.is_test,
                refs=sorted({_dotted(b) for b in node.bases}), source=ctx.src(node)))
            if not ctx.is_test:
                _model_class(node, qual, ctx)
            _visit_defs(node.body, qual + ".", ctx, in_class=True)


def _constants(tree: ast.Module, ctx: _Ctx) -> None:
    def literal(v):
        if isinstance(v, ast.Constant):
            return True
        if isinstance(v, ast.UnaryOp):
            return literal(v.operand)
        if isinstance(v, ast.BinOp):
            return literal(v.left) and literal(v.right)
        if isinstance(v, (ast.List, ast.Tuple, ast.Set)):
            return all(literal(e) for e in v.elts)
        if isinstance(v, ast.Dict):
            return all(k is not None and literal(k) and literal(x) for k, x in zip(v.keys, v.values))
        return False

    for node in tree.body:
        targets, value = [], None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        for t in targets:
            empty = isinstance(value, (ast.List, ast.Tuple, ast.Set)) and not value.elts or \
                isinstance(value, ast.Dict) and not value.keys
            if isinstance(t, ast.Name) and t.id.isupper() and len(t.id) > 1 and literal(value) and not empty:
                qual = t.id
                ctx.res.symbols.append(Symbol(
                    file=ctx.path, qualname=qual, kind="constant", start=node.lineno,
                    end=getattr(node, "end_lineno", node.lineno), lang="python",
                    norm_hash=sha(ast.dump(value), 16), is_test=ctx.is_test, source=ctx.src(node)))
                if not ctx.is_test:
                    v = ast.unparse(value)
                    ctx.add_rule("constant", f"{t.id} = {_short(v, 120)}", v, t.id, qual, node)


# ---- Django URLconfs and DRF routers -----------------------------------------------------------
DJANGO_URL_FUNCS = {"path", "re_path", "url"}


def _imports(tree: ast.Module, path: str) -> dict:
    """name -> (module file guess, attribute or None). Relative imports resolve from this file."""
    here = path.rsplit("/", 1)[0] if "/" in path else ""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            if node.level:
                parts = here.split("/") if here else []
                parts = parts[:len(parts) - (node.level - 1)] if node.level > 1 else parts
                base = "/".join(p for p in [*parts, *(node.module or "").split(".")] if p)
            else:
                base = (node.module or "").replace(".", "/")
            for a in node.names:
                name = a.asname or a.name
                # `from pkg import views` is a module; `from pkg.views import details` is a function
                out[name] = (f"{base}/{a.name}.py".lstrip("/"), None, f"{base}.py".lstrip("/"), a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                out[a.asname or a.name] = (a.name.replace(".", "/") + ".py", None, None, None)
    return out


def _django_handler(expr: ast.AST, imports: dict, path: str) -> str | None:
    """`views.details`, `views.Detail.as_view()`, `details` -> 'file::qualname' (file may be a guess)."""
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr == "as_view":
        expr = expr.func.value
    chain = []
    while isinstance(expr, ast.Attribute):
        chain.insert(0, expr.attr)
        expr = expr.value
    if not isinstance(expr, ast.Name):
        return None
    if not chain:                       # a bare name: imported function or defined here
        imp = imports.get(expr.id)
        if imp and imp[2]:
            return f"{imp[2]}::{imp[3]}"
        return f"{path}::{expr.id}"
    imp = imports.get(expr.id)
    if imp:
        return f"{imp[0]}::{'.'.join(chain)}"
    return None


def _django_routes(tree: ast.Module, ctx: "_Ctx") -> None:
    imports = _imports(tree, ctx.path)
    django = any(isinstance(n, ast.ImportFrom) and (n.module or "").startswith(("django.urls", "django.conf.urls"))
                 for n in tree.body) or ctx.path.endswith("urls.py")
    # local includes: path("checks/<uuid:code>/", include(check_urls)) prefixes the check_urls list
    list_prefix = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and _call_name(n.func) in DJANGO_URL_FUNCS and len(n.args) >= 2 \
                and isinstance(n.args[0], (ast.Constant, ast.JoinedStr)) and isinstance(n.args[1], ast.Call) \
                and _call_name(n.args[1].func) == "include" and n.args[1].args \
                and isinstance(n.args[1].args[0], ast.Name):
            list_prefix[n.args[1].args[0].id] = _url_text(n.args[0])
    for stmt in tree.body:
        targets = []
        if isinstance(stmt, ast.Assign):
            targets = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
        elif isinstance(stmt, (ast.AugAssign, ast.AnnAssign)) and isinstance(stmt.target, ast.Name):
            targets = [stmt.target.id]
        prefix = next((list_prefix[t] for t in targets if t in list_prefix), "")
        anchor = targets[0] if targets else "urlpatterns"
        for n in ast.walk(stmt):
            if not isinstance(n, ast.Call):
                continue
            name = _call_name(n.func)
            if django and name in DJANGO_URL_FUNCS and len(n.args) >= 2 \
                    and isinstance(n.args[0], (ast.Constant, ast.JoinedStr)):
                if isinstance(n.args[1], ast.Call) and _call_name(n.args[1].func) == "include":
                    continue
                if isinstance(n.args[1], (ast.Attribute, ast.Name)) and _call_name(n.args[1]) == "urls":
                    continue                                   # admin.site.urls
                handler = _django_handler(n.args[1], imports, ctx.path)
                rpath = "/" + (prefix + _url_text(n.args[0])).lstrip("^/").rstrip("$")
                _add_django_route(ctx, rpath, handler, anchor, n)
            elif name == "register" and isinstance(n.func, ast.Attribute) and len(n.args) >= 2 \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                handler = _django_handler(n.args[1], imports, ctx.path)   # DRF router.register('x', XViewSet)
                if handler:
                    _add_django_route(ctx, "/" + n.args[0].value.strip("^/$") + "/", handler,
                                      _dotted(n.func.value) or "router", n)


def _url_text(node: ast.AST) -> str:
    if isinstance(node, ast.Constant):
        return str(node.value)
    return "".join(v.value if isinstance(v, ast.Constant) else "" for v in node.values)   # f"{prefix}x/"


def _add_django_route(ctx, rpath: str, handler: str | None, anchor: str, node) -> None:
    view = handler.split("::", 1)[1] if handler else "?"
    ctx.res.routes.append(Route(method="ANY", path=rpath, handler=handler or f"{ctx.path}::{anchor}",
                                file=ctx.path, line=node.lineno))
    ctx.add_rule("route", f"Exposes {rpath} -> {view}", f"ANY {rpath} {view}", f"ANY {rpath}", anchor, node)


# Python 3.14 (PEP 758) allows `except A, B:` without brackets. Older interpreters cannot parse
# it, so on a syntax error we add the brackets (same line numbers) and try once more.
_BARE_EXCEPT_RE = re.compile(r"(?m)^([ \t]*except\*?)[ \t]+(?!\()([^:#\n]*,[^:#\n]*?)[ \t]*:")


def _parse(text: str, path: str) -> ast.Module:
    try:
        return ast.parse(text, filename=path)
    except SyntaxError as e:
        fixed = _BARE_EXCEPT_RE.sub(lambda m: m.group(0) if " as " in m.group(2)
                                    else f"{m.group(1)} ({m.group(2).strip()}):", text)
        if fixed == text:
            raise
        try:
            return ast.parse(fixed, filename=path)
        except SyntaxError:
            raise e from None


def scan_python(path: str, text: str) -> ScanResult:
    ctx = _Ctx(path, text)
    try:
        tree = _parse(text, path)
    except (SyntaxError, ValueError) as e:     # ValueError: null bytes
        ctx.res.errors.append((path, f"could not parse: {e}"))
        return ctx.res
    _collect_prefixes(tree, ctx)
    _constants(tree, ctx)
    _visit_defs(tree.body, "", ctx)
    if not ctx.is_test:
        _django_routes(tree, ctx)
    # test module-level refs (imports) help link whole test files
    return ctx.res
