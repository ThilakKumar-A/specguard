# Screen checks

Backend rules say what the code must do. Screens say what a user must **see**. SpecGuard opens the
pages of your pull request's preview build (Vercel, Netlify, Render, or anything with a URL) in a
headless browser and checks each screen against the spec. The result goes into the same PR comment
as the backend rules:

```
❌ SpecGuard: a screen no longer matches the spec

🔴 Screens on the preview build: 1 broken, 1 matches spec
| Screen  | Page        | Result           | What broke                          | Why checked                          |
| Pricing | /pricing    | 🔴 broke         | Button "Upgrade to Pro" is missing  | app/templates/pricing.html changed   |
| Invoice | /invoices/7 | ✅ matches spec  |                                     | app/billing/pricing.py changed       |
```

## 1. Describe your screens

Screens live in `.specguard/spec.json`, next to the rules, under `"screens"`. Add them with the CLI
(or edit the JSON by hand):

```bash
specguard screens add --name "Pricing" --path /pricing \
  --file "app/templates/pricing.html" --file "app/users/accounts.py" \
  --title "Pricing" --text "Up to 50 seats" --button "Upgrade to Pro" \
  --link "Contact sales" --element "#plans" --absent "Something went wrong"
specguard screens list
specguard screens check --url http://localhost:8000     # try them on your running app
git add .specguard && git commit -m "Approve the pricing screen"
```

The result in the spec file:

```json
"screens": [
  {
    "name": "Pricing",
    "path": "/pricing",
    "files": ["app/templates/pricing.html", "app/users/accounts.py"],
    "expect": {
      "title": "Pricing",
      "text": ["Up to 50 seats"],
      "buttons": ["Upgrade to Pro"],
      "links": ["Contact sales"],
      "elements": ["#plans"],
      "absent_text": ["Something went wrong"]
    }
  }
]
```

| Field | Meaning |
|---|---|
| `name` | Unique name, shown in the PR comment. Required. |
| `path` | Page address on the preview, starting with `/`. May include a query (`/search?q=tea`). Required. |
| `files` | Globs of the source files that draw this screen (`app/billing/**`, `web/src/pages/Pricing.tsx`). Optional, see below. |
| `expect.title` | Text the page title must contain. |
| `expect.text` | Text that must be visible on the page. |
| `expect.buttons` | A visible button whose label contains this text (`<button>`, `input[type=submit]`, `role=button`; `aria-label` counts). |
| `expect.links` | A visible link whose label contains this text. |
| `expect.elements` | CSS selectors; at least one matching element must be visible. |
| `expect.absent_text` | Text that must **not** be visible (error banners, placeholder text). |
| `expect.status` | HTTP status of the page. Default: anything below 400 passes. |
| `wait_for` | CSS selector to wait for before checking, for pages that load data. |

Text matching ignores upper/lower case and extra spaces. Hidden elements (`display: none`,
`hidden`, `aria-hidden`) do not count. SpecGuard gives a slow page up to 3 extra seconds for missing
items to appear before it calls them missing.

Keep expectations about what matters to the business (the price, the Refund button, the legal
notice), not about layout details. Then design changes pass, and real breaks do not.

## 2. Which screens a pull request checks

`specguard check --screens changed` (the default):

1. A screen is checked when a file changed in the PR matches one of its `files` globs.
2. A screen with no `files` cannot be linked to code, so it is checked on **every** PR.
3. A screen that was added or changed in this PR's spec is checked.

Files in `exclude` (from `.specguard/config.json`) never pick screens. The comment lists the screens
that were not checked. Use `--screens all` to check every screen (good for a nightly run), or
`--screens none` to skip them.

Tip: list shared files, like a layout template or a design-system package, on every screen that uses
them. A change there then re-checks all of them.

## 3. Run it on pull requests

### GitHub Action, preview URL known up front

