"""specguard command line."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import gitutil, spec as specmod
from .config import SPEC_FILE, load_config, write_default_config
from .graph import build_index
from .version import __version__

WORKFLOW = """name: SpecGuard
on:
  pull_request:
permissions:
  contents: read
  pull-requests: write
jobs:
  specguard:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      # SpecGuard is not on PyPI yet: install from the repository (private repo: use a token or vendor it)
      - run: pip install "git+https://github.com/ThilakKumar-A/specguard"
      - run: pip install -r requirements.txt || true
      - name: Check approved behaviour
        env:
          SPECGUARD_AUTHOR: ${{ github.event.pull_request.user.login }}
        run: specguard check --base origin/${{ github.base_ref }} --out specguard.md
      - name: Comment on PR
        if: always()
        env:
          GH_TOKEN: ${{ github.token }}
        run: gh pr comment ${{ github.event.pull_request.number }} --edit-last --body-file specguard.md || gh pr comment ${{ github.event.pull_request.number }} --body-file specguard.md
"""


def _reviewer(args, repo) -> str:
    who = getattr(args, "reviewer", None) or os.environ.get("SPECGUARD_REVIEWER") or gitutil.config_value(repo, "user.name")
    if not who:
        sys.exit("specguard: pass --reviewer NAME (or set git user.name) so approvals are attributable")
    return who


def _commit(repo):
    return gitutil.head_sha(repo) if gitutil.is_repo(repo) else ""


def cmd_init(a):
    repo = a.repo
    write_default_config(repo)
    cfg = load_config(repo)
    idx = build_index(repo, cfg)
    sp = specmod.load(repo)
    ch = specmod.merge_scan(sp, idx, _commit(repo))
    specmod.save(repo, sp)
    wf = os.path.join(repo, ".github", "workflows", "specguard.yml")
    if a.workflow and not os.path.exists(wf):
        os.makedirs(os.path.dirname(wf), exist_ok=True)
        with open(wf, "w") as f:
            f.write(WORKFLOW)
    feats = idx.features()
    print(f"Scanned {len({s.file for s in idx.symbols.values()})} files · {len(idx.symbols)} symbols · "
          f"{len(idx.routes)} routes · {len(idx.tests)} tests · {len(feats)} features")
    print(f"Proposed {ch['new']} rules → {SPEC_FILE}")
    for path, msg in idx.errors[:10]:
        print(f"  skipped {path}: {msg}")
    print("\nNext: `specguard review` (browser) or `specguard approve --feature <name>`; then commit .specguard/")
    print("Tip: protect .specguard/ with CODEOWNERS so only spec owners can approve behaviour.")


def cmd_scan(a):
    cfg = load_config(a.repo)
    idx = build_index(a.repo, cfg)
    sp = specmod.load(a.repo)
    ch = specmod.merge_scan(sp, idx, _commit(a.repo))
    if a.llm:
        from .llm import ClaudeClient, LLMUnavailable, enrich_rules
        try:
            client = ClaudeClient(cfg["llm_model"])
            ids = [r for r, e in sp["rules"].items() if e["status"] == "proposed" and not e.get("description")]
            for rid, text in enrich_rules(client, sp, ids).items():
                sp["rules"][rid]["description"] = text
        except LLMUnavailable as e:
            print(f"Claude unavailable, kept extracted wording: {e}", file=sys.stderr)
    specmod.save(a.repo, sp)
    print(json.dumps(ch))
    if ch.get("rekeyed"):
        print(f"{ch['rekeyed']} approved rule(s) moved with identical code; approval carried over (see history)")
    if ch["drifted"] or ch["missing"]:
        print(f"{ch['drifted'] + ch['missing']} approved rule(s) need review: specguard status --status needs_review")


def cmd_status(a):
    sp = specmod.load(a.repo)
    st = specmod.stats(sp)
    if a.json:
        print(json.dumps(st, indent=2))
        return
    print(f"{st['total']} rules, {st['review_progress']}% reviewed: " +
          ", ".join(f"{k} {v}" for k, v in sorted(st["by_status"].items())))
    for f, v in sorted(st["by_feature"].items()):
        flag = f"  ⚠ {v['needs_review']} need review" if v["needs_review"] else ""
        print(f"  {f:24} {v['approved']:>4}/{v['total']:<4} approved{flag}")
    if a.status:
        for rid in specmod.select(sp, status=a.status):
            e = sp["rules"][rid]
            print(f"  {rid}  [{e['feature']}] {e.get('expected') or e['observed']}\n      now: {e['observed']}  ({e['file']}:{e['line']})")


def _select(a, sp):
    if not (a.rule or a.feature or a.file or a.all):
        sys.exit("specguard: choose rules with --rule, --feature, --file or --all")
    ids = []
    for rid in (a.rule or [None]):
        ids += specmod.select(sp, rule=rid, feature=a.feature, file=a.file, status=a.status)
    if not a.rule and not a.status:
        # a bulk selection never overturns an earlier rejection; name the rule or pass --status rejected
        ids = [i for i in ids if sp["rules"][i]["status"] != "rejected"]
    if not ids:
        sys.exit("specguard: no matching rules")
    return ids


def cmd_approve(a):
    sp = specmod.load(a.repo)
    done = specmod.approve(sp, _select(a, sp), _reviewer(a, a.repo), _commit(a.repo))
    specmod.save(a.repo, sp)
    print(f"approved {len(done)} rule(s)")


def cmd_reject(a):
    sp = specmod.load(a.repo)
    done = specmod.reject(sp, _select(a, sp), _reviewer(a, a.repo), a.note or "")
    specmod.save(a.repo, sp)
    print(f"rejected {len(done)} rule(s)")


def cmd_edit(a):
    sp = specmod.load(a.repo)
    if not specmod.edit(sp, a.rule, _reviewer(a, a.repo), a.expected, a.known_bug, _commit(a.repo)):
        sys.exit(f"specguard: unknown rule {a.rule}")
    specmod.save(a.repo, sp)
    print(f"updated {a.rule}")


def cmd_ack_removed(a):
    sp = specmod.load(a.repo)
    done = specmod.remove_missing(sp, a.rule, _reviewer(a, a.repo))
    specmod.save(a.repo, sp)
    print(f"removed {len(done)} rule(s) from the spec")


def cmd_export(a):
    md = specmod.to_markdown(specmod.load(a.repo))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(md)
    else:
        print(md)


def cmd_graph(a):
    idx = build_index(a.repo, load_config(a.repo))
    feats = idx.features()
    out = {"features": {f: {"files": sorted(v["files"]), "symbols": sorted(v["symbols"]), "routes": v["routes"],
                            "tests": sorted(v["tests"])} for f, v in sorted(feats.items())},
           "calls": {k: sorted(v) for k, v in sorted(idx.callees.items())},
           "routes": [f"{r.method} {r.path} -> {r.handler}" for r in idx.routes],
           "errors": idx.errors}
    print(json.dumps(out, indent=2))


def cmd_review(a):
    from .serve import serve
    who = a.reviewer or gitutil.config_value(a.repo, "user.name")
    serve(a.repo, a.port, who)


def _headers(a) -> dict:
    """Extra request headers for the preview (e.g. a Vercel protection bypass). Never printed."""
    raw = list(getattr(a, "preview_header", None) or [])
    raw += [h for h in os.environ.get("SPECGUARD_PREVIEW_HEADERS", "").splitlines() if h.strip()]
    out = {}
    for h in raw:
        if ":" not in h:
            sys.exit("specguard: --preview-header must look like 'Name: value'")
        k, v = h.split(":", 1)
        out[k.strip()] = v.strip()
    return out


def _screen_opts(a) -> dict:
    o = {"headers": _headers(a)}
    for key, attr in (("mode", "screens"), ("driver", "screen_driver"), ("wait_s", "preview_wait"),
                      ("timeout_s", "screen_timeout"), ("screenshots", "screenshots")):
        v = getattr(a, attr, None)
        if v is not None:
            o[key] = v
    return o


def cmd_check(a):
    from .guard import check, to_markdown
    cfg = load_config(a.repo)
    preview = a.preview_url or os.environ.get("SPECGUARD_PREVIEW_URL") or None
    rep = check(a.repo, a.base, cfg, author=a.author, run=not a.no_tests, preview_url=preview,
                screen_opts=_screen_opts(a))
    text = json.dumps(rep, indent=2, default=list) if a.format == "json" else to_markdown(rep)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    sys.exit(1 if rep["verdict"] == "fail" else 0)


def cmd_screens(a):
    from . import screens as sm
    sp = specmod.load(a.repo)
    screens = sm.get(sp)
    if a.action == "list":
        errs = sm.validate(sp.get("screens"))
        if not screens:
            print("No screens in the spec yet. Add one: specguard screens add --name 'Pricing' --path /pricing "
                  "--text 'Pro plan' --button 'Upgrade'")
        for s in screens:
            exp = s.get("expect", {})
            n = sum(len(v) if isinstance(v, list) else 1 for v in exp.values())
            files = ", ".join(s.get("files") or []) or "(checked on every PR)"
            print(f"{s.get('name')}  {s.get('path')}  {n} expectation(s)  files: {files}")
        for e in errs:
            print(f"  ! {e}", file=sys.stderr)
        sys.exit(1 if errs else 0)
    if a.action == "add":
        exp = {k: v for k, v in (("text", a.text), ("buttons", a.button), ("links", a.link), ("elements", a.element),
                                 ("absent_text", a.absent)) if v}
        if a.title:
            exp["title"] = a.title
        if a.status:
            exp["status"] = a.status
        new = {"name": a.name, "path": a.path, "expect": exp}
        if a.file:
            new["files"] = a.file
        if a.wait_for:
            new["wait_for"] = a.wait_for
        others = [s for s in screens if s.get("name") != a.name]
        replaced = len(others) != len(screens)
        try:
            sm.ensure_valid(others + [new])
        except sm.ScreenSpecError as e:
            sys.exit(f"specguard: {e}")
        sp["screens"] = sorted(others + [new], key=lambda s: s["name"])
        specmod.save(a.repo, sp)
        print(f"{'updated' if replaced else 'added'} screen '{a.name}' → {SPEC_FILE}. Commit it so pull requests check it.")
        return
    if a.action == "remove":
        keep = [s for s in screens if s.get("name") != a.name]
        if len(keep) == len(screens):
            sys.exit(f"specguard: no screen named '{a.name}'")
        sp["screens"] = keep
        specmod.save(a.repo, sp)
        print(f"removed screen '{a.name}'")
        return
    # check
    try:
        sm.ensure_valid(sp.get("screens"))
    except sm.ScreenSpecError as e:
        sys.exit(f"specguard: {e}")
    chosen = [s for s in screens if not a.name or s["name"] in a.name]
    if not chosen:
        sys.exit("specguard: no screens to check")
    cfg = load_config(a.repo)["screens"]
    o = {**cfg, **_screen_opts(a)}
    out = sm.run([(s, "checked by hand") for s in chosen], a.url, o.get("driver", "auto"), o.get("headers"),
                 o.get("timeout_s", 30), o.get("wait_s", 0), o.get("screenshots"))
    if a.format == "json":
        print(json.dumps(out, indent=2))
    else:
        print("\n".join(sm.to_markdown(out)).strip())
    sys.exit(1 if any(r["status"] != "match" for r in out["results"]) else 0)


def cmd_triage(a):
    from . import triage as tr
    cfg = load_config(a.repo)
    if a.issue:
        with open(a.issue, encoding="utf-8") as f:
            issue = tr.issue_from_json(json.load(f))
    else:
        issue = tr.issue_from_json({"title": a.text or "", "body": ""})
    idx = build_index(a.repo, cfg)
    sp = specmod.load(a.repo)
    t = tr.triage(idx, sp, issue)
    pack = tr.context_pack(idx, sp, t)
    plan, warnings, source = None, [], "heuristic"
    if a.llm and t["status"] != "no_match":
        from .llm import ClaudeClient, LLMUnavailable, extract_json
        try:
            raw = ClaudeClient(cfg["llm_model"]).complete(tr.SYSTEM_PROMPT, tr.build_prompt(pack))
            plan, warnings = tr.validate_plan(extract_json(raw), idx, sp)
            source = "claude"
        except (LLMUnavailable, ValueError) as e:
            warnings.append(f"Claude unavailable or invalid reply, using heuristic plan: {e}")
    if plan is None:
        plan = tr.heuristic_plan(idx, t)
    plan["issue"], plan["source"], plan["approved"] = issue["key"], source, False
    path = tr.save_plan(a.repo, issue["key"], plan)
    out = {"triage": {k: v for k, v in t.items() if k != "issue"}, "context": {
        "approved_rules": len(pack["approved_rules"]), "code_symbols": len(pack["code"]),
        "chars": pack["chars"], "redactions": pack["redactions"],
        "unreviewed_rules_excluded": pack["unreviewed_rules_excluded"]},
        "plan": plan, "plan_file": os.path.relpath(path, a.repo), "warnings": warnings}
    if a.json:
        print(json.dumps(out, indent=2))
        return
    print(f"{issue['key']}: {issue['summary']}\nstatus: {t['status']}")
    for c in t["candidates"]:
        print(f"  {c['feature']:20} score {c['score']:>6}  {'; '.join(c['reasons'])}")
    for q in t["questions"]:
        print(f"  ? {q}")
    print(f"context: {len(pack['approved_rules'])} approved rules, {len(pack['code'])} code symbols, "
          f"{pack['chars']} chars, {pack['redactions']} secrets redacted")
    print(f"plan ({source}) → {out['plan_file']}  (review it, then set \"approved\": true)")
    for w in warnings:
        print(f"  ! {w}")


def cmd_verify_plan(a):
    from .planverify import to_markdown, verify_plan
    with open(a.plan, encoding="utf-8") as f:
        plan = json.load(f)
    if not plan.get("approved") and not a.allow_unapproved:
        sys.exit("specguard: plan is not approved (set \"approved\": true after human review)")
    res = verify_plan(a.repo, a.base, plan, load_config(a.repo), run=not a.no_tests)
    print(json.dumps({k: v for k, v in res.items() if k != "guard"}, indent=2) if a.format == "json" else to_markdown(res))
    sys.exit(1 if res["verdict"] == "fail" else 0)


def cmd_backtest(a):
    from .backtest import BacktestError, backtest, to_markdown

    def progress(r):
        print(f"  {r['label']:8} {r['sha'][:8]} {r['verdict']:6} {r['subject'][:60]}"
              + (f"  [{r['error'][:60]}]" if r["error"] else ""), file=sys.stderr, flush=True)
    try:
        res = backtest(a.repo, reverted=a.reverted, controls=a.controls, commits=a.commit, run_tests=a.tests,
                       rev=a.rev, seed=a.seed, progress=progress)
    except BacktestError as e:
        sys.exit(f"specguard backtest: {e}")
    if not res["rows"]:
        sys.exit("specguard backtest: no PRs to replay (no reverted PRs touching code found; pass --commit)")
    out = json.dumps(res, indent=2) if a.format == "json" else to_markdown(res, a.name, a.url)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(out)
        print(f"wrote {a.out}", file=sys.stderr)
    else:
        print(out)


def _screen_args(s):
    s.add_argument("--screen-driver", choices=["auto", "playwright", "http"], default=None,
                   help="auto (default): a real browser if installed, else HTML only")
    s.add_argument("--preview-header", action="append", metavar="'NAME: VALUE'",
                   help="extra header for the preview (or $SPECGUARD_PREVIEW_HEADERS, one per line)")
    s.add_argument("--preview-wait", type=float, default=None, help="seconds to wait for the preview to come up")
    s.add_argument("--screen-timeout", type=float, default=None, help="seconds per page (default 30)")
    s.add_argument("--screenshots", default=None, help="folder for screenshots of broken screens")


def main(argv=None):
    p = argparse.ArgumentParser(prog="specguard", description="Approved-behaviour regression guard for PRs")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-C", dest="repo", default=".", help="repository path (default: .)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="scan the repo and propose a spec")
    s.add_argument("--no-workflow", dest="workflow", action="store_false")
    s.set_defaults(fn=cmd_init)
    s = sub.add_parser("scan", help="rescan; drifted approved rules go to needs_review")
    s.add_argument("--llm", action="store_true", help="plain-language wording via Claude")
    s.set_defaults(fn=cmd_scan)
    s = sub.add_parser("status", help="review progress per feature")
    s.add_argument("--status")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_status)
    for name, fn in (("approve", cmd_approve), ("reject", cmd_reject)):
        s = sub.add_parser(name, help=f"{name} rules by id, feature, file or status")
        s.add_argument("--rule", action="append")
        s.add_argument("--feature")
        s.add_argument("--file")
        s.add_argument("--status")
        s.add_argument("--all", action="store_true")
        s.add_argument("--reviewer")
        if name == "reject":
            s.add_argument("--note")
        s.set_defaults(fn=fn)
    s = sub.add_parser("edit", help="correct what a rule SHOULD say (approves it)")
    s.add_argument("--rule", required=True)
    s.add_argument("--expected", required=True)
    s.add_argument("--known-bug", action="store_true", help="code currently violates this expectation")
    s.add_argument("--reviewer")
    s.set_defaults(fn=cmd_edit)
    s = sub.add_parser("ack-removed", help="accept that an approved behaviour was intentionally removed")
    s.add_argument("--rule", action="append", required=True)
    s.add_argument("--reviewer")
    s.set_defaults(fn=cmd_ack_removed)
    s = sub.add_parser("export", help="write the spec as Markdown")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_export)
    s = sub.add_parser("graph", help="print the feature/code/test graph as JSON")
    s.set_defaults(fn=cmd_graph)
    s = sub.add_parser("review", help="local review UI")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--reviewer")
    s.set_defaults(fn=cmd_review)
    s = sub.add_parser("check", help="PR guard: compare working tree with the base branch")
    s.add_argument("--base", default="origin/main")
    s.add_argument("--no-tests", action="store_true")
    s.add_argument("--author")
    s.add_argument("--format", choices=["md", "json"], default="md")
    s.add_argument("--out")
    _screen_args(s)
    s.add_argument("--preview-url", help="preview build of this PR (also $SPECGUARD_PREVIEW_URL); "
                                         "screens in the spec are checked on it")
    s.add_argument("--screens", choices=["changed", "all", "none"], default=None,
                   help="which screens to check (default: changed = screens linked to changed files)")
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("screens", help="list, add, remove or check the screens in the spec")
    ssub = s.add_subparsers(dest="action", required=True)
    x = ssub.add_parser("list", help="show the screens in the spec")
    x.set_defaults(fn=cmd_screens)
    x = ssub.add_parser("add", help="add or replace a screen")
    x.add_argument("--name", required=True)
    x.add_argument("--path", required=True, help="URL path, e.g. /pricing")
    x.add_argument("--file", action="append", help="glob of a source file that draws this screen (repeatable)")
    x.add_argument("--text", action="append", help="text that must be visible (repeatable)")
    x.add_argument("--button", action="append", help="button label that must be visible (repeatable)")
    x.add_argument("--link", action="append", help="link label that must be visible (repeatable)")
    x.add_argument("--element", action="append", help="CSS selector that must be visible (repeatable)")
    x.add_argument("--absent", action="append", help="text that must NOT be visible (repeatable)")
    x.add_argument("--title", help="text the page title must contain")
    x.add_argument("--status", type=int, help="expected HTTP status")
    x.add_argument("--wait-for", help="CSS selector to wait for before checking")
    x.set_defaults(fn=cmd_screens)
    x = ssub.add_parser("remove", help="remove a screen")
    x.add_argument("--name", required=True)
    x.set_defaults(fn=cmd_screens)
    x = ssub.add_parser("check", help="check screens against any running app, e.g. http://localhost:3000")
    x.add_argument("--url", required=True)
    x.add_argument("--name", action="append", help="only this screen (repeatable)")
    x.add_argument("--format", choices=["md", "json"], default="md")
    _screen_args(x)
    x.set_defaults(fn=cmd_screens)
    s = sub.add_parser("triage", help="map an issue to features and draft a fix plan")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--issue", help="Jira issue JSON file")
    g.add_argument("--text")
    s.add_argument("--llm", action="store_true", help="root cause + plan via Claude")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_triage)
    s = sub.add_parser("verify-plan", help="check the diff stays within an approved plan")
    s.add_argument("--plan", required=True)
    s.add_argument("--base", default="origin/main")
    s.add_argument("--no-tests", action="store_true")
    s.add_argument("--allow-unapproved", action="store_true")
    s.add_argument("--format", choices=["md", "json"], default="md")
    s.set_defaults(fn=cmd_verify_plan)

    s = sub.add_parser("backtest", help="replay past PRs (e.g. later-reverted ones): would SpecGuard have blocked them?")
    s.add_argument("--reverted", type=int, default=20, help="how many reverted PRs to find (default 20)")
    s.add_argument("--controls", type=int, default=None,
                   help="never-reverted PRs from the same period to compare against (default: as many as reverted)")
    s.add_argument("--commit", action="append", help="replay this commit/PR merge instead (repeatable)")
    s.add_argument("--rev", default="HEAD", help="history to search (default HEAD)")
    s.add_argument("--tests", action="store_true", help="also run impact-selected tests (needs the app's deps)")
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--name", help="title for the report")
    s.add_argument("--url", help="repo web URL, to link commits (e.g. https://github.com/org/repo)")
    s.add_argument("--format", choices=["md", "json"], default="md")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_backtest)

    a = p.parse_args(argv)
    a.repo = os.path.abspath(a.repo)
    try:
        a.fn(a)
    except gitutil.GitError as e:
        sys.exit(f"specguard: {e}")
    except ValueError as e:
        sys.exit(f"specguard: {e}")


if __name__ == "__main__":
    main()
