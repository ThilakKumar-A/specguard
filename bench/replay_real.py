"""Replay real commits of a real repo through the installed `specguard` CLI, exactly as a user would.

For each recent first-parent commit C that touches source code:
  worktree at C^ -> `specguard init --no-workflow` -> `specguard approve --all` -> commit spec
  -> apply C's diff and commit it on a PR branch -> `specguard check --base main --no-tests --format json`.
Writes one JSON line per commit. This is how docs/REAL_WORLD.md was produced:

    git clone --depth 800 https://github.com/healthchecks/healthchecks /tmp/hc
    python bench/replay_real.py /tmp/hc 25 /tmp/hc.jsonl            # SG=path/to/specguard to pick a build

Usage: replay_real.py REPO N OUT.jsonl
"""
import json, os, shutil, subprocess, sys, time

if len(sys.argv) != 4:
    sys.exit(__doc__)
repo, n, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
SG = os.environ.get("SG", "specguard")
ENV = {**os.environ, "GIT_AUTHOR_NAME": "maint", "GIT_AUTHOR_EMAIL": "m@example.invalid",
       "GIT_COMMITTER_NAME": "maint", "GIT_COMMITTER_EMAIL": "m@example.invalid"}
EXT = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")

def run(cmd, cwd, inp=None, check=True):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=ENV, input=inp)
    if check and p.returncode:
        raise RuntimeError(f"{' '.join(cmd)}: {p.stderr[-800:]}")
    return p

def git(cwd, *a, **k):
    return run(["git", *a], cwd, **k).stdout

cands = []
for line in git(repo, "log", "--first-parent", "--no-merges", "--format=%H\t%s", "-n", str(n * 25)).splitlines():
    sha, subj = line.split("\t", 1)
    try:
        files = git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", f"{sha}^", sha).split()
    except RuntimeError:
        continue
    if any(f.endswith(EXT) for f in files):
        cands.append((sha, subj, files))
    if len(cands) >= n:
        break

done = set()
if os.path.exists(out):
    done = {json.loads(l)["sha"] for l in open(out)}
TAG = os.environ.get("TAG", "x")
work = f"/tmp/wt-{os.path.basename(repo)}-{TAG}"
for sha, subj, files in cands:
    if sha in done:
        continue
    rec = {"sha": sha, "subject": subj, "files": len(files)}
    shutil.rmtree(work, ignore_errors=True)
    git(repo, "worktree", "prune")
    try:
        git(repo, "worktree", "add", "-q", "-f", "--detach", work, f"{sha}^")
        git(work, "checkout", "-q", "-B", f"base-{TAG}")
        shutil.rmtree(os.path.join(work, ".specguard"), ignore_errors=True)
        t = time.time(); p = run([SG, "init", "--no-workflow"], work, check=False)
        rec["init_s"] = round(time.time() - t, 2); rec["init_rc"] = p.returncode
        if p.returncode:
            rec["error"] = "init: " + (p.stderr or p.stdout)[-600:]; raise StopIteration
        p = run([SG, "approve", "--all", "--reviewer", "maintainer"], work, check=False)
        if p.returncode:
            rec["error"] = "approve: " + (p.stderr or p.stdout)[-600:]; raise StopIteration
        git(work, "add", "-A", "-f", ".specguard"); git(work, "commit", "-qm", "approved spec", "--no-verify")
        git(work, "checkout", "-q", "-B", f"pr-{TAG}")
        patch = git(repo, "diff", "--binary", f"{sha}^", sha)
        git(work, "apply", "--whitespace=nowarn", inp=patch)
        git(work, "add", "-A"); git(work, "commit", "-qm", subj[:70], "--no-verify")
        t = time.time()
        p = run([SG, "check", "--base", f"base-{TAG}", "--no-tests", "--author", "contributor", "--format", "json",
                 "--out", f"{work}.json"], work, check=False)
        rec["check_s"] = round(time.time() - t, 2); rec["check_rc"] = p.returncode
        if p.returncode not in (0, 1):
            rec["error"] = "check: " + (p.stderr or p.stdout)[-800:]; raise StopIteration
        rep = json.load(open(f"{work}.json"))
        rec["report"] = rep
    except StopIteration:
        pass
    except Exception as e:  # noqa
        rec["error"] = f"harness: {e}"[-800:]
    with open(out, "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(sha[:8], rec.get("check_rc"), rec.get("init_s"), rec.get("check_s"), rec.get("error", "")[:120], flush=True)
shutil.rmtree(work, ignore_errors=True)
git(repo, "worktree", "prune")
