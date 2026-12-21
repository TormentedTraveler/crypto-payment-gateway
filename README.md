# Crypto Payment Gateway

Merchants collect payments from their customers through an open-source crypto wallet
(Bitcoin Core, regtest). The project includes a Next.js merchant dashboard, a REST API, a Selenium test suite and
GitHub Actions CI/CD that deploys to a DigitalOcean droplet with Docker Compose.

**Payment sequence flow:** merchant request → authenticate → customer known, active and has a wallet →
balance ≥ amount + fee → transfer to the merchant's payout address → receipt → confirmed on chain.

| Document | Content |
|---|---|
| [docs/SEQUENCE_FLOW.md](docs/SEQUENCE_FLOW.md) | Mermaid sequence diagrams (onboarding, payment with every branch, confirmation) and the state machine |
| [docs/TEST_STRATEGY.md](docs/TEST_STRATEGY.md) | Test strategy (levels, Selenium design, techniques, environments, risks), sequence diagram |
| [docs/TEST_CASES.md](docs/TEST_CASES.md) | 20 Selenium test cases (steps + expected results), traceability matrix |
| [docs/FLAWS_AND_FIXES.md](docs/FLAWS_AND_FIXES.md) | Audit of the original version: 19 flaws found, how each was fixed, and what is still open |

## What changed in v2

- **No merchant callback service any more.** The gateway keeps its own customer records, and creating a
  customer creates the wallet. Before, every payment called `GET <merchant>/customers/<id>`, served by
  a demo service that was not deployed, so payments failed on the server.
- **Merchant dashboard** (Next.js, `frontend/`): sign up and sign in with email + password, an overview
  with stats, customers, faucet (test networks), new payment, receipt with a live timeline, payment
  history, and a Developers page for API keys. Browser sessions use an HttpOnly cookie, so no
  credential is ever kept in page storage.
- **API keys are for servers only.** A merchant's backend calls the API with `X-API-Key`; people use
  the dashboard. A key is rotated on the Developers page, and the old one stops working at once.
- **Selenium suite** (`e2e/`), API tests, and a GitHub Actions pipeline with deploy.
- Bitcoin fixes: exact amounts (no floats), a balance that counts own unconfirmed change, payout
  addresses generated when missing, a merchant can only charge its own customers. Details are in the
  flaws document.

## Architecture (hexagonal / ports & adapters)

```
app/domain/      entities (Merchant, Customer, Payment), state machine, errors   (no I/O)
app/ports.py     abstractions the core depends on
app/services/    PaymentService + single-purpose components (CustomerRegistry, CustomerVerifier,
                 BalanceChecker, FaucetService, MerchantAuthenticator, ReceiptGenerator)
app/adapters/    Bitcoin Core RPC (+ regtest faucet), mock wallet, SQLite, PostgreSQL
app/services/accounts.py  sign-up / sign-in, scrypt password hashing, sessions, login throttle
app/api/         FastAPI JSON API (no HTML)
app/container.py composition root: the only place concrete classes are chosen
frontend/        Next.js 16 dashboard (App Router, TypeScript, Tailwind). Its /api/* route proxies to
                 the gateway, so the browser talks to one origin and the session cookie stays first-party.
```

```
browser ──► frontend :3000 ──/api/*──► gateway :8000 ──► Bitcoin Core (regtest)
                                              └────────► PostgreSQL
merchant backend ──X-API-Key──► frontend /api/* (or the gateway directly)
```

| Principle | Where |
|---|---|
| **S** | Each component in `services/components.py` does one thing. `PaymentService` only orchestrates. `api/main.py` only does HTTP. |
| **O** | New wallet = new adapter class, `PaymentService` unchanged. Fees are a `FeePolicy` strategy. |
| **L** | `BitcoinCoreWallet` / `MockWallet` and SQLite / PostgreSQL repositories pass the same contract tests. |
| **I** | Wallet split into `WalletLookup`, `BalanceProvider`, `TransferExecutor`, `WalletProvisioner`, `Faucet`. |
| **D** | Services take ports. `container.py` injects the concrete classes. Tests inject fakes. |

Payment states: `CREATED → CUSTOMER_VERIFIED → BALANCE_CONFIRMED → PENDING_CONFIRMATION → COMPLETED`.
Failure endings: `REJECTED` (business refusal) and `FAILED` (technical).

## API

