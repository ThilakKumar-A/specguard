"""Backtest: would SpecGuard have blocked PRs that were already merged?

For each past PR (a merge or squash commit C on the main line), SpecGuard replays C against the approved
spec as of C's first parent, exactly as `specguard check` would have run on that PR:

  * spec = the .specguard/spec.json committed at C^1, if the repo had one ("repo spec"), otherwise a
    spec scanned at C^1 with every extracted rule approved ("bootstrapped": stricter than a human review)
  * PR = the diff C^1..C applied to a clean checkout of C^1

Which PRs to replay:
  * reverted PRs, found from history: "This reverts commit <sha>" (git revert) and GitHub's
    "Reverts owner/repo#123" (the Revert button), so it needs no issue tracker
  * a control group of ordinary PRs from the same stretch of history that were never reverted, so the
    report shows how often SpecGuard would have blocked normal work (the cost), not only the catches
  * or an explicit list of commits (e.g. PRs linked to incidents)

A block on a reverted PR is not proof SpecGuard caught the *reason* it was reverted: the report lists the
rules involved and the revert commit so a person can judge each one.
"""
from __future__ import annotations

import os
import random
import re
import shutil
import statistics
import subprocess
import tempfile
import time
from collections import Counter

from . import spec as specmod
from .config import SPEC_FILE, load_config
from .graph import build_index
from .guard import check
from .scanners import is_test_file, language_of

_ENV = {"GIT_AUTHOR_NAME": "specguard-backtest", "GIT_AUTHOR_EMAIL": "backtest@specguard.invalid",
        "GIT_COMMITTER_NAME": "specguard-backtest", "GIT_COMMITTER_EMAIL": "backtest@specguard.invalid",
        "GIT_TERMINAL_PROMPT": "0"}

REVERT_SHA = re.compile(r"This reverts commit ([0-9a-f]{7,40})", re.I)
REVERT_PR = re.compile(r"Reverts [\w.-]+/[\w.-]+#(\d+)")
PR_NUM = re.compile(r"(?:\(#(\d+)\)\s*$|^Merge pull request #(\d+)\b)")


class BacktestError(Exception):
    pass


def _git(repo, *args, inp=None, check_=True) -> str:
    p = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, input=inp,
                       env={**os.environ, **_ENV})
    if check_ and p.returncode:
        raise BacktestError(f"git {' '.join(args[:3])}: {p.stderr.strip()[:300]}")
    return p.stdout


def _log(repo, *args) -> list[dict]:
    out = _git(repo, "log", "--format=%H%x00%P%x00%s%x00%b%x1e", *args)
    commits = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if not rec:
            continue
        sha, parents, subj, body = (rec.split("\x00") + ["", "", ""])[:4]
        commits.append({"sha": sha, "parents": parents.split(), "subject": subj, "body": body})
    return commits


def _pr_number(subject: str) -> str | None:
    m = PR_NUM.search(subject)
    return (m.group(1) or m.group(2)) if m else None


def _code_files(repo, sha) -> list[str]:
    files = _git(repo, "diff", "--name-only", f"{sha}^1", sha).split()
    return [f for f in files if language_of(f) and not is_test_file(f)]


def find_reverted(repo: str, limit: int = 50, rev: str = "HEAD") -> list[dict]:
    """PRs on the main line that a later commit reverted, newest first."""
    history = _log(repo, "--first-parent", rev)
    by_sha = {c["sha"]: c for c in history}
    by_pr = {}
    for c in history:
        n = _pr_number(c["subject"])
        if n:
            by_pr.setdefault(n, c)
    found, seen = [], set()
    for c in _log(repo, rev, "-i", "--grep=revert"):
        target = None
        m = REVERT_SHA.search(c["body"]) or REVERT_SHA.search(c["subject"])
        if m:
            try:
                full = _git(repo, "rev-parse", "--verify", "-q", m.group(1) + "^{commit}").strip()
            except BacktestError:
                full = ""
            target = by_sha.get(full)
            if target is None and full:              # commit inside a merged branch: find the PR merge
                target = _merge_containing(repo, full, history)
        if target is None:
            m = REVERT_PR.search(c["body"])
            if m:
                target = by_pr.get(m.group(1))
        if target is None or target["sha"] in seen or not target["parents"]:
            continue
        if target["subject"].lower().startswith("revert"):
            continue                                  # revert of a revert: that PR restored known code
        if not _code_files(repo, target["sha"]):
            continue                                  # docs / CI / tests only: nothing to guard
        seen.add(target["sha"])
        found.append({**target, "label": "reverted", "reverted_by": c["sha"], "revert_subject": c["subject"]})
        if len(found) >= limit:
            break
    return found


def _contains(repo, sha, commit) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", sha, commit], cwd=repo).returncode == 0


def _merge_containing(repo, sha, history) -> dict | None:
    """The first main-line commit whose history contains sha (binary search: containment is monotonic)."""
    chain = history[::-1]                             # oldest -> newest
    lo, hi = 0, len(chain)
    while lo < hi:
        mid = (lo + hi) // 2
        if _contains(repo, sha, chain[mid]["sha"]):
            hi = mid
        else:
            lo = mid + 1
    # only a PR merge counts: "Merge branch 'maintenance'" brings in many unrelated changes
    if lo < len(chain) and len(chain[lo]["parents"]) > 1 and _pr_number(chain[lo]["subject"]):
        return chain[lo]
    return None


