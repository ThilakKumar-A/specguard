"""JavaScript / TypeScript scanner.

No parser dependency: a small lexer blanks comments and string contents (keeping
offsets and line numbers), then brace matching finds function and route bodies.
This keeps the MVP installable anywhere while still giving semantic hashes that
ignore formatting and comments.
"""
from __future__ import annotations

import re
from collections import defaultdict

from ..model import ExtractedRule, Route, ScanResult, Symbol, sha

KEYWORDS = {"if", "for", "while", "switch", "catch", "function", "return", "typeof", "new",
            "await", "async", "else", "do", "try", "constructor", "super", "import", "require"}
TEST_RE = re.compile(r"(\.(test|spec)\.[cm]?[jt]sx?$)|(^|/)(__tests__|tests?|spec|e2e|cypress)/")
STR_RE = re.compile(r"""(['"`])((?:\\.|(?!\1)[^\\])*)\1""", re.S)
# group 1: this./super. call, group 2: other object's method, group 3: name
CALL_RE = re.compile(r"(?:(\bthis|\bsuper)\s*(?:\?\.|\.)\s*|(\?\.|\.)\s*)?(?<![\w$])([A-Za-z_$][\w$]*)\s*\(")
IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")


def is_test_path(path: str) -> bool:
    return bool(TEST_RE.search(path))


def lex(text: str) -> tuple[str, str]:
    """Return (code_only, no_comments): same length as text, newlines preserved."""
    code, nocom = list(text), list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                code[k] = nocom[k] = " "
            i = j
        elif c == "/" and nxt == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if text[k] != "\n":
                    code[k] = nocom[k] = " "
            i = j
        elif c in "'\"`":
            j = i + 1
            while j < n and text[j] != c:
                if text[j] == "\\":
                    j += 1
                elif text[j] == "\n" and c != "`":
                    break
                j += 1
            for k in range(i + 1, min(j, n)):
                if text[k] != "\n":
                    code[k] = "_"
            i = j + 1
        else:
            i += 1
    return "".join(code), "".join(nocom)


def match_close(code: str, start: int, open_ch: str = "{", close_ch: str = "}") -> int:
    depth = 0
    for i in range(start, len(code)):
        if code[i] == open_ch:
            depth += 1
        elif code[i] == close_ch:
            depth -= 1
            if depth == 0:
                return i
    return len(code) - 1


def normalize(src: str) -> str:
    src = re.sub(r"\s+", " ", src)
    return re.sub(r"\s*([{}()\[\];,:=<>!+\-*/&|?.])\s*", r"\1", src).strip()


FUNC_PATTERNS = [
    re.compile(r"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\("),
    re.compile(r"(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=\n]+)?=\s*(?:async\s+)?"
               r"(?:function\b[^(]*\(|\((?:[^()]|\([^()]*\))*\)\s*(?::[^=\n]+)?=>|[A-Za-z_$][\w$]*\s*=>)"),
]
CLASS_RE = re.compile(r"(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)[^{]*\{")
METHOD_RE = re.compile(r"(?m)^[ \t]*(?:(?:public|private|protected|static|async|readonly|override)\s+)*"
                       r"([A-Za-z_$][\w$]*)\s*\((?:[^()]|\([^()]*\))*\)\s*(?::[^{;]+)?\{")
ROUTE_RE = re.compile(r"\b([A-Za-z_$][\w$]*)\.(get|post|put|patch|delete|all)\s*\(\s*(['\"`])(/[^'\"`]*)\3")
CONST_RE = re.compile(r"(?m)^[ \t]*(?:export\s+)?const\s+([A-Z][A-Z0-9_]+)\s*(?::[^=\n]+)?=\s*([^;\n]+)")
TEST_CASE_RE = re.compile(r"\b(?:it|test)(?:\.only|\.skip)?\s*\(\s*(['\"`])((?:\\.|(?!\1).)*)\1")
PERM_RE = re.compile(r"\b(\w*(?:[Rr]ole|[Pp]ermission|[Aa]uthori[sz]e|[Ss]cope)\w*)\s*\(([^)]*)\)")
REJECT_RE = re.compile(r"\bthrow\b|\.status\s*\(\s*4\d\d|sendStatus\s*\(\s*4\d\d|\bstatus\s*:\s*4\d\d")
CONST_CMP_RE = re.compile(r"(===?|!==?|<=?|>=?)\s*(-?\d|['\"`]|[A-Z][A-Z0-9_]{2,})|(-?\d+(\.\d+)?|['\"`][^'\"`]*['\"`])\s*(===?|!==?|<=?|>=?)")


