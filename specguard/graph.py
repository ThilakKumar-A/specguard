"""Application graph: features <-> symbols <-> routes <-> rules <-> tests, plus the call graph."""
from __future__ import annotations

import fnmatch
import os
import re
from collections import Counter, defaultdict

from . import gitutil
from .config import SPEC_DIR
from .model import ScanResult, Symbol
from .scanners import is_test_file, language_of, scan_file

GENERIC = {"src", "app", "apps", "lib", "libs", "api", "apis", "routes", "routers", "router",
           "controllers", "controller", "services", "service", "models", "model", "handlers",
           "handler", "views", "view", "core", "common", "utils", "util", "helpers", "helper",
           "index", "main", "__init__", "server", "backend", "frontend", "pkg", "internal", "v1",
           "v2", "v3", "modules", "module", "domain", "entities", "entity", "schemas", "schema", "db",
           "database", "repositories", "repository", "web", "http", "endpoints", "rest", "resources", "init"}
# path segments that name an action, not a resource: /create, /<id>/update
ACTIONS = {"create", "update", "delete", "edit", "new", "list", "add", "remove", "view", "detail", "details",
           "show", "search", "save", "destroy", "get", "set", "hello", "health", "healthz", "ping", "status"}
SUFFIXES = ("_service", "_services", "_controller", "_routes", "_router", "_model", "_models",
            "_handler", "_handlers", "_views", "_api", "_repository", "_repo", "_schema", "_schemas",
            ".service", ".controller", ".routes", ".router", ".model", ".handler", ".api", ".repository")


def singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > 3:
        return word[:-1]
    return word


def _clean(token: str) -> str:
    token = token.lower()
    for s in SUFFIXES:
        if token.endswith(s) and len(token) > len(s):
            token = token[: -len(s)]
    token = re.sub(r"[^a-z0-9_]+", "_", token).strip("_")
    return token


# a plain call whose name fits more functions than this, none in the same file, is left unlinked
AMBIGUOUS = 3
# method names that standard libraries, ORMs and HTTP clients use everywhere: `x.get(...)` is far
# more often a dict, a query or a request than the app's own method of that name
COMMON_METHODS = {
    "get", "set", "post", "put", "patch", "delete", "head", "options", "update", "save", "add", "remove",
    "pop", "push", "append", "extend", "insert", "clear", "copy", "keys", "values", "items", "count",
    "index", "find", "filter", "exclude", "first", "last", "all", "one", "query", "execute", "commit",
    "flush", "refresh", "create", "get_or_create", "bulk_create", "exists", "order_by", "values_list",
    "map", "reduce", "forEach", "some", "every", "includes", "join", "split", "strip", "replace",
    "format", "lower", "upper", "startswith", "endswith", "startsWith", "endsWith", "slice", "splice",
    "concat", "sort", "reverse", "trim", "toString", "then", "catch", "finally", "resolve", "reject",
    "json", "text", "send", "emit", "on", "off", "once", "listen", "close", "open", "read", "write",
    "run", "call", "apply", "bind", "next", "start", "stop", "init", "load", "dump", "loads", "dumps",
    "encode", "decode", "parse", "stringify", "render", "validate", "is_valid", "clean", "has",
    "setdefault", "group", "match", "search", "sub", "test", "exec", "log", "info", "debug", "warn",
    "warning", "error", "exception", "critical", "assign", "freeze", "entries", "fromEntries", "of",
    "from", "isArray", "now", "toISOString", "getTime", "flatMap", "flat", "fill", "size", "length",
}

# language built-ins: a component or helper with the same name (Actual has a React `Error`) must
# not become the callee of every `throw new Error(...)`
BUILTIN_CALLS = {
    "Error", "TypeError", "RangeError", "SyntaxError", "Object", "Array", "String", "Number", "Boolean",
    "Promise", "Date", "Map", "Set", "WeakMap", "WeakSet", "RegExp", "Symbol", "BigInt", "JSON", "Math",
    "parseInt", "parseFloat", "isNaN", "isFinite", "setTimeout", "setInterval", "clearTimeout",
    "clearInterval", "require", "fetch", "describe", "it", "expect", "URL", "URLSearchParams", "Buffer",
    "len", "str", "int", "float", "bool", "dict", "list", "set", "tuple", "print", "isinstance",
    "issubclass", "getattr", "setattr", "hasattr", "super", "range", "open", "sorted", "min", "max",
    "sum", "any", "all", "map", "filter", "zip", "enumerate", "repr", "type", "iter", "next", "abs",
    "round", "format", "vars", "id", "hash", "callable", "Exception", "ValueError", "KeyError",
}


