"""End-to-end run of the screen checks, the way a team would use them.

Copies the demo app (examples/acme_billing, with its approved rules and screens) into a fresh git
repo, then opens one pull request per scenario. For each PR it starts the app from the PR's code
(the stand-in for a Vercel/Netlify preview build), runs the `specguard` command as CI would, and
records the verdict and the exact PR comment.

Usage:
    python bench/e2e_screens.py [--driver auto|playwright|http] [--out docs/E2E_SCREENS.md]
    python bench/e2e_screens.py --prepare /tmp/demo --scenario "Pricing button renamed"
        (only build that PR's repo and leave it checked out, for testing the GitHub Action)

Runs `specguard` from PATH when it is installed (to test the installed package), else `python -m specguard`.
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
DEMO = os.path.join(ROOT, "examples", "acme_billing")
ENV = {**os.environ, "GIT_AUTHOR_NAME": "Dev", "GIT_AUTHOR_EMAIL": "dev@example.com", "GIT_COMMITTER_NAME": "Dev",
       "GIT_COMMITTER_EMAIL": "dev@example.com", "PYTHONDONTWRITEBYTECODE": "1"}

PRICING_HTML, INVOICE_HTML, LAYOUT = "app/templates/pricing.html", "app/templates/invoice.html", "app/templates/layout.html"

# (name, expected verdict, [(file, old, new)], screen spec edit or None)
SCENARIOS = [
    ("Harmless: new button colour", "pass",
     [(LAYOUT, "background: #2b59c3", "background: #1f8a4c")], None),
    ("Harmless: new paragraph on the home page", "pass",
     [("app/templates/home.html", "<p>Invoices, refunds and plans for your team.</p>",
       "<p>Invoices, refunds and plans for your team.</p>\n  <p>Now with EU VAT.</p>")], None),
    ("Pricing button renamed (screen only, no backend rule)", "fail",
     [(PRICING_HTML, '<button type="submit">Upgrade to Pro</button>', '<button type="submit">Buy</button>')], None),
    ("Refund button removed from the invoice page", "fail",
     [(INVOICE_HTML, '  <form method="post" action="/invoices/$id/refund"><button type="submit">Refund</button></form>\n',
       "")], None),
    ("Pro seat limit 50 -> 500 in code (rule and screen)", "fail",
     [("app/users/accounts.py", '"pro": 50', '"pro": 500')], None),
    ("German VAT 19% -> 16% in code (rule and invoice total)", "fail",
     [("app/billing/pricing.py", '"DE": 0.19', '"DE": 0.16')], None),
    ("Intended rename, screen spec updated in the same PR", "review",
     [(PRICING_HTML, '<button type="submit">Upgrade to Pro</button>', '<button type="submit">Go Pro</button>')],
     ("Pricing", "buttons", ["Go Pro"])),
]


def git(repo, *args):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, env=ENV)
    if p.returncode:
        raise SystemExit(f"git {' '.join(args)}: {p.stderr}")
    return p.stdout


def specguard_cmd():
    exe = shutil.which("specguard")
    return [exe] if exe else [sys.executable, "-m", "specguard"]


def make_base(path):
    shutil.copytree(DEMO, path, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    subprocess.run(["git", "init", "-q", "-b", "main", path], check=True, env=ENV)
    git(path, "add", "-A")
    git(path, "commit", "-qm", "Demo app with approved rules and screens")


def apply(repo, name, edits, spec_edit):
    git(repo, "checkout", "-q", "main")
    git(repo, "checkout", "-qb", "pr-" + "".join(c if c.isalnum() else "-" for c in name.lower())[:40])
    for rel, old, new in edits:
        full = os.path.join(repo, rel)
        text = open(full, encoding="utf-8").read()
        assert old in text, f"{old!r} not in {rel}"
        with open(full, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new, 1))
    if spec_edit:
        sp_path = os.path.join(repo, ".specguard", "spec.json")
        sp = json.load(open(sp_path, encoding="utf-8"))
        screen, key, value = spec_edit
        next(s for s in sp["screens"] if s["name"] == screen)["expect"][key] = value
        with open(sp_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(sp, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", name)


def start_site(repo):
    p = subprocess.Popen([sys.executable, "-m", "app.site", "--port", "0"], cwd=repo, env=ENV,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    line = p.stdout.readline()
    if "http://" not in line:
        raise SystemExit(f"demo site did not start: {p.stderr.read()}")
    return p, line.strip().rsplit(" ", 1)[-1]


def run_scenario(base, work, sc, driver):
    name, expected, edits, spec_edit = sc
    repo = os.path.join(work, "repo")
    shutil.rmtree(repo, ignore_errors=True)
    shutil.copytree(base, repo)
    apply(repo, name, edits, spec_edit)
    site, url = start_site(repo)
    try:
        t0 = time.monotonic()
        common = specguard_cmd() + ["-C", repo, "check", "--base", "main", "--preview-url", url,
                                    "--screen-driver", driver, "--author", "dev"]
        md_path = os.path.join(work, "comment.md")
        p = subprocess.run(common + ["--out", md_path], capture_output=True, text=True, env=ENV)
        secs = time.monotonic() - t0
        j = subprocess.run(common + ["--format", "json", "--no-tests"], capture_output=True, text=True, env=ENV)
        rep = json.loads(j.stdout)
        comment = open(md_path, encoding="utf-8").read().replace(url, "http://preview.example")
    finally:
        site.terminate()
        site.wait(timeout=10)
    res = rep["screens"]["results"]
    return {"name": name, "expected": expected, "verdict": rep["verdict"], "exit": p.returncode,
            "ok": rep["verdict"] == expected and p.returncode == (1 if expected == "fail" else 0),
            "screens": ", ".join(f"{r['name']}: {r['status']}" for r in res) or "none",
            "rules": sorted({f["category"] for f in rep["findings"] if not f["category"].startswith("screen")}),
            "driver": rep["screens"].get("driver"), "seconds": round(secs, 1), "comment": comment}


def report(rows, driver):
    ok = sum(r["ok"] for r in rows)
    lines = ["# End-to-end test: screen checks on pull requests", "",
             f"Generated by `python bench/e2e_screens.py --driver {driver}`. Each row is a pull request on a fresh "
             "copy of the demo app (`examples/acme_billing`), whose `main` branch has 28 approved rules and 3 approved screens "
             "(Home, Pricing, Invoice) approved. The app is started from the PR's code as its preview build, and "
             "`specguard check --preview-url ...` runs exactly as it does in CI.", "",
             f"**Result: {ok}/{len(rows)} pull requests got the expected verdict.** "
             f"Screens were read with: {rows[0]['driver'] if rows else '-'}.", "",
             "| Pull request | Expected | SpecGuard | Exit code | Screens checked | Backend findings | Time |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        mark = "✅" if r["ok"] else "❌"
        lines.append(f"| {r['name']} | {r['expected']} | {mark} {r['verdict']} | {r['exit']} | {r['screens']} | "
                     f"{', '.join(r['rules']) or 'none'} | {r['seconds']}s |")
    lines += ["", "## The PR comments, exactly as posted", ""]
    for r in rows:
        lines += [f"### {r['name']}", "", "<blockquote>", "", r["comment"].strip(), "", "</blockquote>", ""]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--driver", default="auto", choices=["auto", "playwright", "http"])
    ap.add_argument("--out")
    ap.add_argument("--prepare", help="build one scenario's repo at this path and stop")
    ap.add_argument("--scenario", help="scenario name (prefix) for --prepare")
    a = ap.parse_args()
    if a.prepare:
        sc = next(s for s in SCENARIOS if s[0].startswith(a.scenario or ""))
        make_base(a.prepare)
        apply(a.prepare, sc[0], sc[2], sc[3])
        print(f"{a.prepare}: PR branch for '{sc[0]}' checked out; base branch is main")
        return
    work = tempfile.mkdtemp(prefix="specguard-e2e-screens-")
    base = os.path.join(work, "base")
    make_base(base)
    rows = []
    for sc in SCENARIOS:
        r = run_scenario(base, work, sc, a.driver)
        rows.append(r)
        print(f"{'ok ' if r['ok'] else 'BAD'} {r['verdict']:6} (expected {r['expected']:6}) {r['name']}  [{r['screens']}]",
              flush=True)
    md = report(rows, a.driver)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"wrote {a.out}")
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(0 if all(r["ok"] for r in rows) else 1)


if __name__ == "__main__":
    main()
