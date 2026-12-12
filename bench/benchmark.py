"""Seeded-regression benchmark on the demo app.

Compares three ways a team can gate a PR:
  1. run-all-tests CI           (what most teams do today)
  2. file-level test selection  (classic test impact analysis: tests that touch changed files)
  3. SpecGuard                  (approved-spec diff + impact-selected tests)

Each scenario is a realistic PR. Regressions break approved behaviour; benign PRs must not be blocked.
Usage: python bench/benchmark.py [--out docs/BENCHMARK.md]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from conftest import make_repo  # noqa: E402
from specguard.guard import check  # noqa: E402

P, I, U = "app/billing/pricing.py", "app/billing/invoices.py", "app/users/accounts.py"

REGRESSIONS = [
    ("Enterprise threshold raised 10k -> 20k", [(P, "ENTERPRISE_THRESHOLD = 10_000", "ENTERPRISE_THRESHOLD = 20_000")]),
    ("Refund limit ignores earlier refunds", [(I, "if amount > inv.amount - inv.refunded:", "if amount > inv.amount:")]),
    ("Refunds opened to members", [(I, '@require_role("owner")\ndef refund', '@require_role("owner", "member")\ndef refund')]),
    ("Zero-seat invoices allowed", [(I, '    if seats <= 0:\n        raise HTTPError(400, "seats must be positive")\n', "")]),
    ("Volume discount 10% -> 12%", [(P, "        discount = 0.10", "        discount = 0.12")]),
    ("Pro seat limit 50 -> 500", [(U, '"pro": 50', '"pro": 500')]),
    ("German VAT 19% -> 16%", [(P, '"DE": 0.19', '"DE": 0.16')]),
    ("Paid invoices can be paid again", [(I, 'if inv.status != "draft":', 'if inv.status == "void":')]),
    ("Email validation dropped", [(U, '    if "@" not in email:\n        raise HTTPError(400, "invalid email")\n', "")]),
    ("Discount cap 30% -> 5%", [(P, "MAX_DISCOUNT = 0.30", "MAX_DISCOUNT = 0.05")]),
    ("Negative prices allowed", [(I, "if unit_price < 0:", "if unit_price < -1000:")]),
    ("Rename module, imports not updated", "RENAME_BROKEN"),
    ("Invoice pay opened to all roles", [(I, '@require_role("owner", "billing_admin")\ndef pay_invoice', "def pay_invoice")]),
]
BENIGN = [
    ("Docstrings and comments", [(P, '"""Volume discount for annual plans."""', '"""Volume discount for annual plans (see FIN-12)."""\n    # thresholds agreed with Finance')]),
    ("Reformat code", [(P, "    subtotal = seats * unit_price", "    subtotal = (seats\n                * unit_price)")]),
    ("Rename module (imports updated)", "RENAME"),
    ("Refactor with same behaviour", [(P, "    discounted = subtotal * (1 - compute_discount(plan, seats, subtotal))\n",
                                       "    rate = compute_discount(plan, seats, subtotal)\n    discounted = subtotal * (1 - rate)\n")]),
    ("Add logging", [(U, "    team.append(email)\n", "    print('invite', email)\n    team.append(email)\n")]),
    ("Test-only change", [("tests/test_pricing.py", "def test_vat():", "def test_vat_rates():")]),
]


def apply(r, edits):
    if edits in ("RENAME", "RENAME_BROKEN"):
        r.git("mv", U, "app/users/members.py")
        if edits == "RENAME":
            r.replace("tests/test_users.py", "from app.users import accounts", "from app.users import members")
        return
    for path, old, new in edits:
        r.replace(path, old, new)


def all_tests(path) -> tuple[bool, int]:
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], cwd=path,
                       capture_output=True, text=True)
    n = sum(int(x.split()[0]) for x in p.stdout.splitlines()[-1:] for x in [x] if x and x.split()[0].isdigit())
    import re
    m = re.findall(r"(\d+) (passed|failed)", p.stdout)
    total = sum(int(a) for a, _ in m) or n
    return p.returncode != 0, total


def file_level_tia(r, rep) -> tuple[bool, int]:
    """Select every test that covers any symbol in a changed file, run them."""
    idx = r.index()
    changed = set(rep.get("changed_files", []))
    sel = sorted(t for t, v in idx.tests.items() if any(k.split("::")[0] in changed for k in v["covers"])
                 or v["file"] in changed)
    if not sel:
        return False, 0
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *sel], cwd=r.path,
                       capture_output=True, text=True)
    return p.returncode != 0, len(sel)


def scenario(base_dir, name, edits):
    tmp = tempfile.mkdtemp(dir=base_dir)
    r = make_repo(os.path.join(tmp, "repo"), demo=True)
    r.init_spec()
    r.commit("spec")
    r.git("checkout", "-qb", "pr")
    apply(r, edits)
    t0 = time.time()
    rep = check(r.path, "main", r.cfg, author="dev")
    sg_time = time.time() - t0
    ci_fail, ci_n = all_tests(r.path)
    tia_fail, tia_n = file_level_tia(r, rep)
    sg_fail = rep["verdict"] == "fail"
    explain = next((f"{f['category']}: expected `{f.get('expected')}`" for f in rep["findings"]
                    if f["category"] in ("violation", "removed")), "") or next(
        (f"impacted test failed: `{f['test']}`" for f in rep["findings"] if f["category"] == "test_failure"), "")
    shutil.rmtree(tmp, ignore_errors=True)
    return {"name": name, "ci": ci_fail, "ci_n": ci_n, "tia": tia_fail, "tia_n": tia_n, "sg": sg_fail,
            "sg_n": len(rep["tests"]["selected"]), "sg_verdict": rep["verdict"], "sg_time": sg_time,
            "explain": explain}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    a = ap.parse_args()
    base = tempfile.mkdtemp()
    reg = [scenario(base, n, e) for n, e in REGRESSIONS]
    ben = [scenario(base, n, e) for n, e in BENIGN]
    yes = lambda b: "✅ caught" if b else "❌ missed"   # noqa: E731
    blk = lambda b: "⛔ blocked" if b else "✅ allowed"  # noqa: E731
    lines = ["# Benchmark: seeded regressions on the demo billing app", "",
             f"{len(REGRESSIONS)} PRs that break an approved business rule, {len(BENIGN)} harmless PRs. "
             "The demo's own test suite (11 tests) is typical: decent coverage, with gaps.", "",
             "## Regressions (should be blocked)", "",
             "| PR | Run all tests (tests run) | File-level test selection | SpecGuard | SpecGuard says |", "|---|---|---|---|---|"]
    for x in reg:
        lines.append(f"| {x['name']} | {yes(x['ci'])} ({x['ci_n']}) | {yes(x['tia'])} ({x['tia_n']}) | "
                     f"{yes(x['sg'])} ({x['sg_n']}) | {x['explain'].replace('|', '/')} |")
    lines += ["", "## Harmless PRs (should pass)", "",
              "| PR | Run all tests | File-level test selection | SpecGuard verdict |", "|---|---|---|---|"]
    for x in ben:
        lines.append(f"| {x['name']} | {blk(x['ci'])} | {blk(x['tia'])} ({x['tia_n']}) | "
                     f"{blk(x['sg'])}: {x['sg_verdict']} ({x['sg_n']}) |")
    rc = lambda k: sum(x[k] for x in reg)   # noqa: E731
    fp = lambda k: sum(x[k] for x in ben)   # noqa: E731
    tests = lambda k: sum(x[k + "_n"] for x in reg + ben)   # noqa: E731
    lines += ["", "## Summary", "", "| | Run all tests | File-level selection | SpecGuard |", "|---|---|---|---|",
              f"| Regressions caught | {rc('ci')}/{len(reg)} | {rc('tia')}/{len(reg)} | **{rc('sg')}/{len(reg)}** |",
              f"| Harmless PRs blocked | {fp('ci')}/{len(ben)} | {fp('tia')}/{len(ben)} | **{fp('sg')}/{len(ben)}** |",
              f"| Test executions | {tests('ci')} | {tests('tia')} | **{tests('sg')}** |",
              f"| Explains *which business rule* broke | no | no | **yes** |", "",
              f"SpecGuard median check time: {sorted(x['sg_time'] for x in reg + ben)[len(reg + ben) // 2]:.2f}s "
              "(includes running the selected tests).", "",
              "Caveat: one small demo app with seeded mutations; this shows the mechanism, it is not a market-wide "
              "accuracy claim. Repeat on design-partner repos before quoting numbers."]
    md = "\n".join(lines) + "\n"
    if a.out:
        with open(a.out, "w") as f:
            f.write(md)
    print(md)
    shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
