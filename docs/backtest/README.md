# Backtest on real open-source repos: would SpecGuard have blocked PRs that were later reverted?

`specguard backtest` replays past PRs against the approved spec as of each PR's base. It finds reverted PRs from git history on its own (`git revert` messages, GitHub's Revert button, reverts of a branch commit inside a PR merge) and compares them with a **control group** of ordinary PRs from the same period that were never reverted.

Repos: [encode/starlette](starlette.md) (Python), [encode/httpx](httpx.md) (Python), [expressjs/express](express.md) (JS). None had a SpecGuard spec, so each base was scanned and **every extracted rule approved**. That is stricter than a human review would be. Tests were not run (spec engine only). Every block below was read by hand.

## Results

| | Reverted PRs | Control PRs (never reverted) |
|---|---|---|
| Replayed | 20 | 51 |
| Would have blocked | 3 (15%) | 11 (22%) |
| Sent to review (unverified at-risk rules) | 5 | 22 |
| Passed | 12 | 18 |
| Errors | 0 | 0 |

Median time per PR was 0.7–2.3s, including checking out the base commit, building the spec and running the check.

## What the blocks were, judged by hand

| Block | Real behaviour change? |
|---|---|
| **express** "remove old OPTIONS default response" (reverted) | ✅ **Exactly the reason it was reverted**: flagged the removed `OPTIONS` default handling |
| httpx "Use Python 3.8 asyncio.Stream" (reverted) | ✅ removed the `start_tls` guard; the revert was about the stream rewrite as a whole |
| starlette "Allow staticfiles to follow symlinks outside directory" (reverted) | ⚠️ right PR, wrong reason: flagged `os.path.isdir → Path.is_dir()` (equivalent), not the path-containment change |
| 8 control PRs (Vary headers, Range on non-GET, env quote stripping, gzip exclusions, socks5h scheme accepted, 3× `verify`/SSL semantics) | ✅ real behaviour changes that a spec owner should sign off |
| 3 control PRs (private helper renamed while moved, header helper moved, `trimRight → trimEnd`) | ⚠️ noise: equivalent code |

**10 of 14 blocks (71%) pointed at a real change in approved behaviour, and 4 were noise.**

## The honest conclusion

1. **SpecGuard does not predict which PRs will be reverted.** On these libraries, reverted PRs were blocked no more often than ordinary ones (15% vs 22%). The revert reasons were mostly outside any behaviour spec: Python-version compatibility, ecosystem breakage, CI and dependency bumps, maintainer second thoughts.
2. **What it reliably does: no change to approved behaviour merges without a named owner's sign-off**, and 71% of the stops point at a real behaviour change, with before → after in plain text.
3. Libraries are a hard case. Nearly every merged PR there *is* an intentional behaviour change. Product codebases have business rules: permissions, limits, pricing, validation. The [flaskr e2e](../E2E_FLASKR.md) shows that case: 8/8 regressions blocked vs 6/8 for the app's own tests, with 0 harmless PRs blocked.

**What to tell prospects:** don't pitch "it would have caught your reverts". Pitch "every change to behaviour you approved needs an owner's sign-off, and the PR says exactly which rule changed". Then prove it on *their* history with PRs linked to their own incidents:

```bash
specguard backtest --commit <incident PR merge sha> --commit <another> --out incidents.md
specguard backtest --reverted 30 --controls 30 --tests --out reverts.md   # --tests needs the app's deps installed
```

## Fixed because of this run (with tests)

* Express route paths with regex characters (`/api/*`, `/user/:id/:op?`, `/a+b`) crashed route matching (`PatternError`): literal text is now escaped and optional segments supported.
* JS files under `test/`, `tests/`, `spec/`, `e2e/` were scanned as product code (routes declared in tests became rules).
* Type annotations on assignments (`x: Lifespan = f()`) changed rule fingerprints.
* Reverts of commits from maintenance branches were mapped to huge `Merge branch '…'` commits; only PR merges count now.

## Known limits

* A block on a reverted PR is not proof SpecGuard found *the reason* for the revert. The report lists the rules involved so a person can judge.
* No equivalence for renamed private helpers, `os.path` vs `pathlib`, or JS aliases like `trimRight`/`trimEnd`.
* Path-containment checks written as `continue` or `return None` aren't extracted as guards (the Starlette symlink case).
* Without `--tests`, "at risk" rules can't be verified, so they go to review. Old commits rarely install with today's dependencies, so tests were off here.
* Needs full history. Blobless clones (`git clone --filter=blob:none`) work and are fast. Shallow clones are refused.