Through the dashboard the same endpoints are under `/api` (e.g. `https://<host>/api/payments`).
"Session" below means the `pgs_session` cookie plus the header `X-Requested-With: pgs-dashboard`
(the CSRF check). Endpoints marked "key or session" accept either.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/signup` | – | `{name, email, password}`: creates the account and starts a session (off when `ALLOW_SIGNUP=false`) |
| POST | `/auth/login` / `/auth/logout` | – / session | Start / end a session. 5 wrong passwords per email lock it for 5 minutes |
| POST | `/admin/merchants` | `X-Admin-Token` | Create a merchant `{name, email?, password?, payout_address?}`. Returns the API key once |
| GET | `/merchant/me` | key or session | Current merchant |
| POST | `/merchant/api-key` | session | Rotate the API key: returns the new one once, the old one stops working |
| POST / GET | `/customers` | key or session | Create a customer (+ wallet) / list them with balances |
| GET / PATCH | `/customers/{id}` | key or session | Details / `{active: bool}` |
| POST | `/customers/{id}/fund` | key or session | Faucet `{amount}`, test networks only (`ENABLE_FAUCET`) |
| POST | `/dev/mine` | key or session | Mine `{blocks}` to confirm transactions, test networks only |
| POST | `/payments` | key or session | Collect a payment. 201 receipt, 200 idempotent replay, or an error |
| GET | `/payments`, `/payments/{id}` | key or session | History / status (promotes to COMPLETED after confirmations) |
| GET | `/health`, `/config` | – | Liveness / dashboard configuration |

Amounts are integers in satoshi. Errors are always `{"error": {"code", "message"}}`:
`UNAUTHORIZED 401`, `INVALID_CREDENTIALS 401`, `CSRF_CHECK_FAILED 403`, `EMAIL_TAKEN 409`,
`TOO_MANY_ATTEMPTS 429`, `VALIDATION_ERROR 400`, `IDEMPOTENCY_CONFLICT 409`, `CUSTOMER_EXISTS 409`,
`CUSTOMER_NOT_FOUND 404`, `WALLET_NOT_FOUND 404`, `CUSTOMER_INACTIVE 403`, `FEATURE_DISABLED 403`,
`INSUFFICIENT_FUNDS 402`, `WALLET_UNAVAILABLE 503`, `TRANSFER_FAILED 502`.

## Run locally

Everything in Docker (Bitcoin Core regtest + PostgreSQL + gateway + dashboard):

```
cp .env.example .env        # then change the secrets
docker compose up -d --build
```

Open http://localhost:3000 and create an account.

Without Docker (mock wallet, no blockchain), in two terminals:

```
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
# bash:        WALLET_BACKEND=mock ENABLE_FAUCET=true ADMIN_TOKEN=secret uvicorn app.api.main:app --port 8000
# PowerShell:  $env:WALLET_BACKEND="mock"; $env:ENABLE_FAUCET="true"; $env:ADMIN_TOKEN="secret"; uvicorn app.api.main:app --port 8000

cd frontend && npm install && npm run dev            # http://localhost:3000 (GATEWAY_URL defaults to :8000)
```

## Tests

```
pytest tests -v                 # unit + API (+ PostgreSQL contract tests if TEST_DATABASE_URL is set)
pytest e2e -v                   # Selenium: starts its own gateway + dashboard (builds it if needed), headless Chrome
pytest e2e/test_sequence_flow.py -v -s   # the sequence-flow script, prints each step + screenshots
E2E_HEADLESS=0 pytest e2e -v    # watch the browser
E2E_BASE_URL=http://<droplet>:3000 E2E_ADMIN_TOKEN=<token> pytest e2e -v   # against a deployment
E2E_REBUILD=1 pytest e2e -v     # rebuild the dashboard first (after frontend changes)

cd frontend && npm run lint && npm run typecheck && npm run build
```

Every run documents itself: each test case screenshots each verified step, and
`e2e/artifacts/steps/index.html` lists all executions with their steps, screenshots and results.
Open it in a browser after a run (or download the `e2e-report` artifact from CI). A failing test also
saves a "FAILED" screenshot and its page HTML in `e2e/artifacts/`.

## Deploy (Docker Compose, Bitcoin Core regtest + PostgreSQL)

On the droplet, the first time:

```
mkdir -p ~/crypto-payment-gateway && cd ~/crypto-payment-gateway
# put .env here: cp .env.example .env and set strong secrets (ADMIN_TOKEN, POSTGRES_PASSWORD
# and DATABASE_URL must match, BITCOIN_RPC_PASSWORD). ENABLE_FAUCET=true only on regtest.
docker compose up -d --build
```

The dashboard is published on port 3000 (`FRONTEND_PORT`). The gateway only listens on the droplet's
localhost; external servers reach the API through the dashboard at `/api/*`. Put HTTPS in front
(e.g. Caddy or nginx) and then set `COOKIE_SECURE=true`.

The database schema upgrades itself on start, and existing merchants and payments are kept. An
existing `customer_<id>` wallet in the node is reused when a customer with that id is created.

## CI/CD (GitHub Actions, `.github/workflows/ci-cd.yml`)

```
push / PR ──► unit & API tests (SQLite + PostgreSQL service)
          └─► dashboard: npm ci, lint, typecheck, build, npm audit
                 ├─► Selenium e2e (headless Chrome, mock wallet, real dashboard build)
                 └─► Docker build of both images + compose check + dashboard→gateway health
push to main ──► deploy: rsync code to droplet (keeps .env & volumes) → docker compose up -d --build
               └─► smoke test /api/health → (optional) Selenium against the droplet
```

Repository secrets (Settings → Secrets and variables → Actions):

| Secret | Example |
|---|---|
| `DROPLET_HOST` | `203.0.113.10` |
| `DROPLET_USER` | `root` (or a user in the `docker` group) |
| `DROPLET_SSH_KEY` | private key whose public key is in the droplet's `~/.ssh/authorized_keys` |
| `DROPLET_URL` | `http://203.0.113.10:3000` (the dashboard) |
| `DROPLET_APP_DIR` | optional, default `~/crypto-payment-gateway` |
| `DROPLET_KNOWN_HOSTS` | optional, output of `ssh-keyscan <host>`; otherwise scanned at deploy time |
| `ADMIN_TOKEN` | only for the optional production Selenium run |

Set the repository variable `RUN_PRODUCTION_E2E=true` to also run the sequence-flow Selenium tests
against the droplet after each deploy. The deploy job uses the `production` environment, so you can
add required reviewers there.

## Known limitations

See "Still open" in [docs/FLAWS_AND_FIXES.md](docs/FLAWS_AND_FIXES.md): no HTTPS yet, the
double-spend lock is per process (one worker), no reconciliation job, and the login throttle is
in memory.
