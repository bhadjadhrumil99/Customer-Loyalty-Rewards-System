# Test plan and results

## Automated tests

Run from the project root:

```bash
python -m unittest discover -s tests -v
```

Tests use a fresh temporary SQLite database for each case.

| Test | Expected result | Automated coverage |
|---|---|---|
| Customer claims a valid code | Points awarded and earn ledger row created | `test_customer_can_claim_code_once` |
| Same code claimed again | Balance does not increase again | `test_customer_can_claim_code_once` |
| Anonymous/customer accesses admin | HTTP 403 | `test_admin_route_requires_admin` |
| Customer requests affordable reward | Points deducted and request pending | `test_reward_request_deducts_points` |
| Claim code from voided batch | Claim rejected, no points awarded | `test_batch_void_prevents_claim` |

## Manual acceptance checklist

1. Register a customer with a valid email and password of at least 8 characters.
2. Log in as the customer and verify the dashboard opens.
3. Log in as admin (created with `flask create-admin`).
4. Add a product and confirm it appears in the batch product selector.
5. Generate a batch of 3 codes. Confirm a CSV downloads with a header and 3 distinct codes.
6. Inspect the SQLite `reward_codes` table. Confirm only digests are stored, not the plaintext CSV values.
7. Claim one CSV code as a customer. Confirm the expected product points are added and the ledger shows an earn entry.
8. Try the same code again from the same or another account. Confirm no second award and an `already_claimed` audit event.
9. Try a random code repeatedly. Confirm invalid attempts are logged and the configured account lock threshold is reached.
10. Make repeated claims from one IP/user. Confirm rate-limited attempts are logged after the configured rolling limit.
11. Void a code batch as admin. Confirm a code from it can no longer be claimed.
12. Add a reward, claim enough points, and request it. Confirm points are reserved and the request is pending.
13. Reject the redemption as admin. Confirm points are refunded and an adjustment ledger row exists.
14. Approve another redemption. Confirm status changes to approved and no refund occurs.
15. Block a customer and confirm the customer cannot log in; unblock and retry.

## Results

- Automated test cases are included in `tests/test_app.py`.
- The test suite is designed to run locally with the pinned dependency ranges in `requirements.txt`.
- Manual acceptance steps are a test procedure, not claimed as executed in the target business environment. Record actual operator/date/result here when performed.
