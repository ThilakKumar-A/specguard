"""The Expected Outcome Specification: a versioned, human-approved rule store.

Lives in the repo at .specguard/spec.json, so every approval is a commit, every change
is reviewable in a PR diff and protected by CODEOWNERS like any other code.

Rule lifecycle::

    proposed --approve--> approved --code drifts--> needs_review --approve--> approved
        \\--reject--> rejected        \\--anchor gone--> missing

Only *approved* rules are treated as the source of truth.
"""
from __future__ import annotations

import datetime as _dt
import json
import os

from .config import SPEC_FILE
from .graph import Index

SCHEMA = 1
TRUTH = {"approved", "needs_review", "missing"}     # statuses that carry an approved expectation


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


# Bump when a scanner change alters rule ids or fingerprints. `check` then knows that approved
# rules which no longer match the base branch were changed by the upgrade, not by the PR.
SCANNER = 2


def empty() -> dict:
    return {"schema": SCHEMA, "rules": {}}


def load(repo: str) -> dict:
    path = os.path.join(repo, SPEC_FILE)
    if not os.path.exists(path):
        return empty()
    with open(path, encoding="utf-8") as f:
        return parse(f.read(), SPEC_FILE)


def parse(text: str | None, where: str = "spec") -> dict:
    if not text:
        return empty()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"{where} is not valid JSON (merge conflict?): {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("rules"), dict):
        raise ValueError(f"{where} has an unexpected structure")
    if data.get("schema", 1) > SCHEMA:
        raise ValueError(f"{where} was written by a newer SpecGuard (schema {data['schema']})")
    return data


