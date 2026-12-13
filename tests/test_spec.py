"""Spec lifecycle: approved behaviour is never silently updated."""
import json
import os

import pytest

from specguard import spec as specmod
from conftest import make_repo

SRC = "LIMIT = 5\n\ndef add(team, x):\n    if len(team) >= LIMIT:\n        raise ValueError('full')\n    team.append(x)\n"


def ids_by_kind(sp, kind):
    return [rid for rid, e in sp["rules"].items() if e["kind"] == kind]


def test_new_rules_start_proposed_and_only_approval_makes_truth(tmp_path):
    r = make_repo(tmp_path / "r", {"team.py": SRC})
    sp = r.init_spec(approve=False)
    assert {e["status"] for e in sp["rules"].values()} == {"proposed"}
    rid = ids_by_kind(sp, "constant")[0]
    specmod.approve(sp, [rid], "Ana", "abc")
    e = sp["rules"][rid]
    assert e["status"] == "approved" and e["expected"] == "LIMIT = 5" and e["approved_by"] == "Ana"
    assert e["approved_commit"] == "abc" and e["history"][-1]["action"] == "approved"


def test_drift_goes_to_needs_review_then_restores_on_revert(tmp_path):
    r = make_repo(tmp_path / "r", {"team.py": SRC})
    sp = r.init_spec()
    r.replace("team.py", "LIMIT = 5", "LIMIT = 50")
    ch = specmod.merge_scan(sp, r.index())
    rid = ids_by_kind(sp, "constant")[0]
    assert ch["drifted"] == 1 and sp["rules"][rid]["status"] == "needs_review"
    assert sp["rules"][rid]["expected"] == "LIMIT = 5", "approved expectation kept"
    assert sp["rules"][rid]["observed"] == "LIMIT = 50"
    r.replace("team.py", "LIMIT = 50", "LIMIT = 5")
    ch = specmod.merge_scan(sp, r.index())
    assert ch["restored"] == 1 and sp["rules"][rid]["status"] == "approved"


def test_reapproving_drift_records_new_expectation(tmp_path):
    r = make_repo(tmp_path / "r", {"team.py": SRC})
    sp = r.init_spec()
    r.replace("team.py", "LIMIT = 5", "LIMIT = 8")
    specmod.merge_scan(sp, r.index())
    rid = ids_by_kind(sp, "constant")[0]
    specmod.approve(sp, [rid], "Ana")
    assert sp["rules"][rid]["expected"] == "LIMIT = 8"


def test_anchor_removed_marks_missing_and_proposed_rules_are_dropped(tmp_path):
    r = make_repo(tmp_path / "r", {"team.py": SRC, "other.py": "X_MAX = 1\n"})
    sp = r.init_spec(approve=False)
    specmod.approve(sp, ids_by_kind(sp, "guard"), "Ana")
    r.write("team.py", "def add(team, x):\n    team.append(x)\n")
    specmod.merge_scan(sp, r.index())
    statuses = {e["kind"]: e["status"] for e in sp["rules"].values()}
    assert statuses.get("guard") == "missing"
    assert "constant" not in {e["kind"] for e in sp["rules"].values() if e["file"] == "team.py"}
    gid = ids_by_kind(sp, "guard")[0]
    assert specmod.approve(sp, [gid], "Ana") == [], "cannot approve a rule whose code is gone"
    assert specmod.remove_missing(sp, [gid], "Ana") == [gid] and gid not in sp["rules"]


def test_edit_and_known_bug(tmp_path):
    r = make_repo(tmp_path / "r", {"team.py": SRC})
    sp = r.init_spec(approve=False)
    rid = ids_by_kind(sp, "constant")[0]
    specmod.edit(sp, rid, "PM", "Teams on the starter plan have at most 3 members", known_bug=True)
    e = sp["rules"][rid]
    assert e["status"] == "approved" and e["known_bug"] and e["expected"].startswith("Teams")
    assert "known bug" in specmod.to_markdown(sp)


def test_reject(tmp_path):
    r = make_repo(tmp_path / "r", {"team.py": SRC})
    sp = r.init_spec(approve=False)
    rid = ids_by_kind(sp, "constant")[0]
    specmod.reject(sp, [rid], "Ana", "config, not behaviour")
    specmod.merge_scan(sp, r.index())
    assert sp["rules"][rid]["status"] == "rejected", "rescans do not resurrect rejected rules"


def test_spec_file_is_deterministic_and_atomic(tmp_path):
    r = make_repo(tmp_path / "r", {"team.py": SRC})
    r.init_spec()
    a = r.read(".specguard/spec.json")
    sp = specmod.load(r.path)
    specmod.merge_scan(sp, r.index())
    specmod.save(r.path, sp)
    assert r.read(".specguard/spec.json") == a, "rescan without changes must not create diff noise"


def test_corrupt_or_future_spec_is_a_clear_error(tmp_path):
    with pytest.raises(ValueError, match="merge conflict"):
        specmod.parse("<<<<<<< HEAD\n{}", "spec")
    with pytest.raises(ValueError, match="newer"):
        specmod.parse(json.dumps({"schema": 99, "rules": {}}))
    with pytest.raises(ValueError, match="structure"):
        specmod.parse("[]")


def test_stats_and_select(tmp_path):
    r = make_repo(tmp_path / "r", demo=True)
    sp = r.init_spec(approve=False)
    specmod.approve(sp, specmod.select(sp, feature="pricing"), "Fin")
    st = specmod.stats(sp)
    assert st["by_feature"]["pricing"]["approved"] == st["by_feature"]["pricing"]["total"] > 0
    assert 0 < st["review_progress"] < 100


def test_moved_rule_keeps_its_approval_on_rescan(tmp_path):
    # the guard moves to another module (and so another feature): same code, so the approval follows it
    r = make_repo(tmp_path / "r", {"app/teams.py": SRC})
    sp = r.init_spec(reviewer="Ana")
    before = {(e["kind"], e["observed"]) for e in sp["rules"].values() if e["status"] == "approved"}
    os.remove(os.path.join(r.path, "app/teams.py"))
    r.write("app/seats.py", SRC)
    changes = specmod.merge_scan(sp, r.index())
    after = {(e["kind"], e["observed"]) for e in sp["rules"].values() if e["status"] == "approved"}
    assert changes["rekeyed"] == len(before) and changes["missing"] == 0
    assert after == before
    assert all(e["approved_by"] == "Ana" and e["history"][-1]["action"] == "rekeyed"
               for e in sp["rules"].values())


def test_changed_and_moved_rule_is_not_rekeyed(tmp_path):
    r = make_repo(tmp_path / "r", {"app/teams.py": SRC})
    sp = r.init_spec()
    os.remove(os.path.join(r.path, "app/teams.py"))
    r.write("app/seats.py", SRC.replace("LIMIT = 5", "LIMIT = 50"))
    specmod.merge_scan(sp, r.index())
    assert any(e["status"] == "missing" and e["kind"] == "constant" for e in sp["rules"].values())
    assert any(e["status"] == "proposed" and e["observed"] == "LIMIT = 50" for e in sp["rules"].values())