def feature_from_path(path: str) -> str:
    parts = re.sub(r"\.[^./]+$", "", path).split("/")
    for part in reversed(parts):
        t = _clean(part)
        if t and t not in GENERIC and not t.startswith(("test_", "test")) and not re.fullmatch(r"v\d+", t):
            return singular(t)
    return "core"


def feature_from_route(path: str) -> str | None:
    for seg in path.strip("/").split("/"):
        if not seg or seg.startswith((":", "{", "<")) or seg.lower() in GENERIC or seg.lower() in ACTIONS \
                or re.fullmatch(r"v\d+", seg):
            continue
        return singular(_clean(seg))
    return None


class Index:
    """Everything SpecGuard knows about one snapshot of the code."""

    def __init__(self, scan: ScanResult, config: dict):
        self.config = config
        self.symbols: dict[str, Symbol] = {s.key: s for s in scan.symbols}
        self.routes = scan.routes
        self.errors = scan.errors
        self.by_name: dict[str, list[str]] = defaultdict(list)
        for s in scan.symbols:
            if not s.is_test and s.kind != "class":
                self.by_name[s.name].append(s.key)
        # Django and DRF routes name their view by import path, so the file can be a guess
        # ('dcim/views.py' for 'netbox/dcim/views.py'): match it on the end of the path.
        by_suffix = defaultdict(list)
        for k in self.symbols:
            f, q = k.split("::", 1)
            by_suffix[q].append(k)
        for r in self.routes:
            if r.handler not in self.symbols and "::" in r.handler:
                f, q = r.handler.split("::", 1)
                hits = [k for k in by_suffix.get(q, []) if k.split("::", 1)[0].endswith("/" + f)
                        or k.split("::", 1)[0] == f or k.split("::", 1)[0].endswith(f.replace(".py", "/__init__.py"))]
                if len(hits) == 1:
                    r.handler = hits[0]
        self.route_feature = {}
        # a file's helpers and constants follow the majority of its route handlers. Unlabelled routes
        # ("/", "/create") vote for the file's own path feature, so one new route can't relabel a file.
        votes: dict[str, Counter] = defaultdict(Counter)
        voted = set()
        for r in self.routes:
            if r.handler in voted:
                continue
            voted.add(r.handler)
            fn = r.handler.split("::", 1)[0]
            f = feature_from_route(r.path)
            if f:
                self.route_feature.setdefault(r.handler, f)
            votes[fn][f or feature_from_path(fn)] += 1
        self.file_feature = {fn: sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] for fn, c in votes.items()}
        self.known_features = set(self.route_feature.values())
        self.callees: dict[str, set] = defaultdict(set)
        self.callers: dict[str, set] = defaultdict(set)
        kinds = {s.key: s.kind for s in scan.symbols}
        for s in scan.symbols:
            if s.is_test:
                continue
            for tgt in self._resolve_calls(s, kinds):
                if tgt != s.key:
                    self.callees[s.key].add(tgt)
                    self.callers[tgt].add(s.key)
        self.rules = []
        for r in scan.rules:
            r.feature = self.feature_of(r.file, r.symbol)
            self.rules.append(r)
        self.tests = self._link_tests()

    def _resolve_calls(self, s: Symbol, kinds: dict) -> set:
        """Call targets of ``s`` that the names alone can tell.

        Calls are matched by name, so a method called ``get`` would otherwise link every
        ``something.get(...)`` in the app (dict lookups, HTTP clients, ORM queries) to it. On real
        apps that sent hundreds of unrelated rules to "at risk" for a one-line change. So:
        ``foo()`` links to functions named foo (same file first), ``self.foo()`` to the method of
        the same class, and ``x.foo()`` only when one symbol in the app has that name and it is
        not a common library method name.
        """
        if not (s.plain_calls or s.self_calls or s.attr_calls):   # symbols from older scanners
            return {t for c in s.calls for t in self.by_name.get(c, [])}
        out = set()
        for c in s.plain_calls:
            cands = [k for k in self.by_name.get(c, []) if kinds.get(k) != "method"]
            same = [k for k in cands if k.startswith(s.file + "::")]
            if c in BUILTIN_CALLS:     # `new Error(...)`, `len(x)`: the app's own Error only if defined here
                out.update(same)
            else:
                out.update(same or (cands if len(cands) <= AMBIGUOUS else []))
        cls = s.qualname.rsplit(".", 1)[0] + "." if "." in s.qualname else None
        for c in s.self_calls:
            cands = self.by_name.get(c, [])
            own = [k for k in cands if cls and k.startswith(f"{s.file}::{cls}")]
            out.update(own or (cands if len(cands) == 1 else []))
        for c in s.attr_calls:
            cands = self.by_name.get(c, [])
            if len(cands) == 1 and c not in COMMON_METHODS:
                out.update(cands)
        return out

    # ---- features ---------------------------------------------------------------------------
    def feature_of(self, file: str, qualname: str) -> str:
        for name, globs in (self.config.get("features") or {}).items():
            if any(fnmatch.fnmatch(file, g) for g in globs):
                return name
        key = f"{file}::{qualname}"
        if key in self.route_feature:
            return self.route_feature[key]
        # a method of a class handling one route-feature inherits it
        top = f"{file}::{qualname.split('.')[0]}"
        if top in self.route_feature:
            return self.route_feature[top]
        if file in self.file_feature:
            return self.file_feature[file]
        cls = singular(_clean(re.sub(r"(?<!^)(?=[A-Z])", "_", qualname.split(".")[0])))
        if cls in self.known_features:
            return cls
        return feature_from_path(file)

    def features(self) -> dict[str, dict]:
        out: dict[str, dict] = defaultdict(lambda: {"files": set(), "symbols": set(), "routes": [], "tests": set()})
        for s in self.symbols.values():
            if not s.is_test:
                f = self.feature_of(s.file, s.qualname)
                out[f]["files"].add(s.file)
                out[f]["symbols"].add(s.key)
        for r in self.routes:
            out[self.feature_of(r.file, self.symbols[r.handler].qualname if r.handler in self.symbols else "")
                ]["routes"].append(f"{r.method} {r.path}")
        for tid, t in self.tests.items():
            for k in t["covers"]:
                s = self.symbols.get(k)
                if s:
                    out[self.feature_of(s.file, s.qualname)]["tests"].add(tid)
        return out

    # ---- graph walks ------------------------------------------------------------------------
    def expand(self, keys, edges: dict, depth: int) -> dict[str, int]:
        """BFS from keys along edges; returns {key: distance}."""
        dist = {k: 0 for k in keys}
        frontier = list(keys)
        for d in range(1, depth + 1):
            nxt = []
            for k in frontier:
                for n in edges.get(k, ()):
                    if n not in dist:
                        dist[n] = d
                        nxt.append(n)
            frontier = nxt
        return dist

    def _link_tests(self) -> dict:
        tests = {}
        reach = {}   # symbol -> what it reaches in 4 calls; many tests share the same helpers
        route_res = [(r, r.regex()) for r in self.routes]
        for s in self.symbols.values():
            if not s.is_test:
                continue
            if s.lang == "python":
                if s.kind not in ("function", "method") or not s.name.startswith("test"):
                    continue
                tid = f"{s.file}::{s.qualname.replace('.', '::')}"
            elif s.kind == "test":
                tid = f"{s.file}::{s.qualname}"
            else:
                continue
            direct = set()
            for name in set(s.refs) | set(s.calls):
                direct.update(self.by_name.get(name, []))
            for lit in s.strings:
                if lit.startswith("/"):
                    path = lit.split("?")[0]
                    for r, rx in route_res:
                        if rx.match(path) or path.rstrip("/") == r.path.rstrip("/"):
                            direct.add(r.handler)
            covers = set()
            for k in direct:
                if k not in reach:
                    reach[k] = frozenset(self.expand([k], self.callees, 4))
                covers |= reach[k]
            tests[tid] = {"file": s.file, "name": s.qualname, "lang": s.lang, "direct": direct, "covers": covers}
        return tests

    def tests_covering(self, keys) -> set[str]:
        keys = set(keys)
        return {tid for tid, t in self.tests.items() if t["covers"] & keys}


