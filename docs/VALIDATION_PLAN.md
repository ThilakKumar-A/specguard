# Market validation plan (6 weeks)

**Who it's for:** B2B SaaS, 20–150 engineers, GitHub + Jira, Python or TypeScript backends, money or permission
logic in the code (billing, entitlements, approvals, compliance). Buyer: VP Eng / Head of Platform. Champion: the
staff engineer who owns release quality.

**What we're betting on:** behaviour regressions that the test suite doesn't assert reach production often
enough to hurt. Teams will spend about 2 hours approving an extracted spec to stop them. A deterministic,
evidence-backed gate is worth paying for on top of AI reviewers.

## Hypotheses and how to test them

| # | Hypothesis | Test | Kill / continue threshold |
|---|---|---|---|
| H1 | Extracted rules are good enough to approve | Run `specguard init` on 8–10 design-partner repos; owners review 100 rules each | ≥70% approved or approved after a wording fix; median review time per rule under 20s |
| H2 | It catches real incidents | **Backtest**: take the last 6–12 months of reverts, hotfixes and incident-linked PRs; approve the spec at each PR's base and run `check` | Flags ≥40% of incident PRs that passed CI |
| H3 | Low enough noise to be a required check | 4 weeks in shadow mode on all PRs | Fewer than 5% of PRs blocked wrongly; developers rate comments useful ≥60% of the time |
| H4 | Drift review doesn't become a chore | Track `needs_review` volume per week after merges | Under 10 rules per week per team, cleared within 2 days |
| H5 | They'll pay | Price test after shadow mode | ≥3 of 10 partners sign a paid pilot |

## What to measure in the product

Spec review progress (% reviewed by day 7), blocks per 100 PRs, override rate (the false-positive proxy),
time from block to resolution, intentional-change approvals per week, blind-spot coverage trend, tests
skipped vs a full run, and triage feature-match accuracy against the components engineers set.

## Pricing to test

$25 per active developer per month, or a team plan at $1.5k/month for up to 50 developers. AI features (triage, plans,
plain-language wording) are metered or bring-your-own-key. The anchor: one prevented billing or permission
incident pays for a year.

## Build next, ranked by what the validation needs

1. `specguard backtest` (H2): replay historical PRs automatically. This is the sales demo: "here are the incidents
   it would have stopped on *your* repo".
2. A GitHub App with inline PR comments and a "spec owner approve" button (removes the CLI step).
3. Java/Kotlin and Go scanners, plus SQL migrations and DB constraints as rules.
4. A Jira webhook → triage comment on the issue; agent hand-off (Copilot/Rovo/Claude) with the approved
   plan, then `verify-plan` as a required check on the agent's PR.
5. Claude-proposed rules for logic the static extractor can't express (anchored to symbols, with drift via semantic hash: already supported in the spec store).
