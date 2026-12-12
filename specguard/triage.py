"""Issue triage: map a Jira issue to features, pick only the relevant approved spec + code,
and build a compact, redacted context pack for root-cause analysis and planning."""
from __future__ import annotations

import json
import math
import os
import re
from collections import Counter

from .graph import Index, singular

STOP = set("""a an the and or but if then else when while of to in on at by for with from into is are was were be been
being it its this that these those as not no do does did done have has had can could should would will shall may
might must i we you they he she them us our your their my me after before again when where why how what which who
there here please issue bug error errors problem fails failed failing fail works working work get got gets user users
expected actual result results steps reproduce see seen also just still any some all one two new now""".split())

SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[REDACTED PRIVATE KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED AWS KEY]"),
    (re.compile(r"\b(ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b"), "[REDACTED GITHUB TOKEN]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"), "[REDACTED API KEY]"),
    (re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"), "[REDACTED SLACK TOKEN]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED JWT]"),
    (re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|token|auth)\b(\s*[:=]\s*)(['\"])[^'\"\n]{4,}\3"),
     r"\1\2\3[REDACTED]\3"),
    (re.compile(r"(?i)(postgres|mysql|mongodb(\+srv)?|redis|amqp)://[^:\s/]+:[^@\s]+@"), r"\1://[REDACTED]@"),
]


def redact(text: str) -> tuple[str, int]:
    n = 0
    for pat, repl in SECRET_PATTERNS:
        text, k = pat.subn(repl, text)
        n += k
    return text, n


def tokens(text: str) -> list[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    out = []
    for t in re.split(r"[^A-Za-z0-9]+", text.lower()):
        if len(t) < 3 or t in STOP or t.isdigit():
            continue
        out.append(singular(t))
    return out


def _adf_text(node) -> str:
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        parts = [node.get("text", "")] if node.get("type") == "text" else []
        for c in node.get("content", []) or []:
            parts.append(_adf_text(c))
        sep = "\n" if node.get("type") in ("paragraph", "codeBlock", "listItem", "heading") else " "
        return sep.join(p for p in parts if p)
    if isinstance(node, list):
        return "\n".join(_adf_text(x) for x in node)
    return ""


def issue_from_json(data: dict) -> dict:
    """Accepts Jira REST v2/v3 payloads (incl. webhook `{"issue": {...}}`) or a simple {title, body}."""
    if "issue" in data and isinstance(data["issue"], dict):
        data = data["issue"]
    f = data.get("fields") or {}
    comments = []
    for c in ((f.get("comment") or {}).get("comments") or []):
        comments.append(_adf_text(c.get("body")))
    return {
        "key": data.get("key") or data.get("id") or "ISSUE",
        "summary": f.get("summary") or data.get("title") or data.get("summary") or "",
        "description": _adf_text(f.get("description")) or data.get("body") or data.get("description") or "",
        "comments": comments,
        "labels": list(f.get("labels") or data.get("labels") or []),
        "components": [c.get("name", c) if isinstance(c, dict) else c for c in (f.get("components") or [])],
        "type": ((f.get("issuetype") or {}).get("name") if isinstance(f.get("issuetype"), dict) else None) or "",
    }


PY_FRAME = re.compile(r'File "([^"]+)", line (\d+), in ([\w<>]+)')
JS_FRAME = re.compile(r"at (?:(?:async )?([\w$.<>]+) )?\(?((?:[A-Za-z]:)?[^\s():]+\.[cm]?[jt]sx?):(\d+):\d+\)?")
ROUTE_MENTION = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[\w\-./{}:]*)|(?<![\w.])(/[a-z][\w\-./{}:]*)")


