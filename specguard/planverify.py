"""Check an implemented diff against the human-approved fix plan (scope control for AI-written fixes)."""
from __future__ import annotations

from .guard import check


def verify_plan(repo: str, base: str, plan: dict, cfg: dict, run: bool = True) -> dict:
    rep = check(repo, base, cfg, run=run)
    planned_files = set(plan.get("files") or [])
    planned_syms = set(plan.get("symbols") or [])
    allowed_rules = set(plan.get("rules_to_change") or [])
    changed = set(rep.get("changed_files", []))
    touched_syms = {k.split("::", 1)[1] for k in rep["symbols"]["modified"] + rep["symbols"]["added"]
                    + rep["symbols"]["removed"]}
    tests_ok = {f for f in changed if "test" in f.lower()}       # adding tests is always in scope
    out_of_scope_files = sorted(changed - planned_files - tests_ok - set(rep.get("cosmetic_files", [])))
    out_of_scope_syms = sorted(s for s in touched_syms - planned_syms
                               if not any(s.startswith(p + ".") for p in planned_syms)
                               and not s.lower().startswith("test"))
    unplanned_rule_changes = sorted(
        f["rule_id"] for f in rep["findings"]
        if f["category"] in ("violation", "removed", "intentional_change") and f["rule_id"] not in allowed_rules)
    planned_but_unchanged = sorted(planned_files - changed)
    blocking = bool(out_of_scope_files or unplanned_rule_changes or rep["verdict"] == "fail")
    return {"verdict": "fail" if blocking else "pass", "out_of_scope_files": out_of_scope_files,
            "out_of_scope_symbols": out_of_scope_syms, "unplanned_rule_changes": unplanned_rule_changes,
            "planned_but_unchanged": planned_but_unchanged, "guard": rep}


def to_markdown(res: dict) -> str:
    icon = "✅" if res["verdict"] == "pass" else "❌"
    lines = [f"{icon} **Plan conformance: {res['verdict']}**", ""]
    if res["out_of_scope_files"]:
        lines.append("- Files changed outside the approved plan: " + ", ".join(f"`{f}`" for f in res["out_of_scope_files"]))
    if res["out_of_scope_symbols"]:
        lines.append("- Symbols changed outside the plan (review): " + ", ".join(f"`{s}`" for s in res["out_of_scope_symbols"]))
    if res["unplanned_rule_changes"]:
        lines.append("- Approved rules changed that the plan did not list: " +
                     ", ".join(f"`{r}`" for r in res["unplanned_rule_changes"]))
    if res["planned_but_unchanged"]:
        lines.append("- Planned files not touched: " + ", ".join(f"`{f}`" for f in res["planned_but_unchanged"]))
    if len(lines) == 2:
        lines.append("- Diff stays within the approved plan.")
    return "\n".join(lines) + "\n"
