"""Thin, defensive wrappers around the git CLI."""
from __future__ import annotations

import os
import re
import subprocess


class GitError(RuntimeError):
    pass


def git(repo: str, *args: str, check: bool = True, binary: bool = False):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if check and p.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {p.stderr.decode('utf-8', 'replace').strip()}")
    return p.stdout if binary else p.stdout.decode("utf-8", "replace")


def is_repo(repo: str) -> bool:
    try:
        return git(repo, "rev-parse", "--is-inside-work-tree", check=True).strip() == "true"
    except (GitError, FileNotFoundError):
        return False


def has_commits(repo: str) -> bool:
    return subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q", "HEAD"],
                          capture_output=True).returncode == 0


def head_sha(repo: str) -> str:
    return git(repo, "rev-parse", "HEAD").strip() if has_commits(repo) else ""


def resolve(repo: str, ref: str) -> str:
    p = subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}"],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise GitError(f"unknown ref '{ref}'. In CI, fetch the base branch first "
                       f"(actions/checkout with fetch-depth: 0).")
    return p.stdout.strip()


def merge_base(repo: str, a: str, b: str = "HEAD") -> str:
    p = subprocess.run(["git", "-C", repo, "merge-base", a, b], capture_output=True, text=True)
    if p.returncode != 0:
        # unrelated histories / shallow clone: fall back to the base ref itself
        return resolve(repo, a)
    return p.stdout.strip()


def show(repo: str, ref: str, path: str) -> str | None:
    p = subprocess.run(["git", "-C", repo, "show", f"{ref}:{path}"], capture_output=True)
    if p.returncode != 0:
        return None
    if b"\x00" in p.stdout[:8000]:
        return None
    return p.stdout.decode("utf-8", "replace")


def list_files(repo: str) -> list[str]:
    if is_repo(repo):
        out = git(repo, "ls-files", "-co", "--exclude-standard", "-z")
        return sorted({f for f in out.split("\x00") if f and os.path.isfile(os.path.join(repo, f))})
    skip = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".specguard"}
    files = []
    for root, dirs, names in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".")]
        for n in names:
            files.append(os.path.relpath(os.path.join(root, n), repo).replace(os.sep, "/"))
    return sorted(files)


def changed_files(repo: str, base: str) -> list[tuple[str, str, str]]:
    """(status, old_path, new_path) between `base` and the *working tree* (incl. untracked)."""
    out = git(repo, "diff", "--name-status", "-M", "-z", base)
    parts = [p for p in out.split("\x00") if p]
    res, i = [], 0
    while i < len(parts):
        st = parts[i]
        if st.startswith(("R", "C")):
            res.append((st[0], parts[i + 1], parts[i + 2]))
            i += 3
        else:
            res.append((st[0], parts[i + 1], parts[i + 1]))
            i += 2
    for f in git(repo, "ls-files", "--others", "--exclude-standard", "-z").split("\x00"):
        if f:
            res.append(("A", f, f))
    return res


def changed_lines(repo: str, base: str) -> dict[str, list[tuple[int, int]]]:
    """new_path -> [(first, last)] line ranges of the working tree that differ from `base`."""
    out = git(repo, "diff", "-U0", "-M", "--no-color", base, check=False) or ""
    res: dict[str, list[tuple[int, int]]] = {}
    cur = None
    for line in out.splitlines():
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@") and cur:
            m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", line)
            if m:
                start, n = int(m.group(1)), int(m.group(2) or 1)
                res.setdefault(cur, []).append((start, start + max(n, 1) - 1))
    return res


def config_value(repo: str, key: str) -> str:
    try:
        return git(repo, "config", key, check=False).strip()
    except FileNotFoundError:
        return ""
