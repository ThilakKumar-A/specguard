# SpecGuard on 8 real open source apps (Dec 26, 2026)

Before launch we ran SpecGuard, exactly as a user would, on the recent history of eight real
applications, fixed everything that broke, and ran it again. Nothing here is a demo or a seeded bug.

| App | Stack | Pull requests replayed |
|---|---|---|
| [CTFd](https://github.com/CTFd/CTFd) | Flask + JS themes | 25 |
| [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template) | FastAPI + React/TS | 25 |
| [Healthchecks](https://github.com/healthchecks/healthchecks) | Django | 25 |
| [NetBox](https://github.com/netbox-community/netbox) | Django + DRF (large: 860 files, 19k symbols) | 25 |
| [Mealie](https://github.com/mealie-recipes/mealie) | FastAPI + Vue/TS | 25 |
| [Outline](https://github.com/outline/outline) | Koa + React, TypeScript (2,200 files) | 25 |
| [Parse Server](https://github.com/parse-community/parse-server) | Node/Express | 25 |
| [Actual](https://github.com/actualbudget/actual) | TypeScript monorepo (2,200 files) | 25 |

**How** (`bench/replay_real.py`): for each of the last 25 merged commits that touch code, check out
its parent, run `specguard init`, approve every proposed rule (a fully reviewed spec), apply the
commit as if it were an open PR, and run `specguard check --no-tests`. All through the installed CLI.
Every block was then read by hand against the commit. Raw per-PR results: [real_world/results.csv](real_world/results.csv).

## Result after the fixes

| | |
|---|---|
| Pull requests | 200 |
| Crashes | 0 |
| Passed | 83 |
| Review asked (rules near the change, or new behaviour to approve) | 77 |
| Blocked | 40 |
| ... blocks that were real behaviour changes | **30 (75%)** |
| ... blocks that were behaviour-preserving refactors | 10 (5% of all PRs) |
| Median check time per PR | 2.3s (FastAPI template) to 9.7s (NetBox), on 4 cores running 8 replays at once |

The 30 right blocks include 6 Parse Server security-advisory fixes, Healthchecks' TOTP replay fix, CTFd's stored-XSS fix, Outline's session-expiry fix for realtime tokens, and a dependency
bump in the FastAPI template that quietly dropped `timezone=True` from two `created_at` columns.

The 10 wrong blocks are refactors that rewrote an approved rule's code without changing what it does:
a renamed variable or form class (3), logic moved into a helper or another class (3), a "simplify"
or query split (2), strict-typing rewrites (1), and a generated API client with no generated-file
header (1). A spec owner clears each with one approval in the PR. Recognising renames is the next
improvement.

Parse Server's window held 20 security-advisory fixes: 6 were blocked (they changed approved rules),
11 got "review" (they added new checks or touched code next to approved rules), and 3 passed because
they changed code that had no rule. Adding a new check is new behaviour for a spec owner to approve,
not a broken rule, so "review" is the intended result for those.

## What broke, and what was fixed

| # | Problem found on real code | Where | Fix |
|---|---|---|---|
| 1 | Files using Python 3.14 `except A, B:` were skipped, including the FastAPI template's auth dependencies (`deps.py`) | FastAPI template, 9 Mealie files | Retry the parse with brackets added, same line numbers |
| 2 | Bundled/minified JS (Vite, webpack) was scanned as code: 104 junk rules from one CodeMirror bundle, and a 54s scan | CTFd themes, `.yarn/releases` | Skip files that look built or say they are generated |
| 3 | Scans were slow on large apps: every function's syntax tree was deep-copied to hash it, and test coverage walked the call graph again for each test | NetBox | Hash in place (identical hashes, checked on 2,350 functions); cache walks. NetBox scan ~85s to 14s, CTFd 54s to 2.5s. The original took 104s and 910s to check two CTFd PRs |
| 4 | The call graph matched calls by name only, so a method called `get` was linked to every `x.get(...)` in the app. One CTFd edit marked 497 rules "at risk" | All apps | Resolve `foo()`, `self.foo()` and `x.foo()` separately; ignore built-ins and common library method names |
| 5 | The PR comment had no size limit; reports with hundreds of rows exceed GitHub's 65,536-character comment limit | CTFd, Parse Server | 30 rows per section, cut at 60,000 characters, full JSON still available |
| 6 | Django URLconfs and DRF routers were not read: 0 routes, so no route rules and no URL-based test linking | Healthchecks, NetBox | Read `path`/`re_path`/`url`, local `include()` prefixes and `router.register`; Healthchecks 0 to 148 routes, NetBox 0 to 228 |
| 7 | TypeScript functions whose parameters span several lines (Prettier's default for long signatures) lost their body, so their rules were never extracted, and a JS to TS migration looked like "removed" rules | Actual (1,961 rules before, 3,031 after), Outline (+25%) | Find the body after the parameter list, including multi-line and nested-bracket parameters |
| 8 | A return type with braces (`Promise<{ user: User }>`) was taken for the function body | Outline | Skip braces that belong to the return type |
| 9 | A JS `if` block with a `throw` anywhere inside became one "Rejects when" rule holding the whole block, so any edit inside it read as a changed guard | Parse Server | A rule is the branch's own statements; nested blocks are their own rules (as in the Python scanner) |
| 10 | An edit anywhere in a long function marked all of its rules "at risk" (50 in Parse Server's 1,000-line `buildWhereClause`) | Parse Server | In functions over 40 lines, only rules within 15 lines of a change |
| 11 | After an upgrade that changes fingerprints (the Action follows `@main`), every approved rule in a touched file would look changed and block the PR | Would hit every user on upgrade | Compare with the base branch first; differences already there are explained in a warning, not blamed on the PR. The spec records its rule format |
| 12 | Crash on an `if` at the very end of a file (found by the replay of fix 9) | Outline | Fixed |

Same PRs, original version vs fixed (where both ran; the original is too slow on CTFd and NetBox to
replay all 25):

| App | PRs | Blocked (original → fixed) | At-risk findings | Worst single PR |
|---|---|---|---|---|
| Healthchecks | 25 | 6 → 6 | 314 → 54 | 106 → 12 |
| Mealie | 25 | 3 → 3 | 286 → 20 | 163 → 4 |
| FastAPI template | 25 | 2 → 2 | 11 → 10 | 3 → 2 |
| Actual | 12 | 3 → 3 | 815 → 30 | 750 → 16 |
| Outline | 12 | 3 → 3 | 318 → 60 | 124 → 31 |
| Parse Server | 12 | 3 → 1 | 973 → 257 | 328 → 96 |
| CTFd | 3 | 1 → 0 | 17 → 0 | 17 → 0 |

CTFd's "Bump CTFd.js" PR is no longer blocked by its rebuilt bundle. The two Parse Server security
fixes that moved from "blocked" to "review" only *add* a new check; the original blocked them because
the whole surrounding block counted as one rule.

## Not covered by this run

* **Screen checks on a real app.** This sandbox cannot download a browser or install an app's own
  dependencies, so screens were tested on the demo app in CI (real Chromium, 7/7, see
  [E2E_SCREENS.md](E2E_SCREENS.md)) and by unit tests, not on these eight apps.
* **Missed regressions.** Real history has no labels for bugs that slipped through, so this measures
  crashes, speed and wrong blocks. The seeded benchmarks ([E2E_REPORT.md](E2E_REPORT.md)) measure misses.
* Koa/NestJS-style routes written without a leading `/` (Outline's `router.post("documents.list")`)
  are not yet route rules. Django `clean()` methods that collect errors before raising lose their
  per-field guards when refactored that way (NetBox).
