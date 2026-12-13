"""End-to-end run on a real third-party app: Flask's official tutorial (flaskr).

Clones pallets/flask, copies examples/tutorial into a fresh git repo, runs the full SpecGuard
workflow (init -> review -> approve -> commit), then opens realistic PRs and compares
SpecGuard with flaskr's own test suite (24 tests).

Usage:  pip install flask pytest && python bench/e2e_flaskr.py [--out docs/E2E_FLASKR.md]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from conftest import ENV, Repo  # noqa: E402
from specguard import spec as specmod  # noqa: E402
from specguard.config import load_config  # noqa: E402
from specguard.guard import check, to_markdown  # noqa: E402

B, A = "flaskr/blog.py", "flaskr/auth.py"

# (name, kind, edits, test-file edits for intentional changes)
SCENARIOS = [
    ("IDOR: author check deleted", "regression",
     [(B, '    if check_author and post["author_id"] != g.user["id"]:\n        abort(403)\n', "")]),
    ("Admin backdoor in author check", "regression",
     [(B, 'if check_author and post["author_id"] != g.user["id"]:',
       'if check_author and post["author_id"] != g.user["id"] and not g.user["username"].startswith("admin"):')]),
    ("Login bypass for a 'debug' user", "regression",
     [(A, "        if user is None:\n            error = \"Incorrect username.\"",
       "        if user is None and username != \"debug\":\n            error = \"Incorrect username.\"")]),
    ("Delete no longer requires login", "regression",
     [(B, '@bp.route("/<int:id>/delete", methods=("POST",))\n@login_required\n', '@bp.route("/<int:id>/delete", methods=("POST",))\n')]),
    ("Password no longer required", "regression",
     [(A, '        elif not password:\n            error = "Password is required."\n', "")]),
    ("Empty titles allowed on update", "regression",
     [(B, '        if not title:\n            error = "Title is required."\n\n        if error is not None:\n            flash(error)\n        else:\n            db = get_db()\n            db.execute(\n                "UPDATE',
       '        if error is not None:\n            flash(error)\n        else:\n            db = get_db()\n            db.execute(\n                "UPDATE')]),
    ("Non-author gets 404 instead of 403", "regression",
     [(B, "        abort(403)", "        abort(404)")]),
    ("Missing post returns 500 (404 check removed)", "regression",
     [(B, '    if post is None:\n        abort(404, f"Post id {id} doesn\'t exist.")\n', "")]),
    ("Docs and comments only", "benign",
     [(B, '    """Create a new post for the current user."""', '    """Create a new post owned by the logged-in user."""\n    # see docs/blog.md')]),
    ("Refactor: rename local variable", "benign",
     [(B, '        body = request.form["body"]\n        error = None\n\n        if not title:\n            error = "Title is required."\n\n        if error is not None:\n            flash(error)\n        else:\n            db = get_db()\n            db.execute(\n                "INSERT INTO post (title, body, author_id) VALUES (?, ?, ?)",\n                (title, body, g.user["id"]),',
       '        content = request.form["body"]\n        error = None\n\n        if not title:\n            error = "Title is required."\n\n        if error is not None:\n            flash(error)\n        else:\n            db = get_db()\n            db.execute(\n                "INSERT INTO post (title, body, author_id) VALUES (?, ?, ?)",\n                (title, content, g.user["id"]),')]),
    ("New feature: /about page", "benign",
     [(B, '@bp.route("/create", methods=("GET", "POST"))',
       '@bp.route("/about")\ndef about():\n    return render_template("blog/index.html", posts=[])\n\n\n@bp.route("/create", methods=("GET", "POST"))')]),
]

INTENTIONAL = ("Intentional: generic login error (no user enumeration)",
               [(A, 'error = "Incorrect username."', 'error = "Incorrect username or password."'),
                (A, 'error = "Incorrect password."', 'error = "Incorrect username or password."'),
                ("tests/test_auth.py", 'b"Incorrect username."', 'b"Incorrect username or password."'),
                ("tests/test_auth.py", 'b"Incorrect password."', 'b"Incorrect username or password."')])


def sh(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True, env=ENV)


def setup(work: str) -> Repo:
    src = os.path.join(work, "flask")
    if not os.path.exists(src):
        p = sh(f"git clone -q --depth 1 https://github.com/pallets/flask {src}", work)
        if p.returncode:
            sys.exit(f"clone failed: {p.stderr}")
    path = os.path.join(work, "flaskr")
    shutil.rmtree(path, ignore_errors=True)
    shutil.copytree(os.path.join(src, "examples", "tutorial"), path)
    r = Repo(path)
    sh("git init -q -b main && git add -A && git commit -qm 'flaskr tutorial'", path)
    t0 = time.time()
    assert sh(f"{sys.executable} -m specguard init", path).returncode == 0
    init_s = time.time() - t0
    # the review a maintainer would do: drop infrastructure rules, approve the rest
    sp = specmod.load(path)
    infra = [rid for rid, e in sp["rules"].items() if e["feature"] in ("flaskr", "core")]
    specmod.reject(sp, infra, "maintainer", "infrastructure, not product behaviour")
    specmod.approve(sp, specmod.select(sp, status="proposed"), "maintainer")
    specmod.save(path, sp)
    r.commit("approve spec")
    r.stats = {"init_s": init_s, **specmod.stats(sp)}
    return r


def own_tests(path) -> bool:
    return sh(f"{sys.executable} -m pytest -q -p no:cacheprovider", path).returncode != 0


def run(r: Repo, name, edits, approve_as=None):
    r.git("checkout", "-q", "main")
    r.git("checkout", "-qB", "pr")
    for path, old, new in edits:
        r.replace(path, old, new)
    if approve_as:
        sp = specmod.load(r.path)
        specmod.merge_scan(sp, r.index())
        specmod.approve(sp, specmod.select(sp, status="needs_review") + specmod.select(sp, status="proposed"), approve_as)
        specmod.save(r.path, sp)
    t0 = time.time()
    rep = check(r.path, "main", load_config(r.path), author="contributor")
    secs = time.time() - t0
    tests_fail = own_tests(r.path)
    why = next((f"{f['category']}: `{f.get('expected')}`" + (f" → `{f['observed']}`" if f.get("observed") else "")
                for f in rep["findings"] if f["category"] in ("violation", "removed")), "")
    if not why:
        why = next((f"{f['category']}: {f.get('test') or f.get('expected')}" for f in rep["findings"]
                    if f["category"] in ("test_failure", "intentional_change")), "")
    if not why and rep["new_behaviors"]:
        why = "new behaviour for review: " + rep["new_behaviors"][0]["statement"]
    r.git("checkout", "-q", "--", ".")
    r.git("clean", "-qfd")
    return {"name": name, "verdict": rep["verdict"], "tests_fail": tests_fail, "secs": secs,
            "selected": len(rep["tests"]["selected"]), "total": rep["tests"]["total"], "why": why,
            "md": to_markdown(rep)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--work", default=tempfile.mkdtemp())
    a = ap.parse_args()
    r = setup(a.work)
    rows = [(kind, run(r, n, e)) for n, kind, e in SCENARIOS]
    intentional = run(r, INTENTIONAL[0], INTENTIONAL[1], approve_as="security-lead")
    lines = ["# End-to-end on a real app: Flask tutorial (flaskr)", "",
             f"Source: [pallets/flask examples/tutorial](https://github.com/pallets/flask/tree/main/examples/tutorial) · "
             f"{r.stats['total']} rules proposed in {r.stats['init_s']:.2f}s · own test suite: 24 tests", "",
             "| PR | Kind | flaskr's own tests | SpecGuard | Tests SpecGuard ran | What SpecGuard said |", "|---|---|---|---|---|---|"]
    for kind, x in rows:
        tests = "❌ fail (blocks)" if x["tests_fail"] else "✅ pass"
        sg = {"fail": "⛔ blocked", "review": "🟠 review", "pass": "✅ pass"}[x["verdict"]]
        lines.append(f"| {x['name']} | {kind} | {tests} | {sg} | {x['selected']}/{x['total']} | {x['why'].replace('|', '/')} |")
    reg = [x for k, x in rows if k == "regression"]
    ben = [x for k, x in rows if k == "benign"]
    lines += ["", f"- Regressions blocked: own tests **{sum(x['tests_fail'] for x in reg)}/{len(reg)}**, "
                  f"SpecGuard **{sum(x['verdict'] == 'fail' for x in reg)}/{len(reg)}**",
              f"- Harmless PRs blocked: own tests {sum(x['tests_fail'] for x in ben)}/{len(ben)}, "
              f"SpecGuard {sum(x['verdict'] == 'fail' for x in ben)}/{len(ben)}",
              f"- Median SpecGuard check: {sorted(x['secs'] for _, x in rows)[len(rows) // 2]:.2f}s including selected tests", "",
              "## Intentional change, approved by a spec owner in the PR", "",
              f"{intentional['name']}: verdict **{intentional['verdict']}**, own tests "
              f"{'fail' if intentional['tests_fail'] else 'pass'} (tests updated in the same PR). {intentional['why']}", "",
              "## Sample PR comment (admin backdoor)", "", rows[1][1]["md"]]
    md = "\n".join(lines) + "\n"
    if a.out:
        with open(a.out, "w") as f:
            f.write(md)
    print(md)
    print(json.dumps({"regressions": len(reg), "benign": len(ben)}))


if __name__ == "__main__":
    main()
