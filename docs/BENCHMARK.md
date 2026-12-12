# Benchmark: seeded regressions on the demo billing app

13 PRs that break an approved business rule, 6 harmless PRs. The demo's own test suite (11 tests) is typical: decent coverage, with gaps.

## Regressions (should be blocked)

| PR | Run all tests (tests run) | File-level test selection | SpecGuard | SpecGuard says |
|---|---|---|---|---|
| Enterprise threshold raised 10k -> 20k | ❌ missed (11) | ❌ missed (9) | ✅ caught (8) | violation: expected `ENTERPRISE_THRESHOLD = 10000` |
| Refund limit ignores earlier refunds | ❌ missed (11) | ❌ missed (4) | ✅ caught (1) | violation: expected `Rejects when `amount > inv.amount - inv.refunded`: raises HTTPError 400 'refund exceeds remaining balance'` |
| Refunds opened to members | ❌ missed (11) | ❌ missed (4) | ✅ caught (1) | violation: expected `Requires require_role('owner')` |
| Zero-seat invoices allowed | ✅ caught (11) | ✅ caught (4) | ✅ caught (4) | removed: expected `Rejects when `seats <= 0`: raises HTTPError 400 'seats must be positive'` |
| Volume discount 10% -> 12% | ✅ caught (11) | ✅ caught (9) | ✅ caught (8) | violation: expected `When `seats >= 50`: discount = 0.1` |
| Pro seat limit 50 -> 500 | ❌ missed (11) | ❌ missed (2) | ✅ caught (2) | violation: expected `SEAT_LIMITS = {'starter': 5, 'pro': 50, 'enterprise': 10000}` |
| German VAT 19% -> 16% | ✅ caught (11) | ✅ caught (9) | ✅ caught (6) | violation: expected `EU_VAT = {'DE': 0.19, 'FR': 0.2, 'NL': 0.21}` |
| Paid invoices can be paid again | ❌ missed (11) | ❌ missed (4) | ✅ caught (1) | violation: expected `Rejects when `inv.status != 'draft'`: raises HTTPError 409 'only draft invoices can be paid'` |
| Email validation dropped | ✅ caught (11) | ✅ caught (2) | ✅ caught (2) | removed: expected `Rejects when `'@' not in email`: raises HTTPError 400 'invalid email'` |
| Discount cap 30% -> 5% | ✅ caught (11) | ✅ caught (9) | ✅ caught (8) | violation: expected `MAX_DISCOUNT = 0.3` |
| Negative prices allowed | ❌ missed (11) | ❌ missed (4) | ✅ caught (4) | violation: expected `Rejects when `unit_price < 0`: raises HTTPError 400 'price cannot be negative'` |
| Rename module, imports not updated | ✅ caught (1) | ✅ caught (2) | ✅ caught (2) | impacted test failed: `tests/test_users.py::test_invalid_email` |
| Invoice pay opened to all roles | ❌ missed (11) | ❌ missed (4) | ✅ caught (1) | removed: expected `Requires require_role('owner', 'billing_admin')` |

## Harmless PRs (should pass)

| PR | Run all tests | File-level test selection | SpecGuard verdict |
|---|---|---|---|
| Docstrings and comments | ✅ allowed | ✅ allowed (9) | ✅ allowed: pass (0) |
| Reformat code | ✅ allowed | ✅ allowed (9) | ✅ allowed: pass (0) |
| Rename module (imports updated) | ✅ allowed | ✅ allowed (2) | ✅ allowed: pass (2) |
| Refactor with same behaviour | ✅ allowed | ✅ allowed (9) | ✅ allowed: review (5) |
| Add logging | ✅ allowed | ✅ allowed (2) | ✅ allowed: review (2) |
| Test-only change | ✅ allowed | ✅ allowed (5) | ✅ allowed: pass (5) |

## Summary

| | Run all tests | File-level selection | SpecGuard |
|---|---|---|---|
| Regressions caught | 6/13 | 6/13 | **13/13** |
| Harmless PRs blocked | 0/6 | 0/6 | **0/6** |
| Test executions | 199 | 102 | **62** |
| Explains *which business rule* broke | no | no | **yes** |

SpecGuard median check time: 0.27s (includes running the selected tests).

Caveat: one small demo app with seeded mutations; this shows the mechanism, it is not a market-wide accuracy claim. Repeat on design-partner repos before quoting numbers.