def _excluded(path: str, cfg: dict) -> bool:
    if path.startswith(SPEC_DIR + "/"):
        return True
    return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch("/" + path, g) for g in cfg.get("exclude", []))


def scan_texts(files: dict[str, str]) -> ScanResult:
    total = ScanResult()
    for path, text in sorted(files.items()):
        r = scan_file(path, text)
        total.symbols += r.symbols
        total.rules += r.rules
        total.routes += r.routes
        total.errors += r.errors
    return total


def read_worktree(repo: str, cfg: dict, only: set | None = None) -> dict[str, str]:
    files = {}
    limit = int(cfg.get("max_file_kb", 512)) * 1024
    for rel in (sorted(only) if only is not None else gitutil.list_files(repo)):
        if not language_of(rel) or _excluded(rel, cfg):
            continue
        full = os.path.join(repo, rel)
        if not os.path.isfile(full) or os.path.islink(full):
            continue
        if os.path.getsize(full) > limit:
            continue
        with open(full, "rb") as f:
            raw = f.read()
        if b"\x00" in raw[:8000]:
            continue
        files[rel] = raw.decode("utf-8", "replace")
    return files


def build_index(repo: str, cfg: dict) -> Index:
    return Index(scan_texts(read_worktree(repo, cfg)), cfg)


__all__ = ["Index", "build_index", "scan_texts", "read_worktree", "feature_from_path",
           "feature_from_route", "is_test_file"]
