"""PR guard scenarios on the demo billing app (approved spec on main, PR branch checked out)."""
import json
import os

import pytest

from specguard import spec as specmod
from specguard.gitutil import GitError
from specguard.guard import check, to_markdown
from conftest import make_repo

PRICING = "app/billing/pricing.py"
INVOICES = "app/billing/invoices.py"
USERS = "app/users/accounts.py"


def run(r, run_tests=True, author=None):
    rep = check(r.path, "main", r.cfg, author=author, run=run_tests)
    to_markdown(rep)            # rendering must never crash
    json.dumps(rep, default=list)
    return rep


def cats(rep):
    return {f["category"] for f in rep["findings"]}


def by_cat(rep, cat):
    return [f for f in rep["findings"] if f["category"] == cat]


def test_no_change_passes_and_runs_no_tests(demo):
    rep = run(demo)
    assert rep["verdict"] == "pass" and not rep["findings"] and rep["tests"]["selected"] == []


def test_formatting_comment_docstring_only_change_is_ignored(demo):
    demo.replace(PRICING, "def compute_discount(plan, seats, total):\n    \"\"\"Volume discount for annual plans.\"\"\"",
                 "def compute_discount(plan,   seats, total):  # reviewed\n    \"\"\"Volume discount (annual).\"\"\"\n")
    rep = run(demo)
    assert rep["verdict"] == "pass" and not rep["findings"] and not rep["blind_spots"]
    assert rep["cosmetic_files"] == [PRICING]
    assert "formatting/comment-only" in to_markdown(rep)


def test_constant_change_is_a_violation_and_flags_rules_using_it(demo):
    demo.replace(PRICING, "ENTERPRISE_THRESHOLD = 10_000", "ENTERPRISE_THRESHOLD = 20_000")
    rep = run(demo)
    assert rep["verdict"] == "fail"
    (v,) = by_cat(rep, "violation")
    assert v["expected"] == "ENTERPRISE_THRESHOLD = 10000" and v["observed"] == "ENTERPRISE_THRESHOLD = 20000"
    risky = [f["expected"] for f in by_cat(rep, "at_risk")]
    assert any("ENTERPRISE_THRESHOLD" in x for x in risky)
    assert not any("seats >= 50" in x for x in risky), "rules not using the constant stay quiet"
    assert v["tests"], "tests exercising the constant's readers are selected"


def test_weakened_guard_is_reported_as_changed_not_removed_plus_new(demo):
    demo.replace(INVOICES, "if amount > inv.amount - inv.refunded:", "if amount > inv.amount:")
    rep = run(demo)
    (v,) = by_cat(rep, "violation")
    assert "inv.refunded" in v["expected"] and "inv.refunded" not in v["observed"]
    assert not by_cat(rep, "removed") and not rep["new_behaviors"]


def test_deleted_guard_is_removed(demo):
    demo.replace(INVOICES, "    if seats <= 0:\n        raise HTTPError(400, \"seats must be positive\")\n", "")
    rep = run(demo)
    assert rep["verdict"] == "fail"
    (f,) = by_cat(rep, "removed")
    assert "seats <= 0" in f["expected"]
    assert f["tests"], "tests touching create_invoice are selected"


def test_widened_permission_is_a_violation(demo):
    demo.replace(INVOICES, '@require_role("owner")\ndef refund_invoice', '@require_role("owner", "member")\ndef refund_invoice')
    rep = run(demo)
    (v,) = by_cat(rep, "violation")
    assert v["kind"] == "permission" and "member" in v["observed"]


def test_new_guard_needs_spec_review_but_does_not_fail(demo):
    demo.replace(USERS, '    if "@" not in email:', '    if email.endswith("@competitor.com"):\n'
                 '        raise HTTPError(403, "blocked")\n    if "@" not in email:')
    rep = run(demo)
    assert rep["verdict"] == "review"
    assert [n["statement"] for n in rep["new_behaviors"]][0].startswith("Rejects when `email.endswith")
    assert not by_cat(rep, "violation")


def test_impact_based_test_selection(demo):
    demo.replace(USERS, '    if "@" not in email:', '    email = email.strip()\n    if "@" not in email:')
    rep = run(demo)
    sel = rep["tests"]["selected"]
    assert sel and all(t.startswith("tests/test_users.py") for t in sel)
    assert rep["tests"]["total"] > len(sel)
    assert all(v == "passed" for v in rep["tests"]["results"].values())


def test_failing_impacted_test_blocks_and_marks_rule(demo):
    demo.replace(PRICING, "        discount = 0.10", "        discount = 0.12")
    rep = run(demo)
    assert "test_failure" in cats(rep) and rep["verdict"] == "fail"
    failing = [t["test"] for t in by_cat(rep, "test_failure")]
    assert "tests/test_pricing.py::test_volume_discount" in failing


