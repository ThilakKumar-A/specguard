# Tested scenarios

`python -m pytest` runs 63 scenario tests (about 10s). Each row below is backed by a test.

## Understanding the code (`tests/test_scanners.py`)
| Scenario | Expected behaviour |
|---|---|
| Guards, elif branches, asserts, `return ..., 400`, routes with router prefixes, `methods=[...]`, `status_code`, permission decorators and `Depends(...)`, model fields, constants | All extracted with file/line evidence |
| Empty mutable containers (`CACHE = {}`) | Not treated as business rules |
| Whitespace, comments, docstrings | Semantic hash unchanged (Python and JS) |
| Unrelated guard inserted, file renamed | Existing rule IDs unchanged |
| Syntax errors, null bytes, binary files, minified JS, non-code files | Skipped with a recorded reason, never a crash |
| Unicode identifiers and strings | Preserved |
| JS: commented-out routes, braces inside strings and template literals, class methods, `export function` | Handled correctly |
| Tests linked via HTTP paths (including f-strings and `:id` / `{id}` params) and via the call graph | Correct test → code links |

## The spec (`tests/test_spec.py`)
| Scenario | Expected behaviour |
|---|---|
| New rules | `proposed`; only approval makes them truth |
| Code drifts after merge | `needs_review`, approved expectation kept (no silent update); a revert restores `approved` |
| Re-approval | New expectation recorded with reviewer, time and commit |
| Anchor deleted | `missing`; can't be approved; `ack-removed` drops it explicitly |
| Correct the wording / known bug | Recorded and shown in exports |
| Rejected rules | Not brought back by rescans |
| Rescan without changes | Byte-identical spec.json (no diff noise) |
| Merge-conflicted or future-schema spec | Clear error |

## The PR guard (`tests/test_guard.py`)
| Scenario | Verdict |
|---|---|
| No change | pass, 0 tests run |
| Formatting / comments / docstrings | pass, file listed as cosmetic |
| Constant changed | **fail** (violation); rules using it flagged at-risk, others quiet; tests of its readers run |
| Guard weakened | **fail**, reported as one changed rule (before/after), not removed + new |
| Guard deleted / file deleted | **fail** (removed) |
| Permission widened | **fail** |
| New guard added | review (new behaviour for the spec owner) |
| Change in a callee | Caller's rules at-risk with hop distance |
| At-risk rule without tests | Called out as untested |
| Impacted test fails | **fail**, test named |
| Only the impacted module's tests run | e.g. users change → only `test_users.py` |
| Intentional change approved by a spec owner in the PR | pass, attributed |
| PR author approves their own change | **fail** (configurable for solo teams) |
| Approved rule deleted or hand-edited in spec.json | **fail** (tampering) |
| spec.json broken in the PR | **fail** |
| Rename only | no findings |
| Rename that breaks imports | **fail** via re-run tests |
| Function moved to another file | no false "removed" |
| New untracked file | seen (new behaviour + blind spot) |
| Changes in unspecified code | blind spot list |
| No approved spec on base yet | warning, no crash |
| Unknown base ref / not a git repo | Clear error with a CI hint (`fetch-depth: 0`) |
| Test-only changes | Not behaviour changes; the changed tests run |
| JavaScript/Express repo | Permission violation detected; jest command optional |

## Triage, Claude and plans (`tests/test_triage.py`, `tests/test_cli_server.py`)
| Scenario | Expected behaviour |
|---|---|
| Python stack trace | Exact feature and symbol |
| `POST /users/invite` in the text | Route → feature |
| Keywords only | Best feature by BM25 |
| Vague issue / empty description | `no_match`, clarifying questions |
| Jira webhook payload, ADF description, components, comments | Parsed |
| Context pack | Approved rules only (proposed counted, excluded); secrets redacted (AWS, GitHub, API keys, JWT, DB URLs, private keys, password literals); size limit enforced |
| Claude invents files, symbols or rule IDs | Dropped with warnings |
| Messy model output (prose, fences, braces in strings) / no JSON | Parsed / clear error |
| Claude unavailable | Heuristic plan, never blocks |
| Plan not approved by a human | `verify-plan` refuses |
| Diff within the plan, with new tests | pass |
| Out-of-scope file, unplanned approved-rule change | **fail** |
| Planned rule change approved | pass |

## Review UI
| Scenario | Expected behaviour |
|---|---|
| Approve all proposed in a feature, correct + known bug | Written to spec.json with the reviewer's name |
| Missing reviewer, unknown action | 400 |
| Cross-site POST (no custom header) | 403 (CSRF) |
| Foreign Host header | 403 (DNS rebinding) |
