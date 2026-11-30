# AI interaction log

This log records representative design prompts and review corrections during development. The entries are examples of the engineering process for this project.

## 1. Initial requirements decomposition
**Prompt:** “Design a customer loyalty system for a factory selling products in boxes. Include unique one-time codes, customer accounts, points, rewards, fraud prevention, and an admin dashboard.”

**Outcome:** Requirements were separated into customer, admin, code lifecycle, ledger, security, and reporting modules. A relational data model was selected.

## 2. Stack constraint
**Prompt:** “Use only HTML, CSS, JavaScript, Python, Flask, and SQLite.”

**Outcome:** Used Flask/Jinja templates, vanilla CSS/JS, Python backend, SQLite persistence. bcrypt and python-dotenv are supporting Python packages for the explicit security requirements.

## 3. Code generation and storage
**Prompt:** “Generate batches of unique unguessable codes and export a CSV, but never store plaintext codes.”

**Outcome:** Python `secrets` creates codes; SHA-256 digests with a server-side pepper are stored. Plaintext appears only in the generated CSV response.

## 4. AI was wrong — trusting a read-then-write claim check
**Initial incorrect suggestion:** A naive implementation could `SELECT` whether a code is unclaimed and then later `UPDATE` it, without a transaction or conditional update.

**How it was noticed:** Two customers could read the same unclaimed row before either write, potentially both receiving points.

**Fix:** Use `BEGIN IMMEDIATE`, then `UPDATE ... WHERE claimed_by IS NULL AND is_void=0`; check `rowcount == 1`. The code hash also has a unique database constraint. The points ledger and balance update are in the same transaction.

## 5. AI was wrong — keeping only a points balance
**Initial incorrect suggestion:** Store a single editable `points_balance` field and subtract from it on redemption.

**How it was noticed:** A balance alone cannot explain when points were earned/spent, support reconciliation, or record refunds.

**Fix:** Added a `ledger` table with signed earn/spend/adjustment entries. Balance changes are transactional and every redemption rejection creates a refund ledger entry. The balance is explicitly documented as a cached value.

## 6. Fraud controls and audit trail
**Prompt:** “Rate limit claims per user and IP, lock accounts after repeated invalid attempts, and log every attempt.”

**Outcome:** Added `claim_attempts`, rolling-hour user/IP rate checks, invalid-attempt counters, account lock state, and a dashboard list of suspicious outcomes.

## 7. AI was wrong — voiding batch without its codes
**Initial incorrect suggestion:** Mark only the batch as void and leave code-level state unchanged without joining the batch state during claim validation.

**How it was noticed:** A claim route that checked only the code row could continue to accept codes from a voided batch.

**Fix:** Claim validation joins the batch and rejects a code when either the code or batch is void. Batch voiding also marks all child codes void for clear administrative reporting.

## 8. Test-driven review
**Prompt:** “Provide automated tests for one-time claims, duplicate claims, admin access, redemptions, and void batches.”

**Outcome:** Added Flask test-client tests using a temporary SQLite database and isolated code pepper. Tests assert that points are not awarded twice, non-admins cannot access admin routes, redemption deductions are applied, and void batches cannot be claimed.

## 9. Production-readiness review
**Prompt:** “Document security gaps and assumptions rather than implying the demo is production-ready.”

**Outcome:** Documented CSRF, email verification, password reset/change, MFA, privacy retention, HTTPS, edge rate limiting, fulfilment, and scaling as follow-up work. `.env.example` contains placeholders only.
