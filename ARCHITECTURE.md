# Architecture

## Stack choice

| Layer | Technology | Reason |
|---|---|---|
| UI | HTML5 templates | Accessible, browser-native pages with no build step |
| Styling | CSS3 | Responsive layout without a CSS framework dependency |
| Small interactions | Vanilla JavaScript | Confirmation before destructive batch voiding |
| Backend | Python + Flask | Lightweight routing, sessions, CLI setup and test client |
| Database | SQLite | Simple local deployment, transactions, constraints, no separate DB server |
| Password hashing | bcrypt | Purpose-built adaptive password hashing |
| Code generation | Python `secrets` | Cryptographically secure random generation |
| Code digest | SHA-256 + server pepper | No plaintext code stored in database |

## Application flow

```mermaid
flowchart TD
    A[Customer opens website] --> B{Registered?}
    B -- No --> C[Register]
    C --> D[Login]
    B -- Yes --> D
    D --> E[Customer dashboard]
    E --> F[Enter box code]
    F --> G[Rate limit + attempt log]
    G --> H{Valid, active, unclaimed?}
    H -- No --> I[Reject / flag / lock when threshold reached]
    H -- Yes --> J[Atomic claim transaction]
    J --> K[Append earn ledger entry]
    K --> L[Update cached points balance]
    L --> M[View rewards and history]
    M --> N[Request redemption]
    N --> O[Reserve points + pending request]
    O --> P[Admin reviews request]
    P --> Q{Decision}
    Q -- Approve --> R[Mark approved]
    Q -- Reject --> S[Refund points + adjustment ledger]
```

## Admin code lifecycle

```mermaid
flowchart LR
    A[Admin creates product] --> B[Generate batch]
    B --> C[Generate secure random codes]
    C --> D[Hash and store code digests]
    C --> E[One-time CSV download]
    E --> F[Print and insert into boxes]
    D --> G[Customer claim]
    G --> H[Unique digest + conditional update]
    I[Admin void batch/code] --> J[Claim becomes invalid]
```

## Data model

- `users`: customer/admin identity, bcrypt hash, account state, cached points balance.
- `products`: product catalogue and points awarded per box.
- `code_batches`: named batch associated with one product.
- `reward_codes`: unique code digest, batch, claim owner/time, void flag.
- `claim_attempts`: user, IP, timestamp, result and a non-sensitive last-four hint.
- `ledger`: signed points entries (`earn`, `spend`, `adjustment`) with description/reference.
- `rewards`: reward catalogue and points cost.
- `redemptions`: customer reward request, reserved point cost, status and reviewer.

```mermaid
erDiagram
    USERS ||--o{ LEDGER : has
    USERS ||--o{ REWARD_CODES : claims
    USERS ||--o{ REDEMPTIONS : requests
    PRODUCTS ||--o{ CODE_BATCHES : configured_for
    CODE_BATCHES ||--o{ REWARD_CODES : contains
    REWARDS ||--o{ REDEMPTIONS : selected_in
    USERS ||--o{ CLAIM_ATTEMPTS : generates
    USERS {
      int id PK
      string email UK
      string password_hash
      string role
      int points_balance
      int is_blocked
    }
    PRODUCTS {
      int id PK
      string name
      string sku UK
      int points_per_box
    }
    CODE_BATCHES {
      int id PK
      int product_id FK
      string name
      int is_void
    }
    REWARD_CODES {
      int id PK
      string code_hash UK
      int batch_id FK
      int claimed_by FK
      string claimed_at
    }
    LEDGER {
      int id PK
      int user_id FK
      int points
      string entry_type
      string created_at
    }
    REWARDS {
      int id PK
      string name
      int points_cost
    }
    REDEMPTIONS {
      int id PK
      int user_id FK
      int reward_id FK
      int points_cost
      string status
    }
```

## Important consistency and security controls

- All SQL values are passed as bound parameters; no user-controlled SQL fragments are built.
- SQLite foreign keys are enabled on every connection.
- `BEGIN IMMEDIATE` serializes write transactions for claim and redemption flows.
- Claim updates include `claimed_by IS NULL`; only one concurrent transaction can win.
- `reward_codes.code_hash` has a unique constraint.
- Ledger insert and balance update occur in the same transaction.
- bcrypt is used for passwords; random codes use `secrets`.
- Session cookies are HttpOnly and SameSite=Lax; enable Secure cookies under HTTPS.
- Role decorators guard admin routes.
- Do not expose Flask debug mode in production.

## Deployment shape

For a small deployment: one Flask application process group with a persistent local SQLite volume, HTTPS reverse proxy, and protected environment secrets. SQLite is not shared across ephemeral containers. Use PostgreSQL and a distributed rate limiter when scaling horizontally.
