# Suggested commit history

The delivered ZIP contains source files but is not itself a Git repository. Initialize Git and create the following logical commits to preserve a useful history.

```text
1. docs: add project scope, assumptions and setup guide
2. feat: add Flask app configuration and SQLite schema
3. feat: add customer registration login and role-based sessions
4. feat: add secure code batch generation and CSV export
5. feat: implement atomic code claims and fraud attempt logging
6. feat: add points ledger and customer reward redemption
7. feat: add admin dashboard for products batches rewards and customers
8. test: add automated Flask and SQLite workflow tests
9. docs: add architecture AI log test plan and security notes
```

To start:

```bash
git init
git add .
git commit -m "docs: add initial project documentation"
```

Then stage and commit feature groups as you implement/review them. Do not add `.env`, database files, generated code CSVs, or real secrets to Git.
