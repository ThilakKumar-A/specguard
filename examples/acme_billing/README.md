# Demo: a billing app guarded by SpecGuard

A small billing app used to show SpecGuard blocking a change to an approved
business rule.

- `.specguard/spec.json` holds the approved rules and the approved screens (Home, Pricing, Invoice).
- `app/site.py` serves the app's pages (`python -m app.site --port 8000`), so screens can be checked
  on a running build.
- `specguard-workflow.yml` is a sample GitHub Actions workflow. In your own
  repository, place it in `.github/workflows/` to check every pull request.

Try it: change the refund limit check in `app/billing/invoices.py`, then run
`specguard check` from this folder.

Screens: rename the "Upgrade to Pro" button in `app/templates/pricing.html`, start the pages with
`python -m app.site --port 8000`, and run `specguard check --base main --preview-url http://127.0.0.1:8000`.
