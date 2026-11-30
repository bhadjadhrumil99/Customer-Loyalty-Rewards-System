# Assumptions and scope decisions

1. **Single manufacturer / loyalty program:** one business operates this installation; multi-tenant support is not required.
2. **Box code value:** each product has a fixed integer `points_per_box`. Every successfully claimed code from a batch awards that product's configured value.
3. **Code format:** codes are generated with Python's cryptographically secure `secrets` module. Codes are case-insensitive and normalized to uppercase. A 24-character URL-safe uppercase subset is exported.
4. **Code storage:** only a SHA-256 digest of `CODE_PEPPER + normalized_code` is stored. The pepper is kept outside source control. Plaintext is returned only in the one-time CSV response.
5. **Code uniqueness:** the database unique constraint on `code_hash` prevents duplicates. A batch-generation collision aborts the transaction; the admin can retry.
6. **Batch voiding:** voiding a batch also voids all its codes, including already-claimed codes for future audit purposes. It does not claw back points already awarded. A production business policy should decide whether clawbacks are ever appropriate.
7. **Single-code voiding:** administrators must enter the exact original code; because only its hash is stored, the app cannot display or recover a code later.
8. **Points:** points are integer units. Earns, spends, and refunds are recorded in an append-only-style ledger. `users.points_balance` is a transactionally maintained cached balance for fast display, not the authoritative history.
9. **Redemption accounting:** points are deducted when a request is submitted (reserved). Approval leaves the deduction in place; rejection refunds points through a positive adjustment ledger entry.
10. **Redemption fulfilment:** actual delivery/fulfilment happens outside this demo. Admin approval means the business accepts the request, not that a courier or payment system has completed it.
11. **Lockout policy:** five invalid code attempts lock the account for 30 minutes. Login invalid attempts use the same threshold. Administrators can also block/unblock customer accounts; unblocking does not reset invalid-attempt counters.
12. **Rate limit:** a combined per-user OR per-IP limit of 10 claim attempts per rolling hour is used. The attempt itself is logged, including rate-limited attempts.
13. **Suspicious activity:** invalid, rate-limited, and duplicate claims are shown as flagged events. More advanced anomaly detection (device fingerprinting, geo-velocity, shared-account graphs) is outside scope.
14. **Authentication:** bcrypt hashes passwords. The first admin is provisioned through a CLI command using environment variables; public admin registration is not allowed.
15. **Frontend:** server-rendered HTML templates with CSS and a small JavaScript confirmation helper; no frontend framework is needed.
16. **Database:** SQLite with foreign keys and serialized write transactions is selected for a small single-instance deployment. PostgreSQL is recommended if concurrent writes or multiple application instances become significant.
17. **Identity and email:** email is used as the unique login identity; email verification, password reset, and transactional email are not implemented.
18. **Scanning:** customers can type a code; mobile camera/QR/barcode scanning is not included. The code is designed to be entered manually or later wired to a scanner.
19. **Currency / reward catalogue:** reward cost is represented in points. Cash value, tax, shipping, inventory, expiry dates, and geographic eligibility are not modelled.
20. **Privacy:** customer name/email and claim IP are retained in the local database for account operations and fraud review. A production deployment needs a privacy notice, retention schedule, deletion process, and applicable legal review.
21. **Admin actions:** admin operations are protected by role checks, but CSRF protection and detailed admin audit events should be added before production.
22. **Secrets:** `.env.example` contains placeholders only. Real secrets and database files are excluded by `.gitignore`.
