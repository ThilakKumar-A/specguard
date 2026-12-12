# How competitors handle "will this PR break intended behaviour?"

Research date: December 2026. Sources are listed at the end. Vendor accuracy numbers are self-reported.

## The market in four groups

| Group | Examples | How they handle the problem | Where they fall short |
|---|---|---|---|
| **AI PR reviewers** | CodeRabbit, Greptile, Qodo Merge, GitHub Copilot code review, Graphite (Diamond) | An LLM reads the diff plus repo context and posts comments. Some learn team preferences. | No persistent, human-approved definition of correct behaviour, so every PR is judged from scratch. Output varies between runs, so teams rarely make it a required check. Comments are noisy and say "looks risky", not "rule X changed from A to B". Published accuracy figures are around 40–55% F1 by vendor-run benchmarks. |
| **Spec-driven development** | GitHub Spec Kit, AWS Kiro, Tessl, OpenSpec | You write a spec first, then an agent implements it. | Forward-looking: built for new features, not the large existing codebase. Nothing extracts the spec from existing code, and no PR gate checks later changes against the spec. |
| **Test impact analysis** | Launchable (CloudBees), SeaLights, Appsurify | Pick the subset of tests most likely to fail (ML on history or coverage maps). | Only as good as the existing tests. If no test asserts the rule, the regression ships. It doesn't know which business rule a test protects. |
| **Ticket-to-PR agents** | Copilot coding agent for Jira, Atlassian Rovo Dev / Jira coding agent, Claude agent for Jira, Cursor | Assign an issue, get a draft PR. | The agent reads the ticket, not an approved definition of correct behaviour. No check that the diff stayed within an approved plan. No behaviour-regression gate before merge. These agents increase the number of PRs that need a gate. |

## Head to head on the scenarios we tested

| Scenario | AI reviewers | TIA tools | Spec-driven tools | SpecGuard |
|---|---|---|---|---|
| Constant / threshold changed (10k → 20k) | Might mention it, can't tell whether it was intended | Missed unless a test asserts the boundary | n/a | **Blocks**: shows approved vs now |
| Guard weakened (`amount > paid - refunded` → `amount > paid`) | Sometimes noticed | Missed (tests still pass) | n/a | **Blocks** as a changed rule with before/after |
| Permission widened (`owner` → `owner, member`) | Sometimes noticed | Missed | n/a | **Blocks** |
| Intended behaviour change | Can't distinguish from an accident | n/a | Edit the spec by hand | Spec owner approves in the PR: recorded and attributed. Self-approval blocked |
| Formatting / comments / docstrings | Often comments anyway (noise) | Runs tests anyway | n/a | **Ignored** (semantic hash) |
| File renamed, imports broken | Sometimes noticed | Caught if tests run | n/a | Re-runs tests of moved code, **blocks** on failure |
| New behaviour added | Summarises it | n/a | n/a | Listed for spec review, never silently accepted |
| Code with no spec | n/a | n/a | n/a | Flagged as a blind spot |
| Which tests to run | n/a | ML or coverage-based | n/a | Call graph + approved-rule anchors (62 vs 199 test runs in the benchmark) |
| Jira issue → fix | n/a | n/a | n/a | Approved-spec context pack, redacted, invented paths dropped, then a plan-scope check on the diff |

## Measured (seeded-regression benchmark, `bench/benchmark.py`)

| | Run all tests | File-level test selection | SpecGuard |
|---|---|---|---|
| Regressions caught | 6/13 | 6/13 | **13/13** |
| Harmless PRs blocked | 0/6 | 0/6 | **0/6** |
| Test executions | 199 | 102 | **62** |
| Names the broken business rule | no | no | yes |

We could not run the commercial AI reviewers in this environment, so they are compared qualitatively from
public material, not measured. The benchmark is one small app with seeded mutations: it shows the
mechanism, not a market-wide accuracy figure.

## Where "10x better" is realistic, and where it isn't (yet)

* **Realistic now:** catching behaviour regressions that the test suite doesn't assert (2× more on the
  benchmark, with no false blocks). Time to answer "which business rule did this PR break?" drops from a
  manual investigation to a line in the PR comment. Fewer tests run per PR. A deterministic result you can
  make a required check, which LLM reviewers can't offer.
* **Not yet:** language breadth (Python and JS/TS only), rules held in SQL, config or UI, and spec quality on
  large messy codebases. These have to be proven with design partners.
* **Positioning:** sit alongside AI reviewers and coding agents rather than replace them. *"Copilot or Rovo
  writes the PR, CodeRabbit comments on it, SpecGuard decides whether it breaks what your business agreed to."*

## Sources

* AI code review landscape and benchmarks: [DEV: state of AI code review 2026](https://dev.to/rahulxsingh/the-state-of-ai-code-review-in-2026-trends-tools-and-whats-next-2gfh), [DEV: CodeRabbit vs Greptile vs Diamond](https://dev.to/pickuma/ai-code-review-tools-compared-coderabbit-greptile-and-diamond-in-2026-h74), [DEV: what catches bugs vs fakes confidence](https://dev.to/kunal_d6a8fea2309e1571ee7/ai-code-review-tools-2026-compared-what-catches-bugs-vs-what-fakes-confidence-378f), [Greptile blog](https://www.greptile.com/blog/best-ai-code-review-tools)
* Spec-driven development: [Martin Fowler: Kiro, spec-kit and Tessl](https://www.martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html), [InfoWorld: four tools for spec-driven development](https://infoworld.com/article/4171332/four-cutting-edge-tools-for-spec-driven-development.html), [MarkTechPost: 9 SDD tools](https://www.marktechpost.com/2026/05/08/9-best-ai-tools-for-spec-driven-development-in-2026-kiro-bmad-gsd-and-more-compare/)
* Test impact analysis: [Launchable: predictive test selection](https://launchableinc.com/predictive-test-selection), [CloudBees: PTS vs TIA](https://www.cloudbees.com/blog/predictive-test-selection-vs-test-impact-analysis)
* Ticket-to-PR agents: [GitHub changelog: Copilot coding agent for Jira](https://github.blog/changelog/2026-03-05-github-copilot-coding-agent-for-jira-is-now-in-public-preview/), [Atlassian: Rovo Dev in Jira](https://www.atlassian.com/blog/announcements/rovo-dev-in-jira), [Atlassian: generate code from a work item](https://support.atlassian.com/rovo/docs/generate-code-from-a-work-item-in-jira/), [Atlassian: Claude agent for Jira](https://www.atlassian.com/blog/company-news/claude-agent-for-jira)