def find_controls(repo: str, n: int, exclude: set, seed: int = 7, rev: str = "HEAD",
                  window: list[dict] | None = None) -> list[dict]:
    """Ordinary main-line PRs (never reverted, not reverts) that touch code, sampled reproducibly."""
    pool = []
    for c in _log(repo, "--first-parent", rev, "-n", "2000"):
        if c["sha"] in exclude or not c["parents"] or "revert" in c["subject"].lower():
            continue
        pool.append(c)
    if window:                                        # same era as the reverted PRs
        shas = [c["sha"] for c in pool]
        idx = [shas.index(w["sha"]) for w in window if w["sha"] in shas] or [0]
        lo, hi = max(0, min(idx) - 50), max(idx) + 50
        pool = pool[lo:hi + 1]
    rng = random.Random(seed)
    rng.shuffle(pool)
    out = []
    for c in pool:
        if _code_files(repo, c["sha"]):
            out.append({**c, "label": "control", "reverted_by": None})
            if len(out) >= n:
                break
    return out


def replay(repo: str, pr: dict, run_tests: bool = False, approve_all_if_no_spec: bool = True) -> dict:
    sha = pr["sha"]
    base = pr["parents"][0]
    work = tempfile.mkdtemp(prefix="sg-backtest-")
    wt = os.path.join(work, "wt")
    branch = f"sg-backtest-{sha[:10]}"
    row = {"sha": sha, "subject": pr["subject"], "label": pr["label"], "reverted_by": pr.get("reverted_by"),
           "revert_subject": pr.get("revert_subject"), "verdict": "error", "spec_mode": None, "rules": 0,
           "findings": {}, "reasons": [], "new_behaviors": 0, "blind_spots": 0, "tests": None,
           "seconds": 0.0, "error": None, "code_files": len(_code_files(repo, sha))}
    t0 = time.time()
    try:
        _git(repo, "worktree", "add", "-q", "--detach", wt, base)
        _git(wt, "checkout", "-q", "-B", branch)
        cfg = load_config(wt)
        sp = specmod.load(wt) if os.path.exists(os.path.join(wt, SPEC_FILE)) else None
        if sp and any(e["status"] == "approved" for e in sp["rules"].values()):
            row["spec_mode"] = "repo spec"
        elif approve_all_if_no_spec:
            sp = specmod.load(wt)
            specmod.merge_scan(sp, build_index(wt, cfg), commit=base)
            specmod.approve(sp, specmod.select(sp, status="proposed"), "backtest")
            specmod.save(wt, sp)
            _git(wt, "add", "-A", ".specguard")
            _git(wt, "commit", "-q", "--no-verify", "-m", "backtest: bootstrapped spec")
            row["spec_mode"] = "bootstrapped"
        else:
            raise BacktestError("no approved spec at the PR's base")
        row["rules"] = sum(1 for e in sp["rules"].values() if e["status"] == "approved")
        patch = _git(repo, "diff", "--binary", base, sha)
        if patch.strip():
            _git(wt, "apply", "--whitespace=nowarn", inp=patch)
        rep = check(wt, branch, cfg, author="pr-author", run=run_tests)
        row["verdict"] = rep["verdict"]
        row["findings"] = dict(Counter(f["category"] for f in rep["findings"]))
        row["new_behaviors"] = len(rep["new_behaviors"])
        row["blind_spots"] = len(rep["blind_spots"])
        row["tests"] = {"selected": len(rep["tests"].get("selected", [])), "total": rep["tests"].get("total", 0),
                        "failed": rep["summary"].get("tests_failed", 0)} if run_tests else None
        order = ("violation", "removed", "test_failure", "self_approval", "spec_tampered", "at_risk")
        for cat in order:
            for f in rep["findings"]:
                if f["category"] == cat and len(row["reasons"]) < 5:
                    row["reasons"].append({"category": cat, "rule_id": f.get("rule_id"), "file": f.get("file"),
                                           "line": f.get("line"), "expected": f.get("expected") or f.get("test"),
                                           "observed": f.get("observed")})
    except Exception as e:  # one bad PR must not end the backtest
        row["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    finally:
        row["seconds"] = round(time.time() - t0, 2)
        _git(repo, "worktree", "remove", "--force", wt, check_=False)
        _git(repo, "branch", "-D", branch, check_=False)
        shutil.rmtree(work, ignore_errors=True)
    return row


def backtest(repo: str, reverted: int = 20, controls: int | None = None, commits: list[str] | None = None,
             run_tests: bool = False, rev: str = "HEAD", seed: int = 7, progress=None) -> dict:
    repo = os.path.abspath(repo)
    if _git(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise BacktestError("shallow clone: fetch full history first (git fetch --unshallow)")
    prs = []
    if commits:
        for c in commits:
            full = _git(repo, "rev-parse", "--verify", c + "^{commit}").strip()
            (info,) = _log(repo, "-n", "1", full)
            if not info["parents"]:
                raise BacktestError(f"{c} is a root commit: nothing to replay against")
            prs.append({**info, "label": "given", "reverted_by": None})
    else:
        prs = find_reverted(repo, reverted, rev)
        n_controls = len(prs) if controls is None else controls
        if n_controls:
            prs += find_controls(repo, n_controls, {p["sha"] for p in prs}, seed, rev, window=prs or None)
    rows = []
    for pr in prs:
        row = replay(repo, pr, run_tests)
        rows.append(row)
        if progress:
            progress(row)
    return {"repo": repo, "head": _git(repo, "rev-parse", rev).strip(), "run_tests": run_tests, "rows": rows,
            "summary": summarize(rows)}


def summarize(rows: list[dict]) -> dict:
    out = {}
    for label in ("reverted", "control", "given"):
        rs = [r for r in rows if r["label"] == label and not r["error"]]
        if not rs and not any(r["label"] == label for r in rows):
            continue
        v = Counter(r["verdict"] for r in rs)
        out[label] = {"replayed": len(rs), "errors": sum(1 for r in rows if r["label"] == label and r["error"]),
                      "blocked": v.get("fail", 0), "review": v.get("review", 0), "pass": v.get("pass", 0)}
    ok = [r for r in rows if not r["error"]]
    out["median_seconds"] = statistics.median([r["seconds"] for r in ok]) if ok else 0
    out["spec_modes"] = dict(Counter(r["spec_mode"] for r in ok))
    return out


def _pct(a, b):
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "0/0"


def to_markdown(res: dict, name: str | None = None, url: str | None = None) -> str:
    s = res["summary"]
    title = name or os.path.basename(res["repo"])
    L = [f"# SpecGuard backtest: {title}", ""]
    L.append(f"Replayed past PRs against the approved spec as of each PR's base · head `{res['head'][:10]}` · "
             f"tests {'run' if res['run_tests'] else 'not run (spec engine only)'} · "
             f"median {s['median_seconds']:.2f}s per PR")
    modes = s.get("spec_modes", {})
    if modes.get("bootstrapped"):
        L += ["", "> Spec: this repo had no committed SpecGuard spec, so each base was scanned and **every extracted "
                  "rule approved** (stricter than a human review, which would reject some rules as noise)."]
    L += ["", "| PRs | Replayed | Would have blocked | Sent to review | Passed | Errors |", "|---|---|---|---|---|---|"]
    names = {"reverted": "Later reverted", "control": "Never reverted (control)", "given": "Given"}
    for label in ("reverted", "control", "given"):
        if label in s:
            x = s[label]
            L.append(f"| {names[label]} | {x['replayed']} | **{_pct(x['blocked'], x['replayed'])}** | "
                     f"{_pct(x['review'], x['replayed'])} | {x['pass']} | {x['errors']} |")
    if "reverted" in s and "control" in s and s["control"]["replayed"]:
        r, c = s["reverted"], s["control"]
        L += ["", f"Block rate on reverted PRs vs ordinary PRs: **{_pct(r['blocked'], r['replayed'])}** vs "
                  f"**{_pct(c['blocked'], c['replayed'])}**. The control rate is the cost: how often normal work "
                  "would have needed a spec owner's approval."]

    def link(sha):
        return f"[`{sha[:8]}`]({url}/commit/{sha})" if url else f"`{sha[:8]}`"

    for label in ("reverted", "given", "control"):
        rs = [r for r in res["rows"] if r["label"] == label]
        if not rs:
            continue
        L += ["", f"## {names[label]}", "", "| PR | Verdict | Findings | Reverted by |", "|---|---|---|---|"]
        for r in rs:
            v = {"fail": "⛔ blocked", "review": "🟠 review", "pass": "✅ pass"}.get(r["verdict"], "💥 error")
            f = ", ".join(f"{k} {n}" for k, n in sorted(r["findings"].items(), key=lambda kv: -kv[1])) or "—"
            if r["error"]:
                f = r["error"][:80]
            rb = f"{link(r['reverted_by'])} {r['revert_subject'][:50]}" if r.get("reverted_by") else ""
            L.append(f"| {link(r['sha'])} {r['subject'][:70].replace('|', '/')} | {v} | {f} | {rb.replace('|', '/')} |")
        blocked = [r for r in rs if r["verdict"] in ("fail", "review") and r["reasons"]]
        if blocked:
            L += ["", "<details><summary>Why (approved rule → what the PR changed it to)</summary>", ""]
            for r in blocked:
                L.append(f"**{link(r['sha'])} {r['subject'][:90]}**")
                for x in r["reasons"]:
                    exp = (x["expected"] or "").replace("\n", " ")[:160]
                    obs = (x["observed"] or "").replace("\n", " ")[:160]
                    L.append(f"- {x['category']} `{x.get('file') or ''}`: `{exp}`" + (f" → `{obs}`" if obs and x['category'] != 'at_risk' else ""))
                L.append("")
            L.append("</details>")
    return "\n".join(L) + "\n"
