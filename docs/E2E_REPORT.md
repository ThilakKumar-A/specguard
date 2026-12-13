# SpecGuard end-to-end test report on real repositories

Two public repositories SpecGuard had never seen, tested two ways:

| | Repo | What was tested | How |
|---|---|---|---|
| 1 | **Flask tutorial app "flaskr"** ([pallets/flask/examples/tutorial](https://github.com/pallets/flask/tree/main/examples/tutorial)) | 8 realistic regressions, 3 harmless PRs, 1 intentional change, compared with the app's own 24-test suite | `bench/e2e_flaskr.py` → [E2E_FLASKR.md](E2E_FLASKR.md) |
| 2 | **FastAPI RealWorld backend** ([nsidnev/fastapi-realworld-example-app](https://github.com/nsidnev/fastapi-realworld-example-app)) | 39 *real* commits from its history replayed as PRs | `bench/replay_history.py` → [E2E_REPLAY.md](E2E_REPLAY.md) |

## Results at a glance

| | Result |
|---|---|
| flaskr regressions blocked | **8/8** (the app's own test suite: 6/8) |
| flaskr harmless PRs blocked | **0/3** (one new route went to *review*, by design) |
| Intentional change approved by a spec owner in the PR | **passes**, listed as an approved change |
| Real commits replayed | 39: **0 crashes**, 23 pass, 8 review, 8 blocked |
| Blocked real commits that were justified | **5/8** real contract changes; 3/8 noise (code moves), see below |
| Speed | first scan of the app under 0.1s; `check` median 0.12s without tests, 0.5s with the impact-selected tests |
| Tests run per PR (flaskr) | median 7 of 17 test functions, not all of them |
| Unit tests | 79 passing (`python -m pytest -q tests`) |

### The two regressions flaskr's own tests miss

Both are backdoors: the tests only cover normal users, so the suite stays green.

```
❌ SpecGuard: approved behaviour is broken
| Rule | Expected (approved) | Now |
| R-…  | Rejects when `check_author and post['author_id'] != g.user['id']`: abort 403 |
|      | … and (not g.user['username'].startswith('admin')): abort 403 |
```

The login bypass for a user named `debug` is caught the same way. Test-based tools pass both PRs.

## Real-history replay: honest classification of the 8 blocks

Each commit was replayed against a spec in which a reviewer had approved *every* extracted rule at its parent commit. That is stricter than real use, because a reviewer would reject rules such as `VERSION = '0.0.0'`.

| Commit | What it did | Blocked because | Verdict on the block |
|---|---|---|---|
| `7f69c2a0` | "Update dependencies" | SQL `IS_ARTICLE_FAVORITED…` query logic rewritten; `UrlStr → HttpUrl` | ✅ justified: hidden behaviour change in a "deps" commit |
| `21626ffa` | "update fastapi…" | `createdAt: str → datetime` on API models | ✅ justified: API contract change |
| `647098cc` | comments feature | `createdAt: datetime → Optional[datetime]` (now nullable) | ✅ justified: API contract change |
| `16efe620` | articles feature | `Optional[datetime] = None → required` | ✅ justified: API contract change |
| `61bb195d` | "RealWorld Refactoring" (139 files) | 40 approved rules gone | ✅ justified: a rewrite must re-review the spec |
| `fa56dbac` | move config to Pydantic `BaseSettings` | constants now read from `settings.*` | ⚠️ noise: same values, new location |
| `155ac540` | SQL moved into `.sql` files (aiosql) | SQL constants gone from Python | ⚠️ noise: behaviour moved to files SpecGuard doesn't scan |
| `8038488c` | "refactoring for pep8" | `createdAt` fields moved into an inherited mixin | ⚠️ noise: inheritance not followed yet |

So **3 noisy blocks in 39 real commits (8%)**. Each needs one `specguard approve` from a spec owner to clear. Release-note-style commit messages ("Update dependencies") hid real contract changes in 2 of the 5 justified blocks.

## Bugs the end-to-end run found (all fixed and covered by unit tests)

The real repos showed things the synthetic demo could not:

| Found on | Problem | Fix |
|---|---|---|
| flaskr | Form validation (`error = "..."; flash(error)`) wasn't recognised as a guard, so 3 of 8 regressions would have been invisible | `error = '…'`, `flash('…')` and `errors.append('…')` count as rejections |
| flaskr | `if request.method == "POST"` produced noise rules | HTTP-method dispatch is skipped |
| flaskr | Action routes (`/create`, `/<id>/update`) became features of their own | Action words are ignored when naming features |
| flaskr | **Adding an `/about` route relabelled every rule in the file, which blocked a harmless PR** | Unlabelled routes vote for the file's own feature; identical code under a new ID is reported as *relabelled* (info) |
| flaskr | A refactor whose at-risk rules were **verified by passing tests** still asked for human review | Rules verified by their tests pass; only untested ones escalate |
| flaskr | **Parametrized pytest tests (`test_x[a]`) were reported as errors whenever any test failed** | JUnit results roll up to the base test; worst status wins |
| flaskr | `approve --all` silently re-approved rules a reviewer had just **rejected** | Bulk approval skips rejected rules; an explicit `--rule` is needed |
| replay | Models extending a project base class (`class Profile(RWModel)`) lost all their fields → 42 false "removed" | Project model bases (`*Model`, `*Schema`, `*Base`, same-file models) are recognised |
| replay | A guard or constant moved to another module showed as "removed" | Cross-file move detection (same fingerprint/statement → *moved*, info) |
| replay | `id → id_ = Field(0, alias='id')` or `Schema → Field` flagged as a contract change | Fields are compared on wire name, type and default |
| replay | Messages told users to "run `specguard scan` to re-key", but scan didn't | `scan` now carries an approval across to the new ID when the code is byte-for-byte equivalent; changed code is never re-keyed |
| replay | Replay harness crashed on a stale branch (38 "crashes") | Harness bug, not SpecGuard: unique branch per commit |

## Known gaps (next on the list)

- Behaviour that moves into non-Python/JS files (`.sql`, YAML) shows as *removed*.
- Fields inherited from a mixin aren't followed across files.
- `try/except IntegrityError` → "already registered" isn't extracted as a rule yet.
- Routes with an empty path whose prefix comes from `include_router(...)` in another file read as `Exposes PUT` with no path.
- Both repos are small. Next: 3–5 design-partner repos of 50k+ lines, with the replay run on their own history (`replay_history.py` works on any git repo).

---

# How to configure SpecGuard

## Install

```bash
git clone https://github.com/ThilakKumar-A/specguard && cd specguard
pip install -e .                 # zero runtime dependencies, Python 3.10+
pip install anthropic            # optional: only for --llm (Claude wording, triage plans)
```

## First-time setup in your repository (about 10 minutes)

```bash
cd your-repo
specguard init                   # scans, proposes rules, writes .specguard/ and .github/workflows/specguard.yml
specguard status                 # rules per feature
specguard review                 # browser UI on 127.0.0.1 to approve or reject rule by rule
#   or from the CLI:
specguard reject  --feature core --reviewer alice --note "infrastructure"
specguard approve --feature billing --reviewer alice
specguard approve --all --reviewer alice           # skips anything you rejected
git add .specguard .github && git commit -m "SpecGuard: approved behaviour spec"
```

Protect the spec so only spec owners can approve behaviour, in `.github/CODEOWNERS`:

```
/.specguard/   @your-org/spec-owners
```

## `.specguard/config.json`

Every key is optional; defaults are shown.

```json
{
  "features": { "billing": ["app/billing/**", "app/invoice*.py"] },
  "exclude": ["**/node_modules/**", "**/.venv/**", "**/migrations/**", "**/dist/**"],
  "max_file_kb": 512,
  "python_test_command": "python -m pytest -q -p no:cacheprovider {tests}",
  "js_test_command": "",
  "fail_on": ["violation", "removed", "test_failure", "self_approval"],
  "require_independent_approval": true,
  "impact_depth": 2,
  "llm_model": "claude-opus-5-5"
}
```

| Key | What it does | When to change it |
|---|---|---|
| `features` | Glob → feature-name overrides | When auto-detected feature names don't match how your team talks |
| `exclude` | Paths never scanned | Generated code, vendored libraries |
| `python_test_command` | `{tests}` = selected pytest node IDs | Add `-x`, a settings module, or `poetry run …` |
| `js_test_command` | `{files}` = selected test files, e.g. `npx jest {files}` | JS/TS projects (empty = JS tests are selected but not run) |
| `fail_on` | Which finding categories fail CI (exit 1) | Add `spec_tampered` once the team is used to it; start softer with only `violation` |
| `require_independent_approval` | Rules approved by the PR author block | Turn off only for solo projects |
| `impact_depth` | Call-graph hops considered "at risk" | 1 for large monorepos, 3 for small apps |
| `llm_model` | Claude model for `--llm` | Leave it |

Environment variables: `ANTHROPIC_API_KEY` (for `--llm`), `SPECGUARD_AUTHOR` (PR author in CI), `SPECGUARD_REVIEWER` (default reviewer name).

## CI (GitHub Actions)

`specguard init` writes `.github/workflows/specguard.yml`. It needs `fetch-depth: 0` (the merge base) and posts the report as a PR comment. Because the SpecGuard repository is private, the workflow's install step needs a token with read access, or vendor the package. The check exits 1 on any `fail_on` category, so make it a required status check.

## Day-to-day

| Situation | Command |
|---|---|
| Check a branch locally before pushing | `specguard check --base origin/main` |
| Fast check, no tests | `specguard check --base origin/main --no-tests` |
| Change is intentional | a spec owner runs `specguard approve --rule R-… --reviewer <name>` and commits `.specguard/spec.json` **in the same PR** |
| Behaviour deliberately deleted | `specguard ack-removed --rule R-…` |
| Approved rule is actually a known bug | `specguard edit --rule R-… --expected "what it should do" --known-bug` |
| After merges, refresh the spec | `specguard scan` (drifted rules → `needs_review`, moved rules keep approval) |
| Jira issue → features, root-cause context, plan | `specguard triage --issue issue.json [--llm]` → review the plan, set `"approved": true` |
| Did the fix follow the plan? | `specguard verify-plan --plan .specguard/plans/<KEY>.json --base origin/main` |
| Human-readable spec | `specguard export --out SPEC.md` |

---

# How to test SpecGuard yourself

```bash
cd specguard
python -m pytest -q tests                      # 79 unit and scenario tests, about 10s

python bench/benchmark.py                      # demo app: 13 regressions + 6 harmless PRs vs 2 baselines → docs/BENCHMARK.md

python bench/e2e_flaskr.py --out docs/E2E_FLASKR.md     # clones pallets/flask, needs: pip install flask pytest

git clone https://github.com/nsidnev/fastapi-realworld-example-app /tmp/rw
python bench/replay_history.py --repo /tmp/rw --commits 40 --out docs/E2E_REPLAY.md
```

**Backtest past PRs (reverted, or linked to incidents)**, see [backtest/README.md](backtest/README.md) for results on Starlette, httpx and Express:

```bash
specguard backtest --reverted 30 --controls 30 --out reverts.md          # finds reverted PRs in git history itself
specguard backtest --commit <incident PR sha> --commit <sha> --out incidents.md
```

**Try it on your own repository's history.** This is the most useful test before a design-partner call:

```bash
python bench/replay_history.py --repo /path/to/your/clone --commits 100 --out my-replay.md
```

Read the "Why commits were blocked" section and mark each block as justified or noise. Under 10% noise means the tool is ready to show the team. If one pattern dominates the noise, it is the next scanner improvement.

### Walkthrough you can paste (verified on flaskr)

```bash
cp -r flask/examples/tutorial flaskr && cd flaskr
git init -q -b main && git add -A && git commit -qm init
specguard init
specguard reject --feature flaskr --reviewer alice        # app factory and db wiring: not product behaviour
specguard approve --all --reviewer alice                   # 25 approved, 2 rejected stay rejected
git add -A && git commit -qm "approve spec"
git checkout -b pr && sed -i 's/abort(403)/abort(404)/' flaskr/blog.py
specguard check --base main --author bob                   # ❌ exit 1: 403 → 404 on the author check, failing test named
specguard triage --text "Users can edit other people's posts, 200 instead of 403 on /1/update"
```