def triage(index: Index, spec: dict, issue: dict, top_k: int = 3) -> dict:
    text = "\n".join([issue["summary"], issue["summary"], issue["description"], *issue["comments"]])
    q = Counter(tokens(text))
    feats = index.features()
    rules_by_feature: dict = {}
    for rid, e in spec["rules"].items():
        rules_by_feature.setdefault(e["feature"], []).append((rid, e))

    # --- hard signals -----------------------------------------------------------------------
    frames = []
    for m in PY_FRAME.finditer(text):
        frames.append((m.group(1), int(m.group(2)), m.group(3)))
    for m in JS_FRAME.finditer(text):
        frames.append((m.group(2), int(m.group(3)), (m.group(1) or "").split(".")[-1]))
    stack_syms = []
    for path, line, fn in frames:
        path = path.replace("\\", "/")
        for s in index.symbols.values():
            if s.is_test:
                continue
            if (path.endswith("/" + s.file) or path == s.file or s.file.endswith(path.lstrip("./"))) and (
                    s.start <= line <= s.end or s.name == fn) and s.kind != "class":
                stack_syms.append(s.key)
    stack_syms = list(dict.fromkeys(stack_syms))
    route_hits = []
    for m in ROUTE_MENTION.finditer(text):
        method, path = (m.group(1), m.group(2)) if m.group(2) else (None, m.group(3))
        path = path.rstrip(".,;:)")
        for r in index.routes:
            if (method is None or method == r.method) and (r.regex().match(path) or path == r.path):
                route_hits.append(r)

    # --- lexical scoring (BM25-lite over feature documents) ---------------------------------
    docs = {}
    for fname, f in feats.items():
        toks = tokens(fname) * 4
        for k in f["symbols"]:
            toks += tokens(index.symbols[k].qualname)
        toks += tokens(" ".join(f["routes"])) * 2
        toks += tokens(" ".join(f["files"]))
        for rid, e in rules_by_feature.get(fname, []):
            toks += tokens(e.get("expected") or e["observed"])
        docs[fname] = Counter(toks)
    n = max(len(docs), 1)
    df = Counter(t for d in docs.values() for t in d)
    scores, reasons = {}, {}
    for fname, d in docs.items():
        sc, why = 0.0, []
        hits = []
        for t, qn in q.items():
            if t in d:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                sc += idf * (d[t] / (d[t] + 1.5)) * min(qn, 3)
                hits.append(t)
        if hits:
            why.append("terms: " + ", ".join(sorted(hits)[:8]))
        st = [k for k in stack_syms if index.feature_of(*k.split("::", 1)) == fname]
        if st:
            sc += 8 * len(st)
            why.append("stack trace: " + ", ".join(k.split("::")[1] for k in st[:4]))
        rh = [r for r in route_hits if index.feature_of(r.file, r.handler.split("::", 1)[1]) == fname]
        if rh:
            sc += 6
            why.append("endpoint: " + ", ".join(sorted({f"{r.method} {r.path}" for r in rh})))
        labels = {singular(x.lower()) for x in issue["labels"] + issue["components"]}
        if fname in labels:
            sc += 5
            why.append("label/component")
        if sc > 0:
            scores[fname], reasons[fname] = round(sc, 2), why
    ranked = sorted(scores.items(), key=lambda x: -x[1])[:top_k]
    top = ranked[0][1] if ranked else 0
    status = "matched"
    questions = []
    if not ranked or top < 1.5:
        status = "no_match"
        questions.append("Which screen, endpoint or workflow is affected? A request URL or stack trace helps most.")
    elif len(ranked) > 1 and ranked[1][1] >= 0.8 * top and not stack_syms:
        status = "ambiguous"
        questions.append(f"Is this about '{ranked[0][0]}' or '{ranked[1][0]}'? Please add the endpoint or steps.")
    if not issue["description"].strip():
        questions.append("The issue has no description: add expected vs actual behaviour.")

    chosen = [f for f, _ in ranked[: (2 if status == "ambiguous" else 1)]] if status != "no_match" else []
    # symbols relevant within the chosen features
    qset = set(q)
    sym_scores = Counter()
    for k in stack_syms:
        sym_scores[k] += 10
    for r in route_hits:
        sym_scores[r.handler] += 6
    for fname in chosen:
        for k in feats[fname]["symbols"]:
            overlap = qset & set(tokens(index.symbols[k].qualname))
            if overlap:
                sym_scores[k] += len(overlap)
        for rid, e in rules_by_feature.get(fname, []):
            if qset & set(tokens(e.get("expected") or e["observed"])):
                key = f"{e['file']}::{e['symbol']}"
                if key in index.symbols:
                    sym_scores[key] += 2
    return {"issue": issue, "status": status, "candidates": [
                {"feature": f, "score": s, "reasons": reasons[f]} for f, s in ranked],
            "features": chosen, "stack_symbols": stack_syms,
            "symbols": [k for k, _ in sym_scores.most_common(12)], "questions": questions}