def test_indirect_impact_through_callers(demo):
    demo.replace(PRICING, "    return round(total * (1 + rate), 2)", "    return round(total * (1 + rate), 3)")
    rep = run(demo, run_tests=False)
    risky = by_cat(rep, "at_risk")
    assert risky and all(f["distance"] >= 1 for f in risky)
    assert {f["feature"] for f in risky} >= {"invoice"}


def test_untested_rule_is_called_out(tmp_path):
    r = make_repo(tmp_path / "r", {"svc/limits.py": "def check(n):\n    if n > 10:\n        raise ValueError('big')\n    return n\n"})
    r.init_spec()
    r.commit()
    r.git("checkout", "-qb", "pr")
    r.replace("svc/limits.py", "    return n\n", "    n = int(n)\n    return n\n")
    rep = run(r)
    (f,) = by_cat(rep, "at_risk")
    assert f["test_status"] == "untested" and "no test covers this" in to_markdown(rep)


def test_intentional_change_approved_by_spec_owner_passes(demo):
    demo.replace(PRICING, "ENTERPRISE_THRESHOLD = 10_000", "ENTERPRISE_THRESHOLD = 20_000")
    sp = specmod.load(demo.path)
    specmod.merge_scan(sp, demo.index())
    rid = specmod.select(sp, status="needs_review")
    specmod.approve(sp, rid, "Finance Lead")
    specmod.save(demo.path, sp)
    rep = run(demo, author="dev-bob")
    assert not by_cat(rep, "violation")
    (i,) = by_cat(rep, "intentional_change")
    assert i["changed_by"] == "Finance Lead"
    assert rep["verdict"] != "fail"


def test_self_approval_is_blocked(demo):
    demo.replace(PRICING, "MAX_DISCOUNT = 0.30", "MAX_DISCOUNT = 0.50")
    sp = specmod.load(demo.path)
    specmod.merge_scan(sp, demo.index())
    specmod.approve(sp, specmod.select(sp, status="needs_review"), "dev-bob")
    specmod.save(demo.path, sp)
    rep = run(demo, author="dev-bob", run_tests=False)
    assert "self_approval" in cats(rep) and rep["verdict"] == "fail"


def test_self_approval_allowed_when_configured(demo):
    cfg = json.loads(demo.read(".specguard/config.json"))
    cfg["require_independent_approval"] = False
    demo.write(".specguard/config.json", json.dumps(cfg))
    demo.commit("solo team config")
    demo.replace(PRICING, "MAX_DISCOUNT = 0.30", "MAX_DISCOUNT = 0.50")
    sp = specmod.load(demo.path)
    specmod.merge_scan(sp, demo.index())
    specmod.approve(sp, specmod.select(sp, status="needs_review"), "dev-bob")
    specmod.save(demo.path, sp)
    assert run(demo, author="dev-bob", run_tests=False)["verdict"] != "fail"


def test_deleting_an_approved_rule_from_the_spec_is_tampering(demo):
    sp = specmod.load(demo.path)
    rid = specmod.select(sp, feature="pricing")[0]
    del sp["rules"][rid]
    specmod.save(demo.path, sp)
    rep = run(demo, run_tests=False)
    assert "spec_tampered" in cats(rep) and rep["verdict"] == "fail"


def test_hand_editing_expected_text_is_tampering(demo):
    sp = specmod.load(demo.path)
    rid = specmod.select(sp, feature="pricing")[0]
    sp["rules"][rid]["expected"] = "anything goes"
    specmod.save(demo.path, sp)
    assert "spec_tampered" in cats(run(demo, run_tests=False))


def test_invalid_head_spec_blocks(demo):
    demo.write(".specguard/spec.json", "<<<<<<< HEAD\n")
    rep = run(demo, run_tests=False)
    assert "spec_invalid" in cats(rep) and rep["verdict"] == "fail"


def test_file_rename_is_not_a_change(demo):
    demo.git("mv", USERS, "app/users/members.py")
    rep = run(demo, run_tests=False)
    assert not rep["findings"] and not rep["new_behaviors"]


def test_symbol_moved_to_another_file(demo):
    src = demo.read(PRICING)
    start = src.index("def apply_tax")
    end = src.index("def price_invoice")
    func = src[start:end]
    demo.write(PRICING, src[:start] + "from app.billing.tax import apply_tax\n\n\n" + src[end:])
    demo.write("app/billing/tax.py", "from app.billing.pricing import EU_VAT\n\n\n" + func)
    rep = run(demo, run_tests=False)
    assert not by_cat(rep, "removed") and not by_cat(rep, "violation")


def test_deleted_file_reports_removed_rules(demo):
    os.remove(os.path.join(demo.path, USERS))
    rep = run(demo, run_tests=False)
    removed = by_cat(rep, "removed")
    assert len(removed) >= 3 and all(f["file"] == USERS for f in removed)


def test_untracked_new_file_is_seen(demo):
    demo.write("app/billing/coupons.py", "def redeem(code):\n    if code == 'FREE100':\n        raise ValueError('expired')\n")
    rep = run(demo, run_tests=False)
    assert rep["new_behaviors"] and rep["blind_spots"]


