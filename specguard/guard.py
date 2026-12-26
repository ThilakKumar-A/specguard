"""PR regression guard.

Compares the working tree (the PR head) against the merge-base with the base branch and
answers: *which approved behaviours does this change break, put at risk, or add?*

Source of truth is the spec **as it exists on the base branch**. A PR may update the spec
to approve an intentional behaviour change; that shows up as an explicit, attributable
spec change, never as a silent update.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict

from . import gitutil, screens as screenmod, spec as specmod
from .config import SPEC_FILE
from .graph import Index, build_index, scan_texts
from .model import sha
from .scanners import is_test_file, language_of

BLOCKING_DEFAULT = ("violation", "removed", "test_failure", "self_approval")


def _finding(category, severity, rule_id=None, e=None, **kw):
    f = {"category": category, "severity": severity, "rule_id": rule_id}
    if e:
        f.update({"feature": e.get("feature"), "kind": e.get("kind"), "symbol": e.get("symbol"),
                  "file": e.get("file"), "line": e.get("line"),
                  "expected": e.get("expected") or e.get("observed"),
                  "approved_by": e.get("approved_by")})
    f.update(kw)
    return f


_FIELD_RE = re.compile(r"^(?:\w+\.)?(\w+)(?::\s*(.*?))?(?:\s*=\s*(.*))?$", re.S)


def _field_contract(stmt: str):
    """'Cls.tag_list: List[str] = Schema([], alias="tagList")' -> ('tagList', 'List[str]', '[]')"""
    m = _FIELD_RE.match((stmt or "").strip())
    if not m:
        return None
    name, ann, val = m.group(1), (m.group(2) or "").replace(" ", ""), (m.group(3) or "").strip()
    call = re.fullmatch(r"(?:\w+\.)?(Schema|Field)\((.*)\)", val, re.S)
    if call:                                   # pydantic renamed Schema -> Field; same meaning
        args = [a.strip() for a in re.split(r",(?![^()\[\]{}]*[)\]}])", call.group(2)) if a.strip()]
        alias = next((re.sub(r"^alias\s*=\s*", "", a).strip("'\"") for a in args if re.match(r"alias\s*=", a)), None)
        name = alias or name
        rest = [a for a in args if not re.match(r"alias\s*=", a)]
        val = rest[0] if rest and "=" not in rest[0] else ("..." if not rest else ",".join(rest))
        extra = ",".join(sorted(a.replace(" ", "") for a in rest[1:]))
        val = val + ("|" + extra if extra else "")
    if val in ("", "..."):
        val = "<required>"
    return name, ann, val.replace(" ", "")


def same_field_contract(old: str, new: str) -> bool:
    a, b = _field_contract(old), _field_contract(new)
    return bool(a and b and a == b)


def _symbol_diff(base_idx: Index, head_idx: Index, changes) -> dict:
    """Classify symbol-level changes. Formatting/comment/docstring-only edits are 'cosmetic'."""
    out = {"modified": set(), "added": set(), "removed": set(), "moved": {}, "cosmetic_files": [],
           "changed_files": []}
    renamed = {old: new for st, old, new in changes}
    base_by_file: dict = {}
    for s in base_idx.symbols.values():
        base_by_file.setdefault(renamed.get(s.file, s.file), {})[s.qualname] = s
    head_by_file: dict = {}
    for s in head_idx.symbols.values():
        head_by_file.setdefault(s.file, {})[s.qualname] = s
    for st, old, new in changes:
        if not language_of(new if st != "D" else old):
            continue
        path = new if st != "D" else old
        b = base_by_file.get(path, {}) if st != "A" else {}
        h = head_by_file.get(path, {}) if st != "D" else {}
        semantic = False
        for q in set(b) | set(h):
            bs, hs = b.get(q), h.get(q)
            if bs and hs:
                if bs.norm_hash != hs.norm_hash:
                    out["modified"].add(hs.key)
                    semantic = True
            elif hs:
                out["added"].add(hs.key)
                semantic = True
            else:
                out["removed"].add(f"{path}::{q}")
                semantic = True
        out["changed_files"].append(path)
        if not semantic and st in ("M", "R"):
            out["cosmetic_files"].append(path)
    # a symbol removed in one file and added with the same name + hash elsewhere was moved
    base_hash = {}
    for s in base_idx.symbols.values():
        base_hash[(s.qualname, s.norm_hash)] = s
    for key in list(out["removed"]):
        q = key.split("::", 1)[1]
        for a in list(out["added"]):
            hs = head_idx.symbols[a]
            bs = base_hash.get((q, hs.norm_hash))
            if hs.qualname == q and bs is not None:
                out["moved"][key] = a
                out["removed"].discard(key)
                out["added"].discard(a)
                break
    # modified *tests* are not behaviour changes of the product
    for k in ("modified", "added"):
        out[k] = {x for x in out[k] if not head_idx.symbols[x].is_test}
    out["removed"] = {x for x in out["removed"] if not is_test_file(x.split("::")[0])}
    return out


def _constant_users(idx: Index) -> dict:
    """symbol -> constants it reads; lets a changed constant impact the functions that use it."""
    consts = {s.name: s.key for s in idx.symbols.values() if s.kind == "constant" and not s.is_test}
    users: dict = {}
    for s in idx.symbols.values():
        if s.is_test or s.kind == "constant":
            continue
        for r in s.refs:
            if r in consts:
                users.setdefault(consts[r], set()).add(s.key)
    return users


def _run(cmd: str, repo: str, timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, shell=True, cwd=repo, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr)[-8000:]
    except subprocess.TimeoutExpired as e:
        return 124, f"timed out after {timeout}s\n{(e.stdout or '')[-2000:] if isinstance(e.stdout, str) else ''}"


def _parse_junit(path: str) -> dict:
    res = {}
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, FileNotFoundError):
        return res
    for tc in root.iter("testcase"):
        cls, name = tc.get("classname", ""), tc.get("name", "")
        failed = tc.find("failure") is not None or tc.find("error") is not None
        skipped = tc.find("skipped") is not None
        status = "failed" if failed else ("skipped" if skipped else "passed")
        # parametrized cases (test_x[a], test_x[b]) roll up to test_x: worst status wins
        for key in {(cls, name), (cls, name.split("[", 1)[0])}:
            prev = res.get(key)
            if prev is None or _RANK[status] > _RANK[prev]:
                res[key] = status
    return res


_RANK = {"skipped": 0, "passed": 1, "failed": 2}


def run_tests(repo: str, cfg: dict, test_ids: list[str], idx: Index, timeout: int = 900) -> dict:
    """Run only the selected tests. Returns {test_id: passed|failed|error|skipped}."""
    results = {}
    py = [t for t in test_ids if idx.tests.get(t, {}).get("lang") == "python"]
    js = [t for t in test_ids if idx.tests.get(t, {}).get("lang") == "js"]
    out_log = ""
    if py and cfg.get("python_test_command"):
        with tempfile.TemporaryDirectory() as td:
            xml = os.path.join(td, "junit.xml")
            cmd = cfg["python_test_command"].replace("{tests}", " ".join(shlex.quote(t) for t in py))
            if "pytest" in cmd:
                cmd += f" --junitxml={shlex.quote(xml)}"
            code, log = _run(cmd, repo, timeout)
            out_log += log
            parsed = _parse_junit(xml)
            for t in py:
                file, *parts = t.split("::")
                name = parts[-1]
                mod = file[:-3].replace("/", ".")
                cls = ".".join([mod, *parts[:-1]])
                status = parsed.get((cls, name))
                if status is None:   # collection error or unparsable output: fall back on exit code
                    status = "error" if code not in (0, 5) else "passed"
                results[t] = status
    if js:
        files = sorted({idx.tests[t]["file"] for t in js})
        if cfg.get("js_test_command"):
            cmd = cfg["js_test_command"].replace("{files}", " ".join(shlex.quote(f) for f in files))
            code, log = _run(cmd, repo, timeout)
            out_log += log
            for t in js:
                results[t] = "passed" if code == 0 else "failed"
        else:
            for t in js:
                results[t] = "not_run"
    return {"results": results, "log": out_log}


NEAR_LINES = 15      # a rule this close to an edited line of its function is "at risk"
SMALL_FUNCTION = 40  # in a function this short, any edit puts its rules at risk


def _near_change(sym, head_rule, entry, hunks) -> bool:
    """Is an unchanged rule close enough to the edit to need a second look?

    In a 1,000-line function (Parse Server's buildWhereClause) one edited line used to mark all
    of its 50 rules "at risk"."""
    if sym.end - sym.start <= SMALL_FUNCTION:
        return True
    file = head_rule.file if head_rule else entry["file"]
    line = head_rule.line if head_rule else entry.get("line") or 0
    return any(a - NEAR_LINES <= line <= b + NEAR_LINES for a, b in hunks.get(file, []))


def check(repo: str, base: str, cfg: dict, author: str | None = None, run: bool = True,
          preview_url: str | None = None, screen_opts: dict | None = None) -> dict:
    """Check the PR. With ``preview_url``, also open the screens listed in the spec on that preview build.

    ``screen_opts`` overrides ``cfg["screens"]`` (mode, driver, timeout_s, wait_s) and may add
    ``headers`` (sent to the preview, e.g. a Vercel protection bypass) and ``screenshots`` (folder).
    """
    if not gitutil.is_repo(repo):
        raise SystemExit("specguard check: not a git repository")
    mb = gitutil.merge_base(repo, gitutil.resolve(repo, base))
    report = {"base": base, "merge_base": mb, "head": gitutil.head_sha(repo), "findings": [],
              "new_behaviors": [], "blind_spots": [], "cosmetic_files": [], "tests": {}, "warnings": []}

    try:
        base_spec = specmod.parse(gitutil.show(repo, mb, SPEC_FILE), f"{SPEC_FILE}@base")
    except ValueError as e:
        raise SystemExit(f"specguard check: {e}")
    try:
        head_spec = specmod.load(repo)
    except ValueError as e:
        report["findings"].append(_finding("spec_invalid", "blocking", detail=str(e)))
        head_spec = specmod.empty()
    truth = {rid: e for rid, e in base_spec["rules"].items() if e["status"] in specmod.TRUTH}
    if not truth:
        report["warnings"].append("No approved spec on the base branch yet: run `specguard init`, review "
                                  "and approve rules, and merge .specguard/spec.json to the base branch. "
                                  "Showing impact and blind spots only.")

    changes = [c for c in gitutil.changed_files(repo, mb) if c[2] != SPEC_FILE]
    code_changes = [c for c in changes if language_of(c[1]) or language_of(c[2])]
    base_files = {}
    for st, old, new in code_changes:
        if st != "A":
            t = gitutil.show(repo, mb, old)
            if t is not None:
                base_files[old] = t
    base_idx = Index(scan_texts(base_files), cfg)
    head_idx = build_index(repo, cfg)
    diff = _symbol_diff(base_idx, head_idx, code_changes)
    report["cosmetic_files"] = diff["cosmetic_files"]
    report["changed_files"] = diff["changed_files"]
    report["symbols"] = {k: sorted(v) if not isinstance(v, dict) else v
                         for k, v in diff.items() if k in ("modified", "added", "removed", "moved")}

    head_rules = {}
    for r in head_idx.rules:
        head_rules.setdefault(r.rule_id, r)
    # the base side scans only the changed files, so its feature labels (part of a rule id) can
    # differ from a full scan: match base rules on the approved rule's own feature instead
    base_by_anchor = defaultdict(list)
    for r in base_idx.rules:
        base_by_anchor[(r.file, r.symbol, r.kind)].append(r)

    def base_rule(rid, e):
        for r in base_by_anchor.get((e["file"], e["symbol"], e["kind"]), []):
            if "R-" + sha(f"{e.get('feature')}|{r.symbol}|{r.kind}|{r.subject}|{r.ordinal}", 10) == rid:
                return r
        return None
    stale = []        # approved rules that already disagreed with the code on the base branch
    base_rule_ids = {r.rule_id for r in base_idx.rules}
    changed_paths = {old for _, old, _ in code_changes} | {new for _, _, new in code_changes}
    sym_by_qual = {}
    for s in head_idx.symbols.values():
        sym_by_qual.setdefault(s.qualname, []).append(s)

    def anchor_key(e):
        k = f"{e['file']}::{e['symbol']}"
        if k in head_idx.symbols:
            return k
        cands = sym_by_qual.get(e["symbol"], [])
        return cands[0].key if len(cands) == 1 else None

    hunks = gitutil.changed_lines(repo, mb)
    touched_rules = {}
    for rid, e in truth.items():
        if e["file"] not in changed_paths and not any(
                e["symbol"] == k.split("::", 1)[1] for k in diff["moved"]):
            continue
        h_spec = head_spec["rules"].get(rid)
        if e.get("source") == "llm":
            key = anchor_key(e)
            cur_fp = head_idx.symbols[key].norm_hash if key else None
        else:
            hr = head_rules.get(rid)
            cur_fp = hr.fingerprint if hr else None
            # Blame the PR only for what it changed. If the base branch already disagreed with the
            # approval (spec made by an older SpecGuard, or code merged without re-approval), the
            # same difference shows up here without this PR having caused it.
            if e["file"] in base_files and e.get("approved_fingerprint"):
                br = base_rule(rid, e)
                base_fp = br.fingerprint if br else None
                if base_fp != e["approved_fingerprint"]:
                    stale.append(rid)
                    if cur_fp == base_fp:
                        continue
                    f = _finding("at_risk", "review", rid, e, distance=0, observed=head_rules[rid].statement
                                 if rid in head_rules else None,
                                 detail="Changed in this PR, but this rule was already out of date on the base "
                                        "branch; re-approve it with `specguard scan` and `specguard approve`.")
                    report["findings"].append(f)
                    touched_rules[rid] = f
                    continue
        if cur_fp is None:
            if h_spec is None:
                f = _finding("removal_approved", "info", rid, e, detail="Rule removed from code and spec in this PR.")
            else:
                f = _finding("removed", "blocking", rid, e,
                             detail="Approved behaviour no longer found in the code.")
            report["findings"].append(f)
            touched_rules[rid] = f
            continue
        if cur_fp != e.get("approved_fingerprint"):
            now_stmt = head_rules[rid].statement if rid in head_rules else "(code changed)"
            if h_spec and h_spec.get("status") == "approved" and h_spec.get("approved_fingerprint") == cur_fp:
                f = _finding("intentional_change", "info", rid, e, observed=now_stmt,
                             new_expected=h_spec.get("expected"), changed_by=h_spec.get("approved_by"),
                             detail="Behaviour change approved in this PR's spec update.")
            elif e.get("kind") == "field" and same_field_contract(e.get("observed") or "", now_stmt):
                f = _finding("moved", "info", rid, e, observed=now_stmt,
                             detail="Field definition rewritten; external name, type and default unchanged.")
            else:
                f = _finding("violation", "blocking", rid, e, observed=now_stmt,
                             detail="Code no longer matches the approved behaviour.")
            report["findings"].append(f)
            touched_rules[rid] = f
            continue
        key = anchor_key(e)
        if key and key in diff["modified"] and e.get("kind") in ("guard", "branch", "llm") \
                and _near_change(head_idx.symbols[key], head_rules.get(rid), e, hunks):
            f = _finding("at_risk", "review", rid, e, distance=0,
                         detail="Code around this approved rule changed; the rule itself still holds statically.")
            report["findings"].append(f)
            touched_rules[rid] = f

    if stale:
        made_by = base_spec.get("scanner", 1)
        why = (f"the spec was made by an older SpecGuard (rule format {made_by}, now {specmod.SCANNER})"
               if made_by != specmod.SCANNER else "the code changed after these rules were approved")
        report["warnings"].append(
            f"{len(stale)} approved rule(s) in the changed files no longer matched the code on the base branch, "
            f"because {why}. They were not counted against this PR. Run `specguard scan` on the base branch, "
            f"re-approve, and commit .specguard/spec.json.")
    # indirect impact through callers and constant users
    edges = {k: set(v) for k, v in head_idx.callers.items()}
    for c, users in _constant_users(head_idx).items():
        edges.setdefault(c, set()).update(users)
    seeds = diff["modified"] | diff["added"]
    changed_consts = [head_idx.symbols[k].name for k in seeds if head_idx.symbols[k].kind == "constant"]
    for k in list(seeds):     # a changed constant impacts its readers
        seeds |= _constant_users(head_idx).get(k, set())
    impacted = head_idx.expand(seeds, edges, int(cfg.get("impact_depth", 2)))
    for rid, e in truth.items():
        if rid in touched_rules:
            continue
        key = anchor_key(e)
        if key and key in impacted and (impacted[key] > 0 or key not in diff["modified"]) \
                and e.get("kind") in ("guard", "branch", "llm"):
            if impacted[key] == 0:
                names = [c for c in changed_consts if re.search(rf"\b{re.escape(c)}\b", e.get("code") or "")]
                if not names:
                    continue      # function reads a changed constant, but this rule does not use it
                why = f"Uses {', '.join(names)}, which changed in this PR."
            else:
                why = f"Depends on changed code ({impacted[key]} call hop(s) away)."
            f = _finding("at_risk", "review", rid, e, distance=impacted[key], detail=why)
            report["findings"].append(f)
            touched_rules[rid] = f

    # new behaviour introduced by this PR -> needs spec review, never silently accepted
    for rid, r in head_rules.items():
        if r.file in changed_paths and rid not in base_rule_ids and rid not in truth:
            hs = head_spec["rules"].get(rid)
            report["new_behaviors"].append({
                "rule_id": rid, "feature": r.feature, "kind": r.kind, "statement": r.statement,
                "file": r.file, "line": r.line, "symbol": r.symbol,
                "approved_in_pr": bool(hs and hs.get("status") == "approved"),
                "approved_by": hs.get("approved_by") if hs else None})

    # a removed rule whose exact behaviour reappears elsewhere in this PR was moved, not removed
    # (constant moved to a settings module, guard moved into a dependency, field moved to a base class)
    def _norm(st):
        return re.sub(r"^[A-Za-z_][\w]*\.", "", st or "")      # "Profile.image: str" ~ "Base.image: str"
    for f in [x for x in report["findings"] if x["category"] == "removed"]:
        fp = (truth.get(f["rule_id"]) or {}).get("approved_fingerprint")
        for n in report["new_behaviors"]:
            hr = head_rules.get(n["rule_id"])
            if n["kind"] == f["kind"] and ((hr is not None and hr.fingerprint == fp)
                                           or n["statement"] == f["expected"]
                                           or (f["kind"] == "field" and _norm(n["statement"]) == _norm(f["expected"]))):
                report["new_behaviors"].remove(n)
                f.update(category="moved", severity="info", observed=n["statement"], new_rule_id=n["rule_id"],
                         moved_to=f"{n['file']}::{n['symbol']}",
                         detail=f"Same behaviour now lives in {n['file']} ({n['symbol']}). Run `specguard scan` to re-key.")
                break

    # pair "removed" + "new" in the same symbol and kind: that is a changed rule, show before/after
    import difflib
    for f in [x for x in report["findings"] if x["category"] == "removed" and x["kind"] == "field"]:
        for n in report["new_behaviors"]:
            if n["kind"] == "field" and n["symbol"] == f["symbol"] and same_field_contract(f["expected"], n["statement"]):
                report["new_behaviors"].remove(n)
                f.update(category="moved", severity="info", observed=n["statement"], new_rule_id=n["rule_id"],
                         detail="Renamed in code; external (wire) name, type and default unchanged.")
                break
    for f in [x for x in report["findings"] if x["category"] == "removed"]:
        best, score = None, 0.0
        for n in report["new_behaviors"]:
            if n["symbol"] == f["symbol"] and n["kind"] == f["kind"]:
                r = difflib.SequenceMatcher(None, f["expected"] or "", n["statement"]).ratio()
                if r > score:
                    best, score = n, r
        if best and score >= 0.5:
            report["new_behaviors"].remove(best)
            hr = head_rules.get(best["rule_id"])
            if hr is not None and hr.fingerprint == (truth.get(f["rule_id"]) or {}).get("approved_fingerprint"):
                # same code, same statement: only the inferred feature label (and so the id) moved
                f.update(category="relabelled", severity="info", observed=best["statement"],
                         new_rule_id=best["rule_id"],
                         detail="Behaviour unchanged; its feature label changed. Run `specguard scan` to re-key.")
            elif best["approved_in_pr"]:
                f.update(category="intentional_change", severity="info", observed=best["statement"],
                         changed_by=best["approved_by"], new_rule_id=best["rule_id"],
                         detail="Behaviour change approved in this PR's spec update.")
            else:
                f.update(category="violation", severity="blocking", observed=best["statement"],
                         new_rule_id=best["rule_id"], detail="Code no longer matches the approved behaviour.")

    # blind spots: behaviour changed where no approved rule lives
    anchored = {anchor_key(e) for e in truth.values()}
    anchored.discard(None)
    for k in sorted(diff["modified"] | diff["added"]):
        s = head_idx.symbols[k]
        if s.kind == "class":
            continue
        near = head_idx.expand([k], head_idx.callers, 2)
        if not (set(near) & anchored):
            report["blind_spots"].append({"symbol": s.qualname, "file": s.file, "line": s.start,
                                          "feature": head_idx.feature_of(s.file, s.qualname),
                                          "change": "added" if k in diff["added"] else "modified"})

    # spec edits in this PR: who approved what
    author = author or os.environ.get("SPECGUARD_AUTHOR") or os.environ.get("GITHUB_ACTOR") or ""
    for rid, hs in head_spec["rules"].items():
        bs = base_spec["rules"].get(rid)
        changed = bs is None or len(hs.get("history") or []) != len(bs.get("history") or []) or any(
            bs.get(k) != hs.get(k) for k in ("status", "approved_fingerprint", "approved_by", "expected", "approved_at"))
        if not changed or hs.get("status") != "approved":
            continue
        if cfg.get("require_independent_approval", True) and author and hs.get("approved_by") == author:
            report["findings"].append(_finding(
                "self_approval", "blocking", rid, hs,
                detail=f"Rule approved by the PR author ({author}). Ask a spec owner to approve it."))
    for rid, bs in truth.items():
        hs = head_spec["rules"].get(rid)
        if rid in touched_rules:
            continue
        if hs is None or hs.get("status") == "rejected" or (
                hs.get("expected") != bs.get("expected")
                and len(hs.get("history") or []) == len(bs.get("history") or [])):
            report["findings"].append(_finding(
                "spec_tampered", "blocking", rid, bs,
                detail="Approved rule was edited or deleted in the spec without a matching approval."))

    # impact-based tests
    const_users = _constant_users(head_idx)

    def test_targets(k):
        return {k} | const_users.get(k, set())

    risky_anchors = set()
    for f in report["findings"]:
        k = anchor_key(f) if f.get("file") else None
        if k:
            risky_anchors |= test_targets(k)
    # renamed / moved code keeps its behaviour but can break imports: always re-run its tests
    relocated = set(diff["moved"].values())
    renamed_to = {new for st, old, new in code_changes if st == "R"}
    relocated |= {k for k, s in head_idx.symbols.items() if s.file in renamed_to and not s.is_test}
    selected = head_idx.tests_covering(seeds | risky_anchors | relocated)
    selected |= {t for t, v in head_idx.tests.items() if v["file"] in changed_paths}
    selected = sorted(selected)
    tests = {"total": len(head_idx.tests), "selected": selected, "results": {}}
    if run and selected:
        out = run_tests(repo, cfg, selected, head_idx)
        tests["results"], tests["log"] = out["results"], out["log"]
    report["tests"] = tests
    failed = {t for t, s in tests["results"].items() if s in ("failed", "error")}
    for f in report["findings"]:
        k = anchor_key(f) if f.get("file") else None
        cov = sorted(t for t in selected if k and test_targets(k) & head_idx.tests[t]["covers"])
        f["tests"] = cov
        if f["category"] == "at_risk":
            if not cov:
                f["test_status"] = "untested"
            elif not run:
                f["test_status"] = "not_run"
            else:
                f["test_status"] = "failing" if set(cov) & failed else "passing"
    for t in sorted(failed):
        report["findings"].append({"category": "test_failure", "severity": "blocking", "rule_id": None,
                                   "test": t, "detail": f"Impacted test {tests['results'][t]}."})

    # screens on the preview build
    sopts = {**(cfg.get("screens") or {}), **(screen_opts or {})}
    _check_screens(repo, report, base_spec, head_spec, changes, preview_url, sopts, cfg)

    fail_on = set(cfg.get("fail_on") or BLOCKING_DEFAULT)
    if sopts.get("blocking", True):
        fail_on.add("screen_broken")
    if sopts.get("unreachable_blocks", False):
        fail_on.add("screen_error")
    blocking = [f for f in report["findings"] if f["category"] in fail_on or f["category"] == "spec_invalid"
                or f["category"] == "spec_tampered"]
    sc = report["screens"]
    report["verdict"] = "fail" if blocking else (
        "review" if any(f["category"] == "at_risk" and f.get("test_status") != "passing" for f in report["findings"])
        or report["new_behaviors"] or any(sc["changes"].values())
        or any(r["status"] != "match" for r in sc["results"]) else "pass")
    cats: dict[str, int] = {}
    for f in report["findings"]:
        cats[f["category"]] = cats.get(f["category"], 0) + 1
    report["summary"] = {"findings": cats, "new_behaviors": len(report["new_behaviors"]),
                         "blind_spots": len(report["blind_spots"]), "cosmetic_files": len(report["cosmetic_files"]),
                         "tests_selected": len(selected), "tests_total": tests["total"],
                         "tests_failed": len(failed), "approved_rules": len(truth),
                         "features_impacted": sorted({f.get("feature") for f in report["findings"] if f.get("feature")}),
                         "screens_checked": len(sc["results"]),
                         "screens_broken": sum(r["status"] == "broken" for r in sc["results"]),
                         "screens_unchecked": sum(r["status"] == "error" for r in sc["results"])}
    return report


def _check_screens(repo, report, base_spec, head_spec, changes, preview_url, opts, cfg=None) -> None:
    sc = {"results": [], "skipped": [], "warnings": [], "changes": {"added": [], "removed": [], "changed": []},
          "preview_url": preview_url, "driver": None, "mode": opts.get("mode", "changed")}
    report["screens"] = sc
    head_screens = screenmod.get(head_spec)
    errs = screenmod.validate(head_spec.get("screens"))
    if errs:
        report["findings"].append(_finding("spec_invalid", "blocking", detail="Screens: " + "; ".join(errs)))
        return
    base_screens = [s for s in screenmod.get(base_spec) if isinstance(s, dict)]
    sc["changes"] = screenmod.spec_changes(base_screens, head_screens)
    if not head_screens:
        return
    if not preview_url:
        sc["warnings"].append(f"The spec lists {len(head_screens)} screen(s), but no preview URL was given, so "
                              "screens were not checked. Pass `--preview-url` (the `preview-url` input of the Action).")
        return
    from .graph import _excluded
    paths = {p for _, old, new in changes for p in (old, new) if not _excluded(p, cfg or {})}
    changed_names = set(sc["changes"]["added"]) | set(sc["changes"]["changed"])
    sel = screenmod.select(head_screens, paths, sc["mode"], changed_names)
    chosen = {s["name"] for s, _ in sel}
    sc["skipped"] = [s["name"] for s in head_screens if s["name"] not in chosen]
    out = screenmod.run(sel, preview_url, opts.get("driver", "auto"), opts.get("headers"),
                        opts.get("timeout_s", 30), opts.get("wait_s", 0), opts.get("screenshots"))
    sc["results"], sc["driver"] = out["results"], out["driver"]
    sc["warnings"] += out["warnings"]
    for r in sc["results"]:
        if r["status"] == "broken":
            report["findings"].append({"category": "screen_broken", "severity": "blocking", "rule_id": None,
                                       "screen": r["name"], "path": r["path"], "detail": "; ".join(r["problems"])})
        elif r["status"] == "error":
            report["findings"].append({"category": "screen_error", "severity": "review", "rule_id": None,
                                       "screen": r["name"], "path": r["path"], "detail": "; ".join(r["problems"])})


# ------------------------------------------------------------------------------- rendering
MAX_ROWS = 30            # rows per table in the PR comment; the JSON report has everything
MAX_MD_CHARS = 60000     # GitHub's limit for one comment is 65,536 characters


def _md_escape(s) -> str:
    return re.sub(r"([|`])", r"\\\1", str(s or ""))


def to_markdown(rep: dict) -> str:
    v = rep["verdict"]
    head = {"fail": "❌ **SpecGuard: approved behaviour is broken**",
            "review": "⚠️ **SpecGuard: approved behaviour at risk, review needed**",
            "pass": "✅ **SpecGuard: no approved behaviour affected**"}[v]
    risky = [f for f in rep["findings"] if f["category"] == "at_risk"]
    if v == "review" and all(f.get("test_status") == "passing" for f in risky):
        head = "⚠️ **SpecGuard: new behaviour needs spec review**"
    elif v == "pass" and risky:
        head = f"✅ **SpecGuard: no approved behaviour broken** ({len(risky)} touched rule(s) verified by their tests)"
    s = rep["summary"]
    sc = rep.get("screens") or {}
    code_broken = any(f["category"] in ("violation", "removed", "test_failure", "self_approval", "spec_tampered",
                                         "spec_invalid") for f in rep["findings"])
    if v == "fail" and not code_broken and s.get("screens_broken"):
        head = "❌ **SpecGuard: a screen no longer matches the spec**"
    elif v == "review" and not risky and not rep["new_behaviors"] and s.get("screens_unchecked"):
        head = "⚠️ **SpecGuard: screens could not be checked on the preview build**"
    elif v == "review" and not risky and not rep["new_behaviors"] and any((sc.get("changes") or {}).values()):
        head = "⚠️ **SpecGuard: screen expectations changed, spec review needed**"
    lines = [head, ""]
    lines.append(f"Checked against **{s['approved_rules']}** approved rules · features impacted: "
                 f"{', '.join(s['features_impacted']) or 'none'} · impact-selected tests: {s['tests_selected']}/{s['tests_total']}"
                 + (f" · failed: {s['tests_failed']}" if rep["tests"].get("results") else " (not run)")
                 + (f" · screens checked: {s['screens_checked']}" if s.get("screens_checked") else ""))
    for w in rep.get("warnings", []):
        lines += ["", f"> ⚠️ {w}"]
    groups = [("violation", "🔴 Approved behaviour changed"), ("removed", "🔴 Approved behaviour removed"),
              ("test_failure", "🔴 Impacted tests failing"), ("self_approval", "🔴 Self-approved spec change"),
              ("spec_tampered", "🔴 Spec edited without approval"), ("spec_invalid", "🔴 Spec file invalid"),
              ("at_risk", "🟠 At risk: verify"), ("intentional_change", "🔵 Intentional changes (approved in this PR)"),
              ("removal_approved", "🔵 Removals approved in this PR"), ("relabelled", "⚪ Feature label changed (behaviour identical)"),
              ("moved", "⚪ Moved (behaviour identical, new location)")]
    verified = [f for f in rep["findings"] if f["category"] == "at_risk" and f.get("test_status") == "passing"]
    for cat, title in groups:
        items = [f for f in rep["findings"] if f["category"] == cat and f not in verified]
        if not items:
            continue
        lines += ["", f"### {title} ({len(items)})", ""]
        if cat == "test_failure":
            lines += [f"- `{f['test']}`: {f['detail']}" for f in items]
            continue
        if cat == "spec_invalid":
            lines += [f"- {f['detail']}" for f in items]
            continue
        lines += ["| Rule | Feature | Expected (approved) | Now | Where | Tests |", "|---|---|---|---|---|---|"]
        hidden = len(items) - MAX_ROWS
        items = items[:MAX_ROWS]
        for f in items:
            now_ = f.get("observed") or f.get("new_expected") or f.get("detail")
            if cat == "at_risk":
                now_ = f"{f['detail']}"
            tests = f.get("test_status") or ("—" if not f.get("tests") else f"{len(f['tests'])} selected")
            if f.get("test_status") == "untested":
                tests = "⚠️ no test covers this"
            lines.append(f"| `{f['rule_id']}` | {f.get('feature')} | {_md_escape(f.get('expected'))} | "
                         f"{_md_escape(now_)} | `{f.get('file')}:{f.get('line')}` | {tests} |")
        if hidden > 0:
            lines.append(f"| … | | {hidden} more, see `specguard check --format json` | | | |")
    if verified:
        lines += ["", f"<details><summary>🟢 At risk but covered by passing impacted tests ({len(verified)})</summary>", ""]
        lines += [f"- `{f['rule_id']}` {f.get('feature')}: {_md_escape(f.get('expected'))} — {f['detail']}"
                  for f in verified[:MAX_ROWS]]
        if len(verified) > MAX_ROWS:
            lines.append(f"- … {len(verified) - MAX_ROWS} more")
        lines += ["", "</details>"]
    lines += screenmod.to_markdown(sc)
    lines += screenmod.changes_markdown(sc.get("changes") or {"added": [], "removed": [], "changed": []})
    if rep["new_behaviors"]:
        lines += ["", f"### 🆕 New behaviour needing spec review ({len(rep['new_behaviors'])})", ""]
        for n in rep["new_behaviors"][:MAX_ROWS]:
            tag = f" ✅ approved by {n['approved_by']}" if n["approved_in_pr"] else ""
            lines.append(f"- `{n['rule_id']}` **{n['feature']}**: {_md_escape(n['statement'])} "
                         f"(`{n['file']}:{n['line']}`){tag}")
        if len(rep["new_behaviors"]) > MAX_ROWS:
            lines.append(f"- … {len(rep['new_behaviors']) - MAX_ROWS} more, see `specguard check --format json`")
    if rep["blind_spots"]:
        lines += ["", f"<details><summary>🕳️ Blind spots: changed code with no approved spec "
                      f"({len(rep['blind_spots'])})</summary>", ""]
        lines += [f"- `{b['file']}:{b['line']}` {b['symbol']} ({b['feature']}, {b['change']})"
                  for b in rep["blind_spots"][:MAX_ROWS]]
        if len(rep["blind_spots"]) > MAX_ROWS:
            lines.append(f"- … {len(rep['blind_spots']) - MAX_ROWS} more")
        lines += ["", "</details>"]
    if rep["cosmetic_files"]:
        lines += ["", f"<sub>Ignored {len(rep['cosmetic_files'])} file(s) with formatting/comment-only changes: "
                      f"{', '.join(rep['cosmetic_files'][:10])}</sub>"]
    if v == "fail" and code_broken:
        lines += ["", "**How to resolve:** fix the code so it matches the approved rule, or, if the change is "
                      "intended, ask a spec owner to run `specguard approve --rule <id>` and commit "
                      "`.specguard/spec.json` to this PR."]
    text = "\n".join(lines) + "\n"
    if len(text) > MAX_MD_CHARS:    # GitHub refuses comments over 65,536 characters
        cut = text.rfind("\n", 0, MAX_MD_CHARS - 200)
        text = text[:cut] + "\n\n… report cut to fit a PR comment; run `specguard check --format json` for all of it.\n"
    return text
