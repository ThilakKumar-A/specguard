"""Core data types shared by scanners, the graph, the spec store and the guard."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from typing import Optional


def sha(text: str, n: int = 12) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:n]


@dataclass
class Symbol:
    """A unit of code we can anchor behaviour to (function, method, class, route handler, constant)."""
    file: str
    qualname: str
    kind: str                      # function | method | class | constant | route
    start: int
    end: int
    norm_hash: str                 # hash that ignores whitespace, comments and docstrings
    lang: str
    calls: list = field(default_factory=list)       # bare names called from this symbol
    # how each call was written, so the call graph links only calls it can resolve:
    # plain `foo()`, on the own object `self.foo()` / `this.foo()`, or on another object `x.foo()`
    plain_calls: list = field(default_factory=list)
    self_calls: list = field(default_factory=list)
    attr_calls: list = field(default_factory=list)
    refs: list = field(default_factory=list)        # other names referenced (tests use this)
    strings: list = field(default_factory=list)     # string literals (tests: route paths)
    is_test: bool = False
    source: str = ""

    @property
    def key(self) -> str:
        return f"{self.file}::{self.qualname}"

    @property
    def name(self) -> str:
        return self.qualname.split(".")[-1]


@dataclass
class ExtractedRule:
    """A behaviour observed directly in code, with the evidence that produced it."""
    kind: str               # guard | branch | constant | route | permission | field | llm
    statement: str          # human-readable, generated
    fingerprint: str        # normalized form used for drift detection
    subject: str            # stable sub-key (e.g. variables in a condition) for the id
    symbol: str             # qualname of anchor symbol
    file: str
    line: int
    code: str
    feature: str = ""
    ordinal: int = 0

    @property
    def rule_id(self) -> str:
        return "R-" + sha(f"{self.feature}|{self.symbol}|{self.kind}|{self.subject}|{self.ordinal}", 10)


@dataclass
class Route:
    method: str
    path: str
    handler: str            # symbol key
    file: str
    line: int

    def regex(self) -> re.Pattern:
        # /invoices/{id} or /invoices/:id  ->  /invoices/[^/]+
        # literal text is escaped, so paths with regex characters ('/api/*', '/user/:id?', '/a+b') never crash
        out, pos, path = [], 0, self.path.rstrip("/")
        for m in re.finditer(r"\{[^}]+\}|:[A-Za-z_]\w*(\?)?|<[^>]+>|\*", path):
            lit, tok = path[pos:m.start()], m.group(0)
            if m.group(1) and lit.endswith("/"):        # '/:op?' -> the whole segment is optional
                out.append(re.escape(lit[:-1]) + "(?:/[^/]+)?")
            else:
                out.append(re.escape(lit) + (".*" if tok == "*" else "(?:[^/]+)?" if m.group(1) else "[^/]+"))
            pos = m.end()
        out.append(re.escape(path[pos:]))
        return re.compile("^" + "".join(out) + "/?$")


@dataclass
class ScanResult:
    symbols: list = field(default_factory=list)
    rules: list = field(default_factory=list)
    routes: list = field(default_factory=list)
    errors: list = field(default_factory=list)      # (file, message) - never fatal


def to_dict(obj) -> dict:
    return asdict(obj)


Optional  # re-export for type hints elsewhere