def test_blind_spot_for_code_without_spec(demo):
    demo.replace("app/web.py", "        self.prefix = prefix", "        self.prefix = prefix.rstrip('/')")
    rep = run(demo, run_tests=False)
    assert any(b["symbol"] == "Router.__init__" for b in rep["blind_spots"])


def test_no_baseline_spec_warns_instead_of_crashing(tmp_path):
    r = make_repo(tmp_path / "r", {"a.py": "def f(x):\n    if x < 0:\n        raise ValueError('neg')\n"})
    r.git("checkout", "-qb", "pr")
    r.replace("a.py", "x < 0", "x <= 0")
    rep = run(r, run_tests=False)
    assert rep["warnings"] and rep["verdict"] in ("pass", "review")


def test_unknown_base_and_non_git(tmp_path, demo):
    with pytest.raises(GitError, match="fetch-depth"):
        check(demo.path, "origin/nope", demo.cfg)
    os.makedirs(tmp_path / "plain")
    with pytest.raises(SystemExit, match="not a git"):
        check(str(tmp_path / "plain"), "main", demo.cfg)


def test_test_files_changes_are_not_behaviour_changes(demo):
    demo.replace("tests/test_pricing.py", "def test_vat():", "def test_vat_rates():")
    rep = run(demo)
    assert not rep["findings"] and not rep["blind_spots"]
    assert rep["tests"]["selected"] and all(t.startswith("tests/test_pricing.py") for t in rep["tests"]["selected"])


def test_rename_that_breaks_imports_is_caught_by_rerunning_its_tests(demo):
    demo.git("mv", USERS, "app/users/members.py")
    rep = run(demo)
    assert not by_cat(rep, "violation") and not by_cat(rep, "removed")
    assert rep["tests"]["selected"] and "test_failure" in cats(rep) and rep["verdict"] == "fail"


def test_javascript_repo_end_to_end(tmp_path):
    src = ("const MAX_UPLOAD_MB = 25;\n"
           "router.post('/files', requireRole('editor'), (req, res) => {\n"
           "  if (req.file.size > MAX_UPLOAD_MB * 1e6) { return res.status(413).end() }\n"
           "  res.json({ ok: true })\n});\n")
    r = make_repo(tmp_path / "js", {"src/routes/files.js": src,
                                    "src/routes/files.test.js": "test('upload', () => request(app).post('/files'))\n"})
    r.init_spec()
    r.commit()
    r.git("checkout", "-qb", "pr")
    r.replace("src/routes/files.js", "requireRole('editor')", "requireRole('viewer')")
    r.replace("src/routes/files.js", "  res.json", "  // log\n  res.json")
    rep = run(r)
    (v,) = by_cat(rep, "violation")
    assert v["kind"] == "permission" and "viewer" in v["observed"] and v["feature"] == "file"
    assert rep["tests"]["selected"] == ["src/routes/files.test.js::upload"]
    assert rep["tests"]["results"] == {"src/routes/files.test.js::upload": "not_run"}


def test_touched_rule_with_passing_tests_passes(demo):
    # refactor inside a guarded function: rule intact, its linked tests pass -> verified, no human needed
    demo.replace(USERS, '    team.append(email)\n    return {"invited": email, "seats_used": len(team)}',
                 '    team.append(email)\n    used = len(team)\n    return {"invited": email, "seats_used": used}')
    rep = run(demo)
    risky = by_cat(rep, "at_risk")
    assert risky and all(f["test_status"] == "passing" for f in risky)
    assert rep["verdict"] == "pass"
    assert "verified by their tests" in to_markdown(rep)


def test_field_contract_equivalence():
    from specguard.guard import same_field_contract as same
    assert same("M.id: int = 0", "M.id_: int = Field(0, alias='id')")            # wire name kept via alias
    assert same("M.n: int = Schema(5, ge=1)", "M.n: int = Field(5, ge=1)")      # pydantic Schema -> Field
    assert not same("M.at: datetime", "M.at: Optional[datetime]")               # now nullable: real change
    assert not same("M.n: int = Field(5, ge=1)", "M.n: int = Field(5, ge=0)")   # constraint relaxed
    assert not same("M.a: int", "M.b: int")                                     # wire name changed


def test_junit_parametrized_cases_roll_up(tmp_path):
    from specguard.guard import _parse_junit
    x = tmp_path / "j.xml"
    x.write_text('<testsuite><testcase classname="tests.test_a" name="test_p[1]"/>'
                 '<testcase classname="tests.test_a" name="test_p[2]"><failure/></testcase>'
                 '<testcase classname="tests.test_a" name="test_q[x]"/></testsuite>')
    r = _parse_junit(str(x))
    assert r[("tests.test_a", "test_p")] == "failed" and r[("tests.test_a", "test_q")] == "passed"
