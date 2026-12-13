"""Backtest: replaying past PRs, including ones later reverted, against the spec as of their base."""
import json
import os

import pytest

from specguard import cli
from specguard.backtest import BacktestError, backtest, find_reverted, to_markdown
from conftest import make_repo

INV = "app/billing/invoices.py"


def head(r):
    return r.git("rev-parse", "HEAD").strip()


@pytest.fixture
def history(tmp_path):
    """Demo app history with three kinds of reverted PRs and two ordinary ones."""
    r = make_repo(tmp_path / "h", demo=True)
    shas = {}
    # ordinary PR: harmless helper
    r.write("app/billing/fmt.py", "def money(x):\n    return f'${x:.2f}'\n")
    r.commit("Add money formatter (#10)")
    shas["harmless"] = head(r)
    # 1) git revert of a squash-merged PR: refunds opened to members
    r.replace(INV, '@require_role("owner")\ndef refund_invoice', '@require_role("owner", "member")\ndef refund_invoice')
    r.commit("Let members refund (#11)")
    shas["widen"] = head(r)
    r.git("revert", "--no-edit", shas["widen"])
    # 2) GitHub "Revert" button: body names the PR number, not the sha
    r.replace(INV, "    if seats <= 0:\n", "    if False:\n")
    r.commit("Simplify invoice creation (#12)")
    shas["seats"] = head(r)
    r.replace(INV, "    if False:\n", "    if seats <= 0:\n")
    r.commit('Revert "Simplify invoice creation (#12)"\n\nReverts acme/billing#12')
    # 3) merge commit PR; the revert names the branch commit, not the merge
    r.git("checkout", "-qb", "feature")
    r.replace(INV, '@require_role("owner", "billing_admin")', '@require_role("owner", "billing_admin", "member")')
    r.commit("open invoice creation")
    branch_commit = head(r)
    r.git("checkout", "-q", "main")
    r.git("merge", "--no-ff", "-q", "-m", "Merge pull request #13 from dev/feature", "feature")
    shas["merge"] = head(r)
    r.git("revert", "--no-edit", branch_commit)
    # ordinary PR touching docs only: never a candidate
    r.write("README.md", "docs\n")
    r.commit("Docs (#14)")
    return r, shas


def test_finds_all_three_revert_styles(history):
    r, shas = history
    found = {f["sha"]: f for f in find_reverted(r.path)}
    assert set(found) == {shas["widen"], shas["seats"], shas["merge"]}
    assert all(f["reverted_by"] for f in found.values())


def test_reverted_prs_blocked_control_passes(history):
    r, shas = history
    res = backtest(r.path, reverted=10, controls=5)
    rows = {row["sha"]: row for row in res["rows"]}
    for k in ("widen", "seats", "merge"):
        assert rows[shas[k]]["verdict"] == "fail", rows[shas[k]]
        assert rows[shas[k]]["spec_mode"] == "bootstrapped"
    assert rows[shas["widen"]]["reasons"][0]["category"] == "violation"
    assert "owner" in rows[shas["widen"]]["reasons"][0]["expected"]
    ctrl = [row for row in res["rows"] if row["label"] == "control"]
    assert ctrl and all(c["sha"] not in (shas["widen"], shas["seats"], shas["merge"]) for c in ctrl)
    assert rows[shas["harmless"]]["verdict"] in ("pass", "review")
    s = res["summary"]
    assert s["reverted"]["blocked"] == 3 and s["control"]["blocked"] == 0
    md = to_markdown(res, "demo", "https://github.com/acme/billing")
    assert "Later reverted" in md and "3/3 (100%)" in md and "/commit/" in md
    # backtest must leave the repo exactly as it found it
    assert r.git("status", "--porcelain") == ""
    assert "sg-backtest" not in r.git("branch", "--list") and r.git("worktree", "list").count("\n") == 1


def test_uses_committed_spec_when_repo_has_one(tmp_path):
    r = make_repo(tmp_path / "s", demo=True)
    sp = r.init_spec(approve=False)
    from specguard import spec as specmod
    # the team approved only the refund permission; everything else stays proposed
    rid = next(k for k, e in sp["rules"].items() if e["kind"] == "permission" and e["symbol"] == "refund_invoice")
    specmod.approve(sp, [rid], "Owner")
    specmod.save(r.path, sp)
    r.commit("approved spec")
    r.replace(INV, "    if seats <= 0:\n", "    if False:\n")       # not an approved rule -> not blocked
    r.commit("seats (#1)")
    seats = head(r)
    r.replace(INV, '@require_role("owner")\ndef refund_invoice', '@require_role("owner", "member")\ndef refund_invoice')
    r.commit("refunds (#2)")
    widen = head(r)
    res = backtest(r.path, commits=[seats, widen])
    rows = {row["sha"]: row for row in res["rows"]}
    assert rows[widen]["spec_mode"] == "repo spec" and rows[widen]["rules"] == 1
    assert rows[widen]["verdict"] == "fail" and rows[seats]["verdict"] != "fail"


def test_errors_and_shallow_clones(tmp_path, history):
    r, _ = history
    with pytest.raises(BacktestError):
        backtest(r.path, commits=["no-such-ref"])
    shallow = tmp_path / "shallow"
    os.system(f"git clone -q --depth 1 file://{r.path} {shallow}")
    with pytest.raises(BacktestError, match="shallow"):
        backtest(str(shallow))


def test_cli_backtest(history, tmp_path, capsys):
    r, shas = history
    out = tmp_path / "bt.json"
    cli.main(["-C", r.path, "backtest", "--format", "json", "--out", str(out), "--controls", "1"])
    data = json.loads(out.read_text())
    assert data["summary"]["reverted"]["blocked"] == 3
    cli.main(["-C", r.path, "backtest", "--commit", shas["widen"]])
    assert "Given" in capsys.readouterr().out
