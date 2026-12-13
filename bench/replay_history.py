"""Replay a real repository's commit history through SpecGuard.

For each commit C (newest first, non-merge, touching source code):
  1. check out C^ and run `specguard init`, then approve every proposed rule (a fully-reviewed spec),
  2. apply C's diff to the working tree, as if C were an open PR,
  3. run `specguard check` against C^ (tests off: the point is the spec engine on real diffs).

Real history has no labels saying "this commit was a regression", so what this measures is
robustness on real code (crashes, runtime) and the noise SpecGuard creates: how often ordinary
commits are blocked or sent to review, and why. Every blocked commit is listed so a person can
judge whether the block was right (the commit really did change approved behaviour) or noise.

    python bench/replay_history.py --repo /path/to/clone --commits 60 --out docs/E2E_REPLAY.md
"""
from __future__ import annotations

import argparse
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from specguard import spec as specmod  # noqa: E402
from specguard.config import load_config  # noqa: E402
from specguard.graph import build_index  # noqa: E402
from specguard.guard import check  # noqa: E402
from specguard.scanners import language_of  # noqa: E402

ENV = {**os.environ, "GIT_AUTHOR_NAME": "replay", "GIT_AUTHOR_EMAIL": "replay@example.invalid",
       "GIT_COMMITTER_NAME": "replay", "GIT_COMMITTER_EMAIL": "replay@example.invalid"}


def git(cwd, *args, check_=True, inp=None):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=ENV, input=inp)
    if check_ and p.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout


def candidate_commits(repo, n):
    out = []
    for line in git(repo, "log", "--no-merges", "--format=%H\t%s", "-n", str(n * 4)).splitlines():
        sha, subj = line.split("\t", 1)
        files = git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).split()
        if not git(repo, "rev-list", "--parents", "-n", "1", sha).split()[1:]:
            continue                                     # root commit
        if any(language_of(f) for f in files):
            out.append((sha, subj, files))
        if len(out) >= n:
            break
    return out


def replay(src, sha, subj, files, work):
    wt = os.path.join(work, "wt")
    shutil.rmtree(wt, ignore_errors=True)
    git(src, "worktree", "prune")
    git(src, "worktree", "add", "-q", "--detach", wt, f"{sha}^")
    try:
        git(wt, "checkout", "-q", "-B", f"replay-{sha[:8]}")
        t0 = time.time()
        cfg = load_config(wt)
        idx = build_index(wt, cfg)
        sp = specmod.load(wt)
        specmod.merge_scan(sp, idx, commit=f"{sha}^")
        specmod.approve(sp, specmod.select(sp, status="proposed"), "maintainer")
        specmod.save(wt, sp)
        init_s = time.time() - t0
        git(wt, "add", "-A", ".specguard")
        git(wt, "commit", "-qm", "approved spec")
        patch = git(src, "diff", "--binary", f"{sha}^", sha)
        git(wt, "apply", "--whitespace=nowarn", inp=patch)
        t0 = time.time()
        rep = check(wt, f"replay-{sha[:8]}", cfg, author="contributor", run=False)
        check_s = time.time() - t0
        cats = Counter(f["category"] for f in rep["findings"])
        return {"sha": sha[:8], "subject": subj[:70], "verdict": rep["verdict"], "cats": cats,
                "new": len(rep["new_behaviors"]), "blind": len(rep["blind_spots"]),
                "rules": len(sp["rules"]), "init_s": init_s, "check_s": check_s,
                "files": len(files), "error": None,
                "examples": [(f["category"], f.get("expected"), f.get("observed")) for f in rep["findings"]
                             if f["category"] in ("violation", "removed")][:3]}
    except Exception as e:  # a crash is a result, not a reason to stop
        return {"sha": sha[:8], "subject": subj[:70], "verdict": "crash", "error": f"{type(e).__name__}: {e}",
                "cats": Counter(), "new": 0, "blind": 0, "rules": 0, "init_s": 0, "check_s": 0,
                "files": len(files), "examples": []}
    finally:
        git(src, "worktree", "remove", "--force", wt, check_=False)
        git(src, "branch", "-D", f"replay-{sha[:8]}", check_=False)


def report(name, rows):
    ok = [r for r in rows if r["verdict"] != "crash"]
    v = Counter(r["verdict"] for r in rows)
    cats = sum((r["cats"] for r in ok), Counter())
    L = [f"# Real-history replay: {name}", "",
         f"{len(rows)} real commits replayed as PRs against a fully-approved spec at their parent. "
         "Tests were not run (the app's suite needs Postgres), so this measures the spec engine alone.", "",
         "| Verdict | Commits |", "|---|---|"]
    for k in ("pass", "review", "fail", "crash"):
        L.append(f"| {k} | {v.get(k, 0)} |")
    L += ["", f"- Crashes: **{v.get('crash', 0)}**",
          f"- Spec size at parent: median {statistics.median([r['rules'] for r in ok]) if ok else 0:.0f} rules",
          f"- Spec build (scan + approve): median {statistics.median([r['init_s'] for r in ok]) if ok else 0:.2f}s",
          f"- `specguard check`: median {statistics.median([r['check_s'] for r in ok]) if ok else 0:.2f}s, "
          f"max {max([r['check_s'] for r in ok] or [0]):.2f}s",
          "- Findings across all commits: " + (", ".join(f"{k} {n}" for k, n in cats.most_common()) or "none"), "",
          "## Every commit", "", "| Commit | Subject | Files | Verdict | Findings | New rules | Blind spots |",
          "|---|---|---|---|---|---|---|"]
    for r in rows:
        f = ", ".join(f"{k} {n}" for k, n in r["cats"].most_common()) or ("—" if not r["error"] else r["error"][:60])
        L.append(f"| `{r['sha']}` | {r['subject'].replace('|', '/')} | {r['files']} | {r['verdict']} | {f} | {r['new']} | {r['blind']} |")
    blocked = [r for r in rows if r["verdict"] == "fail"]
    if blocked:
        L += ["", "## Why commits were blocked", ""]
        for r in blocked:
            L.append(f"**`{r['sha']}` {r['subject']}**")
            for cat, exp, obs in r["examples"]:
                L.append(f"- {cat}: `{exp}`" + (f" → `{obs}`" if obs else ""))
            L.append("")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="a local clone with history")
    ap.add_argument("--commits", type=int, default=40)
    ap.add_argument("--name", default=None)
    ap.add_argument("--out")
    a = ap.parse_args()
    src = os.path.abspath(a.repo)
    work = tempfile.mkdtemp(prefix="sg-replay-")
    rows = []
    for sha, subj, files in candidate_commits(src, a.commits):
        r = replay(src, sha, subj, files, work)
        rows.append(r)
        print(f"{r['sha']} {r['verdict']:6} {dict(r['cats'])} {r['error'] or ''}", flush=True)
    md = report(a.name or os.path.basename(src), rows)
    if a.out:
        open(a.out, "w").write(md)
    print(md)


if __name__ == "__main__":
    main()
