# End-to-end on a real app: Flask tutorial (flaskr)

Source: [pallets/flask examples/tutorial](https://github.com/pallets/flask/tree/main/examples/tutorial) · 27 rules proposed in 0.08s · own test suite: 24 tests

| PR | Kind | flaskr's own tests | SpecGuard | Tests SpecGuard ran | What SpecGuard said |
|---|---|---|---|---|---|
| IDOR: author check deleted | regression | ❌ fail (blocks) | ⛔ blocked | 7/17 | removed: `Rejects when `check_author and post['author_id'] != g.user['id']`: abort 403` |
| Admin backdoor in author check | regression | ✅ pass | ⛔ blocked | 7/17 | violation: `Rejects when `check_author and post['author_id'] != g.user['id']`: abort 403` → `Rejects when `check_author and post['author_id'] != g.user['id'] and (not g.user['username'].startswith('admin'))`: abort 403` |
| Login bypass for a 'debug' user | regression | ✅ pass | ⛔ blocked | 12/17 | violation: `Rejects when `user is None`: error 'Incorrect username.'` → `Rejects when `user is None and username != 'debug'`: error 'Incorrect username.'` |
| Delete no longer requires login | regression | ❌ fail (blocks) | ⛔ blocked | 4/17 | removed: `Requires login_required` |
| Password no longer required | regression | ❌ fail (blocks) | ⛔ blocked | 2/17 | removed: `Rejects when `not password`: error 'Password is required.'` |
| Empty titles allowed on update | regression | ❌ fail (blocks) | ⛔ blocked | 6/17 | removed: `Rejects when `not title`: error 'Title is required.'` |
| Non-author gets 404 instead of 403 | regression | ❌ fail (blocks) | ⛔ blocked | 7/17 | violation: `Rejects when `check_author and post['author_id'] != g.user['id']`: abort 403` → `Rejects when `check_author and post['author_id'] != g.user['id']`: abort 404` |
| Missing post returns 500 (404 check removed) | regression | ❌ fail (blocks) | ⛔ blocked | 7/17 | removed: `Rejects when `post is None`: abort 404` |
| Docs and comments only | benign | ✅ pass | ✅ pass | 0/17 |  |
| Refactor: rename local variable | benign | ✅ pass | ✅ pass | 3/17 |  |
| New feature: /about page | benign | ✅ pass | 🟠 review | 0/17 | new behaviour for review: Exposes GET /about |

- Regressions blocked: own tests **6/8**, SpecGuard **8/8**
- Harmless PRs blocked: own tests 0/3, SpecGuard 0/3
- Median SpecGuard check: 0.51s including selected tests

## Intentional change, approved by a spec owner in the PR

Intentional: generic login error (no user enumeration): verdict **pass**, own tests pass (tests updated in the same PR). intentional_change: Rejects when `user is None`: error 'Incorrect username.'

## Sample PR comment (admin backdoor)

❌ **SpecGuard: approved behaviour is broken**

Checked against **25** approved rules · features impacted: blog · impact-selected tests: 7/17 · failed: 0

### 🔴 Approved behaviour changed (1)

| Rule | Feature | Expected (approved) | Now | Where | Tests |
|---|---|---|---|---|---|
| `R-731d7508fa` | blog | Rejects when \`check_author and post['author_id'] != g.user['id']\`: abort 403 | Rejects when \`check_author and post['author_id'] != g.user['id'] and (not g.user['username'].startswith('admin'))\`: abort 403 | `flaskr/blog.py:54` | 7 selected |

<details><summary>🟢 At risk but covered by passing impacted tests (2)</summary>

- `R-1408c3a548` blog: Rejects when \`post is None\`: abort 404 — Code around this approved rule changed; the rule itself still holds statically.
- `R-f6657484ed` blog: Rejects when \`not title\`: error 'Title is required.' — Depends on changed code (1 call hop(s) away).

</details>

**How to resolve:** fix the code so it matches the approved rule, or, if the change is intended, ask a spec owner to run `specguard approve --rule <id>` and commit `.specguard/spec.json` to this PR.

