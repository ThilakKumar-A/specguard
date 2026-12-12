"""Jira issue -> feature mapping, context packs, LLM plan handling and plan conformance."""
import json

import pytest

from specguard import spec as specmod
from specguard import triage as tr
from specguard.llm import extract_json
from specguard.planverify import verify_plan


@pytest.fixture
def ready(demo):
    return demo, demo.index(), specmod.load(demo.path)


def issue(summary, description="", **kw):
    return tr.issue_from_json({"key": "BILL-1", "fields": {"summary": summary, "description": description, **kw}})


def test_stack_trace_pins_feature_and_symbol(ready):
    r, idx, sp = ready
    trace = ('Traceback (most recent call last):\n  File "/srv/app/billing/invoices.py", line 40, in refund_invoice\n'
             '    raise HTTPError(400, "refund exceeds remaining balance")')
    t = tr.triage(idx, sp, issue("Customer cannot get refund", trace))
    assert t["status"] == "matched" and t["features"] == ["invoice"]
    assert t["symbols"][0] == "app/billing/invoices.py::refund_invoice"


def test_endpoint_mention_maps_to_route(ready):
    r, idx, sp = ready
    t = tr.triage(idx, sp, issue("500 on POST /users/invite for big teams", "Steps: invite 6th member"))
    assert t["features"] == ["user"]
    assert any("endpoint" in x for x in t["candidates"][0]["reasons"])


def test_keywords_alone(ready):
    r, idx, sp = ready
    t = tr.triage(idx, sp, issue("Enterprise discount not applied", "Annual enterprise customers should get the volume discount"))
    assert t["features"][0] == "pricing"


def test_no_match_and_missing_description_ask_questions(ready):
    r, idx, sp = ready
    t = tr.triage(idx, sp, issue("It is slow", ""))
    assert t["status"] == "no_match" and len(t["questions"]) == 2 and t["features"] == []


def test_jira_adf_webhook_payload_and_components():
    adf = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Refund fails"}]}]}
    payload = {"webhookEvent": "jira:issue_created", "issue": {"key": "BILL-9", "fields": {
        "summary": "Refund", "description": adf, "labels": ["billing"], "components": [{"name": "Invoices"}],
        "issuetype": {"name": "Bug"}, "comment": {"comments": [{"body": "also on staging"}]}}}}
    i = tr.issue_from_json(payload)
    assert i["key"] == "BILL-9" and "Refund fails" in i["description"] and i["components"] == ["Invoices"]
    assert i["comments"] == ["also on staging"] and i["type"] == "Bug"


def test_context_pack_only_approved_rules_redacted_and_budgeted(ready):
    r, idx, sp = ready
    rid = specmod.select(sp, feature="invoice")[0]
    sp["rules"][rid]["status"] = "proposed"
    r.replace("app/billing/invoices.py", "DB = {}", 'DB = {}\nAPI_TOKEN = "sk-live_abcdefghijklmnopqrstuvwxyz123"')
    idx = r.index()
    t = tr.triage(idx, sp, issue("refund broken on /invoices/1/refund", "password = 'hunter22' in logs"))
    pack = tr.context_pack(idx, sp, t)
    ids = {x["id"] for x in pack["approved_rules"]}
    assert rid not in ids and pack["unreviewed_rules_excluded"] == 1
    blob = json.dumps(pack)
    assert "hunter22" not in blob and pack["redactions"] >= 1
    small = tr.context_pack(idx, sp, t, budget_chars=200)
    assert small["chars"] <= 200 and small["skipped_for_budget"]


def test_redact_common_secrets():
    text = ("key AKIAABCDEFGHIJKLMNOP ghp_" + "a" * 36 + " postgres://u:pw@db/x "
            "-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY----- token: 'abcd1234'")
    out, n = tr.redact(text)
    assert n == 5 and "AKIA" not in out and "pw@" not in out and "abc\n" not in out and "abcd1234" not in out


def test_validate_plan_drops_hallucinations(ready):
    r, idx, sp = ready
    real = specmod.select(sp, feature="invoice")[0]
    plan, warn = tr.validate_plan({"classification": "bug", "files": ["app/billing/invoices.py", "app/ghost.py"],
                                   "symbols": ["refund_invoice", "made_up"], "violated_rules": [real, "R-nope"],
                                   "steps": "one step"}, idx, sp)
    assert plan["files"] == ["app/billing/invoices.py"] and plan["symbols"] == ["refund_invoice"]
    assert plan["violated_rules"] == [real] and plan["steps"] == ["one step"] and len(warn) == 3
    plan, warn = tr.validate_plan({"classification": "yolo"}, idx, sp)
    assert plan["classification"] == "needs_info"
    with pytest.raises(ValueError):
        tr.validate_plan(["not", "a", "dict"], idx, sp)


def test_extract_json_from_messy_model_output():
    assert extract_json('Sure!\n```json\n{"a": "}{", "b": [1]}\n```') == {"a": "}{", "b": [1]}
    assert extract_json('prefix {"x": {"y": "\\"q"}} suffix') == {"x": {"y": '"q'}}
    with pytest.raises(ValueError):
        extract_json("no json here")
    with pytest.raises(ValueError):
        extract_json('{"a": 1')


def test_plan_conformance(ready):
    r, idx, sp = ready
    plan = {"files": ["app/billing/invoices.py"], "symbols": ["refund_invoice"], "rules_to_change": []}
    r.replace("app/billing/invoices.py", "    inv.refunded += amount\n", "    inv.refunded += amount\n    inv.note = 'r'\n")
    r.write("tests/test_refund_note.py", "def test_note():\n    assert True\n")
    res = verify_plan(r.path, "main", plan, r.cfg, run=False)
    assert res["verdict"] == "pass", res
    r.replace("app/billing/pricing.py", "MAX_DISCOUNT = 0.30", "MAX_DISCOUNT = 0.35")
    res = verify_plan(r.path, "main", plan, r.cfg, run=False)
    assert res["verdict"] == "fail" and res["out_of_scope_files"] == ["app/billing/pricing.py"]
    assert res["unplanned_rule_changes"]


def test_plan_allows_listed_rule_change(ready):
    r, idx, sp = ready
    rid = next(k for k, e in sp["rules"].items() if e["observed"].startswith("MAX_DISCOUNT"))
    r.replace("app/billing/pricing.py", "MAX_DISCOUNT = 0.30", "MAX_DISCOUNT = 0.35")
    s2 = specmod.load(r.path)
    specmod.merge_scan(s2, r.index())
    specmod.approve(s2, [rid], "Finance")
    specmod.save(r.path, s2)
    res = verify_plan(r.path, "main", {"files": ["app/billing/pricing.py"], "symbols": ["MAX_DISCOUNT"],
                                       "rules_to_change": [rid]}, r.cfg, run=False)
    assert res["verdict"] == "pass", res