def _top_level(code: str, nocom: str, start: int, end: int) -> tuple[str, str]:
    """The statements directly inside a block, with nested blocks shown as `{…}`.

    Like the Python scanner, a rule is the condition and what the branch itself does: a `throw`
    or assignment deep inside a loop or an inner `if` belongs to that inner rule, so editing it
    does not also change every enclosing rule.
    """
    if start >= len(code) or end < start:         # `if (x)` at the very end of a file
        return "", ""
    c_out, n_out, depth = [], [], 0
    outer = code[start] == "{"
    for i in range(start, end + 1):
        ch = code[i]
        if ch == "{":
            depth += 1
            if depth == (2 if outer else 1):
                c_out.append("{…}")
                n_out.append("{…}")
            if depth > (1 if outer else 0):
                continue
        elif ch == "}":
            depth -= 1
            if depth >= (1 if outer else 0):
                continue
        elif depth > (1 if outer else 0):
            continue
        c_out.append(ch)
        n_out.append(nocom[i])
    return "".join(c_out), "".join(n_out)


def _line(text: str, off: int) -> int:
    return text.count("\n", 0, off) + 1


def _subject(cond: str) -> str:
    cond = STR_RE.sub("", cond)
    ids = {m.group(0) for m in IDENT_RE.finditer(cond)
           if m.group(0) not in KEYWORDS and m.group(0) not in {"true", "false", "null", "undefined"}}
    keep = {x for x in ids if not any(o != x and o.startswith(x + ".") for o in ids)}
    return ",".join(sorted(keep)) or "_"