```yaml
name: SpecGuard
on: pull_request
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
      - uses: ThilakKumar-A/specguard@main
        with:
          preview-url: https://my-app-pr-${{ github.event.number }}.onrender.com
          preview-wait: "600"      # wait up to 10 minutes for the deploy
```

### Vercel or Netlify (wait for the deploy, then check)

Vercel and Netlify tell GitHub when a preview is ready with a `deployment_status` event. Run SpecGuard
on that event and pass the URL it carries. The Action finds the PR for the commit by itself.

```yaml
name: SpecGuard screens
on: deployment_status
permissions:
  contents: read
  pull-requests: write
  deployments: read
jobs:
  specguard:
    if: github.event.deployment_status.state == 'success' && github.event.deployment.environment != 'Production'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.deployment.sha }}
          fetch-depth: 0
      - uses: ThilakKumar-A/specguard@main
        with:
          preview-url: ${{ github.event.deployment_status.environment_url || github.event.deployment_status.target_url }}
          # Vercel previews behind "Deployment Protection": add a bypass secret
          preview-headers: |
            x-vercel-protection-bypass: ${{ secrets.VERCEL_AUTOMATION_BYPASS_SECRET }}
```

Keep your normal `pull_request` SpecGuard workflow for the backend rules. Both update the same PR
comment.

### Action inputs

| Input | Default | Meaning |
|---|---|---|
| `preview-url` | empty | Preview build to check screens on. Empty: backend rules only. |
| `preview-headers` | empty | Extra headers, one `Name: value` per line. Use secrets. Never printed. |
| `preview-wait` | `300` | Seconds to wait for the preview to answer. |
| `screens` | from config (`changed`) | `changed`, `all` or `none`. |
| `base` | the PR's base branch | Ref to compare with. |
| `working-directory` | `.` | Folder of the repo. |
| `run-tests` | `true` | Run the impacted tests of the app. |
| `requirements` | `requirements.txt` | Installed before tests, when present. |
| `install` | this action's own copy | Or a pip spec, like `specguard[screens]==0.2.0`. |
| `comment` | `true` | Post or update one PR comment. |
| `pr-number` | the event's PR | PR to comment on. |

Outputs: `verdict` (`pass`, `review`, `fail`) and `report` (path of the Markdown report). Screenshots
of broken screens are uploaded as the `specguard-screenshots` artifact.

### Any other CI

```bash
pip install "specguard[screens]" && playwright install --with-deps chromium
specguard check --base origin/main --preview-url "$PREVIEW_URL" --preview-wait 300 \
  --screenshots shots/ --out specguard.md
```

`--preview-header 'Name: value'` (repeatable) or `$SPECGUARD_PREVIEW_HEADERS` (one per line) adds
headers. `$SPECGUARD_PREVIEW_URL` works instead of `--preview-url`.

## 4. Settings

In `.specguard/config.json`:

```json
"screens": {
  "mode": "changed",
  "driver": "auto",
  "timeout_s": 30,
  "wait_s": 0,
  "blocking": true,
  "unreachable_blocks": false
}
```

* `driver`: `playwright` (headless Chromium), `http` (reads the HTML only: fast, no JavaScript), or
  `auto` (the browser when installed, else HTML with a warning in the comment).
* `blocking`: a broken screen fails the check (exit code 1). Set `false` to only report it.
* `unreachable_blocks`: when the preview never answers, the comment says the screens could not be
  checked, and the check does not fail, unless this is `true`.

## 5. Intended changes

When a PR changes a screen on purpose, update the screen in the same PR (`specguard screens add` with
the same name replaces it). The PR is then checked against the new expectations and the comment lists
the screen under "Screen expectations changed in this PR", so a spec owner can review it. Protect
`.specguard/` with CODEOWNERS so only spec owners can approve those changes.

## Limits today

* One fixed URL per screen. Pages that need sign-in, or a record that exists only in production,
  need a seeded preview (a demo account, or public demo data) or a bypass header.
* Checks what is visible on load (plus `wait_for`). It does not click through flows yet.
* Text and selectors only: it does not compare pixels.
