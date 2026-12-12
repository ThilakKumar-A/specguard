❌ **SpecGuard: approved behaviour is broken**

Checked against **28** approved rules · features impacted: invoice, pricing · tests run: 8/11 (impact-selected) · failed: 0

### 🔴 Approved behaviour changed (1)

| Rule | Feature | Expected (approved) | Now | Where | Tests |
|---|---|---|---|---|---|
| `R-dd37609249` | pricing | MAX_DISCOUNT = 0.3 | MAX_DISCOUNT = 0.9 | `app/billing/pricing.py:3` | 8 selected |

### 🟠 At risk: verify (2)

| Rule | Feature | Expected (approved) | Now | Where | Tests |
|---|---|---|---|---|---|
| `R-1a5b22f100` | invoice | Rejects when \`unit_price < 0\`: raises HTTPError 400 'price cannot be negative' | Depends on changed code (2 call hop(s) away). | `app/billing/invoices.py:15` | not_run |
| `R-659901d8be` | invoice | Rejects when \`seats <= 0\`: raises HTTPError 400 'seats must be positive' | Depends on changed code (2 call hop(s) away). | `app/billing/invoices.py:13` | not_run |

**How to resolve:** fix the code so it matches the approved rule, or, if the change is intended, ask a spec owner to run `specguard approve --rule <id>` and commit `.specguard/spec.json` to this PR.
