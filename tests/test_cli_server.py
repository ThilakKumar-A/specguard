"""CLI end-to-end, LLM fallback paths and the review server's safety checks."""
import json
import os
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from specguard import cli, spec as specmod
from specguard.serve import make_handler
from conftest import make_repo


def sg(r, *args):
    try:
        cli.main(["-C", r.path, *args])
        return 0
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1


def test_cli_end_to_end(tmp_path, capsys):
    r = make_repo(tmp_path / "r", demo=True)
    assert sg(r, "init") == 0
    assert os.path.exists(os.path.join(r.path, ".github/workflows/specguard.yml"))
    assert sg(r, "approve", "--all", "--reviewer", "Owner") == 0
    r.commit("spec")
    r.git("checkout", "-qb", "pr")
    assert sg(r, "check", "--base", "main") == 0
    r.replace("app/billing/pricing.py", "MAX_DISCOUNT = 0.30", "MAX_DISCOUNT = 0.9")
    assert sg(r, "check", "--base", "main", "--no-tests", "--out", os.path.join(r.path, "rep.md")) == 1
    assert "MAX_DISCOUNT = 0.3" in r.read("rep.md")
    assert sg(r, "check", "--base", "main", "--no-tests", "--format", "json") == 1
    capsys.readouterr()
    assert sg(r, "scan") == 0
    assert '"drifted": 1' in capsys.readouterr().out
    assert sg(r, "status", "--status", "needs_review") == 0
    assert "MAX_DISCOUNT" in capsys.readouterr().out
    assert sg(r, "export", "--out", os.path.join(r.path, "SPEC.md")) == 0 and "## pricing" in r.read("SPEC.md")
    assert sg(r, "graph") == 0
    assert sg(r, "approve", "--rule", "R-doesnotexist", "--reviewer", "x") != 0
    assert sg(r, "approve") != 0   # nothing selected


def test_cli_requires_attributable_reviewer(tmp_path, monkeypatch):
    r = make_repo(tmp_path / "r", {"a.py": "X_MAX = 1\n"})
    sg(r, "init", "--no-workflow")
    monkeypatch.setattr(cli.gitutil, "config_value", lambda *a: "")
    monkeypatch.delenv("SPECGUARD_REVIEWER", raising=False)
    assert sg(r, "approve", "--all") != 0


class FakeClaude:
    def __init__(self, *a, **k):
        pass

    def complete(self, system, prompt):
        assert "approved_rules" in prompt
        return ('Here is the plan:\n{"classification": "bug", "root_cause": "refund check ignores prior refunds",'
                ' "confidence": "high", "files": ["app/billing/invoices.py", "nope.py"], "symbols": ["refund_invoice"],'
                ' "violated_rules": [], "rules_to_change": [], "steps": ["fix"], "tests_to_add": [], "risks": [],'
                ' "questions": []}')


def _issue_file(r):
    path = os.path.join(r.path, "issue.json")
    with open(path, "w") as f:
        json.dump({"key": "BILL-7", "fields": {"summary": "Refund allowed twice on POST /invoices/3/refund",
                                                "description": "Customer refunded more than paid"}}, f)
    return path


def test_triage_with_claude_validates_plan(tmp_path, monkeypatch, capsys):
    r = make_repo(tmp_path / "r", demo=True)
    sg(r, "init", "--no-workflow")
    sg(r, "approve", "--all", "--reviewer", "O")
    import specguard.llm as llm
    monkeypatch.setattr(llm, "ClaudeClient", FakeClaude)
    capsys.readouterr()
    assert sg(r, "triage", "--issue", _issue_file(r), "--llm", "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["plan"]["source"] == "claude" and out["plan"]["files"] == ["app/billing/invoices.py"]
    assert any("nope.py" in w for w in out["warnings"])
    assert out["triage"]["features"] == ["invoice"]
    saved = json.loads(r.read(".specguard/plans/BILL-7.json"))
    assert saved["approved"] is False


def test_triage_falls_back_offline(tmp_path, monkeypatch, capsys):
    r = make_repo(tmp_path / "r", demo=True)
    sg(r, "init", "--no-workflow")
    import specguard.llm as llm

    class Down:
        def __init__(self, *a, **k):
            raise llm.LLMUnavailable("no credentials")
    monkeypatch.setattr(llm, "ClaudeClient", Down)
    capsys.readouterr()
    assert sg(r, "triage", "--issue", _issue_file(r), "--llm", "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["plan"]["source"] == "heuristic" and out["warnings"]


def test_verify_plan_requires_human_approval(tmp_path):
    r = make_repo(tmp_path / "r", demo=True)
    sg(r, "init", "--no-workflow")
    p = os.path.join(r.path, "plan.json")
    with open(p, "w") as f:
        json.dump({"files": [], "approved": False}, f)
    assert sg(r, "verify-plan", "--plan", p, "--base", "main") != 0


@pytest.fixture
def server(tmp_path):
    r = make_repo(tmp_path / "r", demo=True)
    sg(r, "init", "--no-workflow")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(r.path, "Ana"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield r, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def req(url, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    rq = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(rq) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_review_server_flow_and_protections(server):
    r, base = server
    code, html = req(base + "/")
    assert code == 200 and "SpecGuard" in html
    code, body = req(base + "/api/spec")
    data = json.loads(body)
    assert data["stats"]["total"] > 0 and data["reviewer"] == "Ana"
    # CSRF: no custom header
    assert req(base + "/api/action", {"action": "approve", "feature": "pricing", "reviewer": "Ana"})[0] == 403
    # DNS rebinding: wrong Host
    assert req(base + "/api/spec", headers={"Host": "evil.example"})[0] == 403
    h = {"X-SpecGuard": "1"}
    assert req(base + "/api/action", {"action": "approve", "feature": "pricing"}, h)[0] == 400   # reviewer required
    assert req(base + "/api/action", {"action": "nuke", "reviewer": "Ana"}, h)[0] == 400
    code, body = req(base + "/api/action", {"action": "approve", "feature": "pricing", "status": "proposed",
                                            "reviewer": "Ana"}, h)
    assert code == 200 and len(json.loads(body)["updated"]) == 5
    rid = specmod.select(specmod.load(r.path), feature="user")[0]
    code, _ = req(base + "/api/action", {"action": "edit", "ids": [rid], "expected": "Only owners invite",
                                         "known_bug": True, "reviewer": "Ana"}, h)
    assert code == 200
    e = specmod.load(r.path)["rules"][rid]
    assert e["expected"] == "Only owners invite" and e["known_bug"] and e["approved_by"] == "Ana"


def test_bulk_approve_does_not_overturn_rejection(tmp_path):
    r = make_repo(tmp_path / "r", demo=True)
    assert sg(r, "init", "--no-workflow") == 0
    assert sg(r, "reject", "--feature", "pricing", "--reviewer", "Owner") == 0
    assert sg(r, "approve", "--all", "--reviewer", "Owner") == 0
    sp = specmod.load(r.path)
    pricing = [e for e in sp["rules"].values() if e["feature"] == "pricing"]
    assert pricing and all(e["status"] == "rejected" for e in pricing)
    rid = sorted(rid for rid, e in sp["rules"].items() if e["feature"] == "pricing")[0]
    assert sg(r, "approve", "--rule", rid, "--reviewer", "Owner") == 0       # explicit id still works
    assert specmod.load(r.path)["rules"][rid]["status"] == "approved"
