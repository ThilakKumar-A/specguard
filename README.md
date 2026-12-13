# SpecGuard (MVP)

**A regression guard for pull requests, checked against behaviour your team has approved.**
SpecGuard reads your app, proposes an *Expected Outcome Specification* (the business rules the code
enforces, each with evidence), lets people approve or correct it, and then blocks pull requests that
silently change approved behaviour. It also explains *which* rule changed, in plain words.

```
❌ SpecGuard: approved behaviour is broken
| Rule          | Feature | Expected (approved)                                   | Now                          |
| R-ff5c8a4a0e  | invoice | Rejects when amount > inv.amount - inv.refunded: 400  | Rejects when amount > inv.amount: 400 |
```

## Why

Tests only catch what someone thought to assert. AI reviewers comment on diffs, but they forget
between PRs and can't be a reliable merge gate. Teams already know their business rules ("refunds can't
exceed what was paid", "only owners refund", "enterprise discount starts at $10k"), but those rules live
in people's heads and in scattered `if` statements. SpecGuard writes them down from the code, has
people approve them, and enforces them on every PR.

## Quick start

```bash
pip install -e .                      # zero runtime dependencies (Python 3.10+)
cd your-repo
specguard init                        # scan, propose rules → .specguard/spec.json, add a GitHub Action
specguard review                      # browser UI at http://127.0.0.1:8765: approve / correct / reject
specguard approve --feature billing --reviewer "Ana"   # or bulk-approve from the CLI
git add .specguard && git commit -m "Approve billing spec"

# on a PR branch
specguard check --base origin/main    # exit 1 if approved behaviour broke
```

Try it on the bundled demo app:

```bash
cp -r examples/acme_billing /tmp/demo && cd /tmp/demo && git init -q -b main && git add -A && git commit -qm init
specguard init && specguard approve --all --reviewer you && git add -A && git commit -qm spec
git checkout -b pr && sed -i 's/"pro": 50/"pro": 500/' app/users/accounts.py
specguard check --base main
```

## What it does

| Step | Command | What happens |
|---|---|---|
| Understand the app | `init`, `scan`, `graph` | Python (AST) and JS/TS scanners extract routes, permissions, guard clauses, business branches, constants and model fields, each with a file/line anchor. A graph links features → code → routes → rules → tests, including the call graph. |
| Human approval | `review`, `approve`, `reject`, `edit` | Approve per rule, feature, file or status. `edit` corrects the wording; `--known-bug` records that the code currently disagrees. Only approved rules are the source of truth. |
| Versioned truth | `.specguard/spec.json` | The spec lives in git: approvals are commits linked to a SHA, reviewed in PRs and protected with CODEOWNERS. The file has stable ordering, so diffs stay small. |
| PR guard | `check` | Compares the PR with the merge-base. **Violation**: an approved rule's behaviour changed. **Removed**: the rule disappeared. **At risk**: logic near the rule or 1–2 call hops away changed. **New behaviour**: needs spec review. **Blind spot**: code changed where nothing is specified. Formatting, comment and docstring changes are ignored. Only impacted tests run. |
| No silent updates | `scan` | After a merge, approved rules whose code drifted move to `needs_review` and keep the old approved expectation until someone re-approves. |
| Intentional changes | approve in the PR | A spec owner approves the new behaviour in the same PR, which reports an attributed *intentional change*. Self-approval by the PR author is blocked (configurable). Hand-edits to spec.json are flagged as tampering. |
| Jira triage | `triage --issue issue.json [--llm]` | Maps the issue to features using stack traces, endpoints, labels and terms. It builds a redacted, size-limited context pack (approved rules only, plus the relevant code) and drafts a root-cause and fix plan with Claude. Paths and rule IDs that Claude invents are dropped. Asks clarifying questions when the issue is ambiguous. |
| Plan conformance | `verify-plan --plan plan.json` | After a human approves a plan, checks that the implemented diff stays inside it: no out-of-scope files and no unplanned changes to approved rules. |

## Status of this MVP

* Works offline and deterministically. Claude is optional (`pip install anthropic`, then `ant auth login` or set
  `ANTHROPIC_API_KEY`) and is used for plain-language rule wording (`scan --llm`) and root-cause plans (`triage --llm`).
* 79 scenario tests (`python -m pytest`), plus a seeded-regression benchmark (`python bench/benchmark.py`).
* **Tested end to end on real repositories** ([docs/E2E_REPORT.md](docs/E2E_REPORT.md)): on the Flask tutorial app it blocked
  8/8 realistic regressions (the app's own tests: 6/8) with 0/3 harmless PRs blocked. On 39 real commits of a FastAPI
  backend it had 0 crashes, a 0.12s median check, and 5 of 8 blocks were real API contract changes.
  The same report covers **configuration, CI and how to run every test yourself**.
* `specguard backtest` replays past PRs (auto-detected reverts, or `--commit` for incident PRs) against the spec as of their
  base, with a never-reverted control group. On Starlette, httpx and Express, 71% of blocks were real behaviour changes;
  it does *not* predict reverts (15% of reverted vs 22% of ordinary PRs blocked). See [docs/backtest](docs/backtest/README.md).
* Languages: Python (AST-accurate) and JS/TS (lexer-based). Not yet: Java/Go/C#, SQL/migrations, UI behaviour.
* CI: GitHub Action template (`.github/workflows/specguard.yml` written by `init`). Not yet: a hosted GitHub App or
  live Jira webhook (`triage` accepts Jira REST or webhook JSON).

See `docs/` for the competitive analysis, tested scenarios, benchmark and validation plan.