def context_pack(index: Index, spec: dict, tri: dict, budget_chars: int = 60000) -> dict:
    """Only approved spec for the chosen features + the most relevant code, within a budget."""
    approved, unreviewed = [], 0
    for rid, e in sorted(spec["rules"].items()):
        if e["feature"] not in tri["features"]:
            continue
        if e["status"] in ("approved", "needs_review"):
            approved.append({"id": rid, "expected": e.get("expected"), "kind": e["kind"],
                             "where": f"{e['file']}:{e['line']} {e['symbol']}",
                             "known_bug": e.get("known_bug", False),
                             "drifted": e["status"] == "needs_review"})
        elif e["status"] == "proposed":
            unreviewed += 1
    keys = list(tri["symbols"])
    for k in list(keys):
        keys += sorted(index.callees.get(k, ()))
    keys = list(dict.fromkeys(k for k in keys if k in index.symbols))
    code, used, redactions, skipped = [], 0, 0, []
    for k in keys:
        s = index.symbols[k]
        src, n = redact(s.source)
        redactions += n
        if used + len(src) > budget_chars:
            skipped.append(k)
            continue
        used += len(src)
        code.append({"symbol": s.qualname, "file": s.file, "lines": f"{s.start}-{s.end}", "source": src})
    tests = sorted(index.tests_covering(keys))[:30]
    issue = dict(tri["issue"])
    issue["description"], n = redact(issue["description"])
    redactions += n
    return {"issue": issue, "features": tri["features"], "approved_rules": approved,
            "unreviewed_rules_excluded": unreviewed, "code": code, "skipped_for_budget": skipped,
            "related_tests": tests, "redactions": redactions, "chars": used}


SYSTEM_PROMPT = """You are a senior engineer investigating a reported issue in a production application.
You are given (1) the issue, (2) the APPROVED expected-behaviour rules for the affected features, which are the
source of truth, and (3) the relevant code. Find the root cause and propose a minimal fix plan.
Rules:
- Treat approved rules as the definition of correct behaviour. If the code disagrees with an approved rule,
  that is likely the bug. If the issue asks for behaviour that contradicts an approved rule, say so: it is a
  spec change request, not a bug.
- Only reference files and symbols that appear in the provided code. Do not invent paths.
- Keep the change set as small as possible and list every file you would touch.
Respond with JSON only, matching this shape:
{"classification": "bug" | "spec_change_request" | "needs_info",
 "root_cause": str, "confidence": "high" | "medium" | "low",
 "violated_rules": [rule ids], "rules_to_change": [rule ids that the fix intentionally changes],
 "files": [paths], "symbols": [qualnames], "steps": [str], "tests_to_add": [str], "risks": [str],
 "questions": [str]}"""


def build_prompt(pack: dict) -> str:
    return "Context pack (JSON):\n" + json.dumps(pack, indent=1)


def validate_plan(plan: dict, index: Index, spec: dict) -> tuple[dict, list[str]]:
    """Drop anything the model referenced that does not exist (hallucination guard)."""
    warnings = []
    if not isinstance(plan, dict):
        raise ValueError("plan is not a JSON object")
    files = {s.file for s in index.symbols.values()}
    quals = {s.qualname for s in index.symbols.values()}
    clean = dict(plan)
    for field, valid, label in (("files", files, "file"), ("symbols", quals, "symbol")):
        vals = plan.get(field) or []
        if not isinstance(vals, list):
            vals = [vals]
        ok = [v for v in vals if isinstance(v, str) and v in valid]
        for v in vals:
            if v not in ok:
                warnings.append(f"dropped unknown {label} '{v}'")
        clean[field] = ok
    for field in ("violated_rules", "rules_to_change"):
        vals = plan.get(field) or []
        ok = [v for v in vals if isinstance(v, str) and v in spec["rules"]]
        for v in vals:
            if v not in ok:
                warnings.append(f"dropped unknown rule '{v}'")
        clean[field] = ok
    for field in ("steps", "tests_to_add", "risks", "questions"):
        v = plan.get(field) or []
        clean[field] = [str(x) for x in v] if isinstance(v, list) else [str(v)]
    if clean.get("classification") not in ("bug", "spec_change_request", "needs_info"):
        warnings.append(f"unknown classification {clean.get('classification')!r}; set to needs_info")
        clean["classification"] = "needs_info"
    if not clean["files"] and clean["classification"] == "bug":
        warnings.append("plan names no valid files; human review required")
    return clean, warnings


def heuristic_plan(index: Index, tri: dict) -> dict:
    """Offline fallback: a scoped plan skeleton from the triage result (no LLM)."""
    syms = [index.symbols[k] for k in tri["symbols"][:5] if k in index.symbols]
    return {"classification": "needs_info" if tri["status"] != "matched" else "bug",
            "root_cause": "Not analysed (offline mode). Start with the listed symbols.",
            "confidence": "low", "violated_rules": [], "rules_to_change": [],
            "files": sorted({s.file for s in syms}), "symbols": [s.qualname for s in syms],
            "steps": ["Reproduce with a failing test", "Fix within the listed symbols", "Run specguard check"],
            "tests_to_add": [], "risks": [], "questions": tri["questions"]}


def save_plan(repo: str, key: str, plan: dict) -> str:
    d = os.path.join(repo, ".specguard", "plans")
    os.makedirs(d, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", key) or "plan"
    path = os.path.join(d, f"{safe}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=2, sort_keys=True)
    return path
