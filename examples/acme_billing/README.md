# Demo: a billing app guarded by SpecGuard

A small billing app used to show SpecGuard blocking a change to an approved
business rule.

- `.specguard/spec.json` holds the approved rules.
- `specguard-workflow.yml` is a sample GitHub Actions workflow. In your own
  repository, place it in `.github/workflows/` to check every pull request.

Try it: change the refund limit check in `app/billing/invoices.py`, then run
`specguard check` from this folder.