def scan_js(path: str, text: str) -> ScanResult:
    res = ScanResult()
    if "\x00" in text:
        res.errors.append((path, "binary content"))
        return res
    code, nocom = lex(text)
    is_test = is_test_path(path)
    spans = []   # (start, end, qualname, kind)

    def body_end(after: int) -> int:
        # arrow fn with expression body has no brace before the next ; or newline
        m = re.compile(r"\{|;|\n").search(code, after)
        if m and m.group(0) == "{":
            return match_close(code, m.start())
        return m.start() if m else len(code) - 1

    if is_test:
        for m in TEST_CASE_RE.finditer(nocom):
            paren = nocom.find("(", m.start())
            end = match_close(code, paren, "(", ")")
            spans.append((m.start(), end, m.group(2), "test"))
    def decl_end(paren: int) -> int:
        # `function f(\n  a: string,\n): Promise<{ ok: boolean }> {`: the body is the first block after
        # the parameter list that is not part of the return type (inside <...>, or followed by
        # another block, `|`, `&`, `[` or `>`). Prettier splits long signatures in most TS code.
        pclose = match_close(code, paren, "(", ")")
        i, angle, n = pclose + 1, 0, len(code)
        while i < n:
            ch = code[i]
            if ch == "=" and code[i + 1:i + 2] == ">":
                i += 2
                continue
            if ch == "<":
                angle += 1
            elif ch == ">":
                angle = max(0, angle - 1)
            elif ch == ";" and angle == 0:                 # overload signature or declaration
                return i
            elif ch == "{":
                end = match_close(code, i)
                nxt = re.compile(r"\S").search(code, end + 1)
                if angle > 0 or (":" in code[pclose:i] and nxt and code[nxt.start()] in "{|&[>"):
                    i = end + 1
                    continue
                return end
            i += 1
        return n - 1

    for i, pat in enumerate(FUNC_PATTERNS):
        for m in pat.finditer(code):
            if i == 0 or code[m.end() - 1] == "(":       # `function f(` / `const f = function (`
                spans.append((m.start(), decl_end(m.end() - 1), m.group(1), "function"))
            else:
                spans.append((m.start(), body_end(m.end()), m.group(1), "function"))
    for m in CLASS_RE.finditer(code):
        cend = match_close(code, m.end() - 1)
        spans.append((m.start(), cend, m.group(1), "class"))
        inner = code[m.end():cend]
        for mm in METHOD_RE.finditer(inner):
            if mm.group(1) in KEYWORDS:
                continue
            s = m.end() + mm.start()
            spans.append((s, match_close(code, m.end() + mm.end() - 1), f"{m.group(1)}.{mm.group(1)}", "method"))
    routes = []
    for m in ROUTE_RE.finditer(nocom):
        if code[m.start()] == "_":          # inside a string
            continue
        paren = nocom.find("(", m.start() + len(m.group(1)))
        end = match_close(code, paren, "(", ")")
        method, rpath = m.group(2).upper(), m.group(4)
        qual = f"{method} {rpath}"
        spans.append((m.start(), end, qual, "route"))
        routes.append((m, end, method, rpath, qual))
    for m in CONST_RE.finditer(code):
        spans.append((m.start(), m.end(), m.group(1), "constant"))

    seen = set()
    for start, end, qual, kind in sorted(spans):
        if (qual, start) in seen:
            continue
        seen.add((qual, start))
        src = text[start:end + 1]
        body_code = code[start:end + 1]
        plain, own, other = set(), set(), set()
        for m in CALL_RE.finditer(body_code):
            c = m.group(3)
            if c in KEYWORDS:
                continue
            (own if m.group(1) else other if m.group(2) else plain).add(c)
        calls = sorted(plain | own | other)
        refs = sorted({c for c in re.findall(r"[A-Za-z_$][\w$]*", body_code)})
        strings = [s[1] for s in STR_RE.findall(nocom[start:end + 1])][:200]
        res.symbols.append(Symbol(file=path, qualname=qual, kind=kind, start=_line(text, start),
                                  end=_line(text, end), norm_hash=sha(normalize(nocom[start:end + 1]), 16),
                                  lang="js", calls=calls, refs=refs, strings=strings,
                                  plain_calls=sorted(plain), self_calls=sorted(own), attr_calls=sorted(other),
                                  is_test=is_test, source=src))
    if is_test:
        return res

    ordinals = defaultdict(int)

    def add(kind, stmt, fp, subject, symbol, off, snippet):
        k = (symbol, kind, subject)
        o = ordinals[k]
        ordinals[k] += 1
        res.rules.append(ExtractedRule(kind=kind, statement=" ".join(stmt.split())[:220],
                                       fingerprint=sha(fp, 16), subject=subject, symbol=symbol, file=path,
                                       line=_line(text, off), code=" ".join(snippet.split())[:400], ordinal=o))

    for m, end, method, rpath, qual in routes:
        add("route", f"Exposes {method} {rpath}", qual, qual, qual, m.start(), text[m.start():m.end()])
        for pm in PERM_RE.finditer(nocom[m.start():end]):
            args = ",".join(sorted(a.strip() for a in pm.group(2).split(",") if a.strip()))
            add("permission", f"Requires {pm.group(1)}({pm.group(2).strip()})", f"{pm.group(1)}({args})",
                "permission", qual, m.start() + pm.start(), pm.group(0))

    for m in CONST_RE.finditer(code):
        val = text[m.start(2):m.end(2)].strip()
        add("constant", f"{m.group(1)} = {val}", normalize(val), m.group(1), m.group(1), m.start(), text[m.start():m.end()])

    sym_spans = [(s, e, q) for s, e, q, k in sorted(spans) if k in ("function", "method", "route")]

    def owner(off):
        best = None
        for s, e, q in sym_spans:
            if s <= off <= e and (best is None or s >= best[0]):
                best = (s, e, q)
        return best[2] if best else None

    for m in re.finditer(r"\bif\s*\(", code):
        sym = owner(m.start())
        if not sym:
            continue
        p = m.end() - 1
        pend = match_close(code, p, "(", ")")
        cond = " ".join(nocom[p + 1:pend].split())
        rest = pend + 1
        while rest < len(code) and code[rest] in " \t\r\n":
            rest += 1
        if rest < len(code) and code[rest] == "{":
            cend = match_close(code, rest)
        else:
            nl = re.compile(r";|\n").search(code, rest)
            cend = nl.start() if nl else len(code) - 1
        conseq_code, conseq = _top_level(code, nocom, rest, cend)
        snippet = text[m.start():cend + 1]
        if REJECT_RE.search(conseq_code):
            outcome = " ".join(conseq.strip("{} \n").split())[:120]
            add("guard", f"Rejects when `{cond}`: {outcome}", normalize(cond) + "|" + normalize(conseq),
                _subject(cond), sym, m.start(), snippet)
        elif CONST_CMP_RE.search(cond) and re.search(r"[^=!<>]=[^=>]|\breturn\b", conseq_code):
            eff = " ".join(conseq.strip("{} \n").split())[:120]
            add("branch", f"When `{cond}`: {eff}", normalize(cond) + "|" + normalize(conseq),
                _subject(cond), sym, m.start(), snippet)

    for m, end, method, rpath, qual in routes:
        res.routes.append(Route(method=method, path=rpath, handler=f"{path}::{qual}", file=path,
                                line=_line(text, m.start())))
    return res