def dumps(spec: dict) -> str:
    return json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def save(repo: str, spec: dict) -> None:
    path = os.path.join(repo, SPEC_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(dumps(spec))
    os.replace(tmp, path)          # atomic: a crash never leaves a half-written spec


def _hist(rule: dict, action: str, by: str = "specguard", **extra) -> None:
    h = rule.setdefault("history", [])
    h.append({"at": now(), "by": by, "action": action, **extra})
    del h[:-20]


def merge_scan(spec: dict, index: Index, commit: str = "") -> dict:
    """Fold a fresh scan into the spec without ever silently changing approved behaviour."""
    rules = spec["rules"]
    spec["scanner"] = SCANNER     # which rule extraction made these fingerprints (see guard.check)
    seen = set()
    changes = {"new": 0, "drifted": 0, "missing": 0, "restored": 0}
    for r in index.rules:
        rid = r.rule_id
        if rid in seen:          # identical duplicate extraction - keep first
            continue
        seen.add(rid)
        cur = {"feature": r.feature, "kind": r.kind, "symbol": r.symbol, "file": r.file, "line": r.line,
               "code": r.code, "observed": r.statement, "fingerprint": r.fingerprint}
        e = rules.get(rid)
        if e is None:
            rules[rid] = {**cur, "status": "proposed", "source": "extracted", "expected": None,
                          "approved_fingerprint": None, "approved_by": None, "approved_at": None,
                          "approved_commit": None, "known_bug": False, "note": "", "history": []}
            changes["new"] += 1
            continue
        e.update(cur)
        if e["status"] == "approved" and r.fingerprint != e["approved_fingerprint"]:
            e["status"] = "needs_review"
            _hist(e, "drift-detected", commit=commit, observed=r.statement)
            changes["drifted"] += 1
        elif e["status"] in ("needs_review", "missing") and e.get("approved_fingerprint"):
            if r.fingerprint == e["approved_fingerprint"]:
                e["status"] = "approved"
                _hist(e, "restored", commit=commit)
                changes["restored"] += 1
            elif e["status"] == "missing":
                e["status"] = "needs_review"
    # LLM-proposed rules are anchored to a symbol hash rather than an extracted statement
    for rid, e in list(rules.items()):
        if e.get("source") != "llm":
            continue
        seen.add(rid)
        sym = index.symbols.get(f"{e['file']}::{e['symbol']}") or next(
            (s for s in index.symbols.values() if s.qualname == e["symbol"]), None)
        if sym is None:
            if e["status"] in ("approved", "needs_review"):
                e["status"] = "missing"
                changes["missing"] += 1
            continue
        e["fingerprint"], e["file"], e["line"] = sym.norm_hash, sym.file, sym.start
        if e["status"] == "approved" and sym.norm_hash != e["approved_fingerprint"]:
            e["status"] = "needs_review"
            _hist(e, "drift-detected", commit=commit)
            changes["drifted"] += 1
    # re-key: an approved rule whose id vanished but whose exact code reappears under a new id (moved to
    # another file/symbol, or its feature label changed) keeps its approval. Same fingerprint = same behaviour.
    fresh = {}
    for rid, e in rules.items():
        if rid in seen and e["status"] == "proposed" and not e.get("approved_fingerprint"):
            fresh.setdefault((e["kind"], e["fingerprint"]), rid)
    changes["rekeyed"] = 0
    for rid, e in list(rules.items()):
        if rid in seen or e["status"] != "approved" or e.get("source") == "llm":
            continue
        new_id = fresh.pop((e["kind"], e.get("approved_fingerprint")), None)
        if new_id:
            n = rules[new_id]
            for k in ("status", "expected", "approved_fingerprint", "approved_by", "approved_at", "approved_commit",
                      "known_bug", "note", "description"):
                if k in e:
                    n[k] = e[k]
            n["history"] = (e.get("history") or [])[-19:]
            _hist(n, "rekeyed", commit=commit, previous_id=rid)
            del rules[rid]
            changes["rekeyed"] += 1
    for rid, e in list(rules.items()):
        if rid in seen:
            continue
        if e["status"] in ("approved", "needs_review"):
            e["status"] = "missing"
            _hist(e, "anchor-missing", commit=commit)
            changes["missing"] += 1
        elif e["status"] in ("proposed", "rejected"):
            del rules[rid]
    return changes


def approve(spec: dict, ids, reviewer: str, commit: str = "", expected: str | None = None) -> list[str]:
    done = []
    for rid in ids:
        e = spec["rules"].get(rid)
        if not e or e["status"] == "missing":
            continue
        prev = e.get("expected")
        e["status"] = "approved"
        e["expected"] = expected or (prev if prev and e["fingerprint"] == e.get("approved_fingerprint") else (e.get("description") or e["observed"]))
        e["approved_fingerprint"] = e["fingerprint"]
        e["approved_by"], e["approved_at"], e["approved_commit"] = reviewer, now(), commit or None
        _hist(e, "approved", by=reviewer, expected=e["expected"])
        done.append(rid)
    return done


def reject(spec: dict, ids, reviewer: str, note: str = "") -> list[str]:
    done = []
    for rid in ids:
        e = spec["rules"].get(rid)
        if not e:
            continue
        e["status"], e["note"] = "rejected", note or e.get("note", "")
        _hist(e, "rejected", by=reviewer, note=note)
        done.append(rid)
    return done


def edit(spec: dict, rid: str, reviewer: str, expected: str, known_bug: bool = False, commit: str = "") -> bool:
    """Correct the wording of what *should* happen. known_bug=True records that code disagrees."""
    if rid not in spec["rules"]:
        return False
    approve(spec, [rid], reviewer, commit, expected=expected)
    spec["rules"][rid]["known_bug"] = known_bug
    return True


def remove_missing(spec: dict, ids, reviewer: str) -> list[str]:
    """Acknowledge that an approved behaviour was intentionally removed."""
    done = []
    for rid in ids:
        if spec["rules"].get(rid, {}).get("status") == "missing":
            del spec["rules"][rid]
            done.append(rid)
    return done


def select(spec: dict, rule: str | None = None, feature: str | None = None, file: str | None = None,
           status: str | None = None) -> list[str]:
    out = []
    for rid, e in spec["rules"].items():
        if rule and rid != rule:
            continue
        if feature and e["feature"] != feature:
            continue
        if file and e["file"] != file:
            continue
        if status and e["status"] != status:
            continue
        out.append(rid)
    return sorted(out)


def stats(spec: dict) -> dict:
    by_status: dict[str, int] = {}
    by_feature: dict[str, dict] = {}
    for e in spec["rules"].values():
        by_status[e["status"]] = by_status.get(e["status"], 0) + 1
        f = by_feature.setdefault(e["feature"], {"total": 0, "approved": 0, "needs_review": 0})
        f["total"] += 1
        if e["status"] == "approved":
            f["approved"] += 1
        if e["status"] in ("needs_review", "missing"):
            f["needs_review"] += 1
    total = sum(by_status.values())
    decided = total - by_status.get("proposed", 0)
    return {"total": total, "by_status": by_status, "by_feature": by_feature,
            "review_progress": round(100 * decided / total, 1) if total else 0.0}


def to_markdown(spec: dict) -> str:
    lines = ["# Expected Outcome Specification", "",
             "Generated by SpecGuard. Only **approved** rules are the source of truth.", ""]
    st = stats(spec)
    lines.append(f"Rules: {st['total']} · " + " · ".join(f"{k}: {v}" for k, v in sorted(st["by_status"].items())))
    feats: dict[str, list] = {}
    for rid, e in spec["rules"].items():
        feats.setdefault(e["feature"], []).append((rid, e))
    icon = {"approved": "✅", "proposed": "📝", "needs_review": "⚠️", "missing": "❌", "rejected": "🚫"}
    for f in sorted(feats):
        lines += ["", f"## {f}", "", "| | Rule | Expected | Evidence | Approved by |", "|---|---|---|---|---|"]
        for rid, e in sorted(feats[f], key=lambda x: (x[1]["file"], x[1]["line"])):
            exp = e.get("expected") or e["observed"]
            if e.get("known_bug"):
                exp += " **(known bug: code disagrees)**"
            exp = exp.replace("|", "\\|")
            lines.append(f"| {icon.get(e['status'], '')} | `{rid}` {e['kind']} | {exp} | "
                         f"`{e['file']}:{e['line']}` {e['symbol']} | {e.get('approved_by') or ''} |")
    screens = [s for s in spec.get("screens") or [] if isinstance(s, dict)]
    if screens:
        lines += ["", "## Screens", "", "| Screen | Page | Must show | Must not show |", "|---|---|---|---|"]
        for s in screens:
            exp = s.get("expect", {})
            must = [f"title \"{exp['title']}\"" ] if exp.get("title") else []
            must += [f"\"{t}\"" for t in exp.get("text", [])]
            must += [f"button \"{t}\"" for t in exp.get("buttons", [])]
            must += [f"link \"{t}\"" for t in exp.get("links", [])]
            must += [f"`{t}`" for t in exp.get("elements", [])]
            absent = [f"\"{t}\"" for t in exp.get("absent_text", [])]
            cell = lambda xs: ", ".join(xs).replace("|", "\\|")
            lines.append(f"| {s.get('name')} | `{s.get('path')}` | {cell(must)} | {cell(absent)} |")
    return "\n".join(lines) + "\n"
