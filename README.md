# Payment Gateway Service

Backend service that other services (merchants) call to collect payment from their customers
through an open-source crypto wallet (Bitcoin Core, regtest/testnet).

**Flow:** merchant request → authenticate → customer wallet exists? → ask merchant for customer
data → second wallet request (balance) → transfer → receipt.

## Architecture (hexagonal / ports & adapters)

```
app/domain/      entities, payment state machine, errors          (no I/O)
app/ports.py     abstractions the core depends on
app/services/    PaymentService + small single-purpose components  (core logic)
app/adapters/    Bitcoin Core RPC, mock wallet, HTTP merchant client, SQLite
app/api/         FastAPI endpoints (HTTP only)
app/container.py composition root: the only place concrete classes are chosen
```

## Where SOLID is implemented

| Principle | Where |
|---|---|
| **S** Single Responsibility | `services/components.py`: `CustomerVerifier`, `BalanceChecker`, `ReceiptGenerator`, `MerchantAuthenticator`, `KeyedLocks` each do one thing. `PaymentService` only orchestrates. `api/main.py` only does HTTP. Repositories only persist. |
| **O** Open/Closed | New wallet (Monero, Ethereum) = a new class in `adapters/` implementing the same methods. `PaymentService` is not edited. Fee logic is a `FeePolicy` strategy (`FixedFeePolicy` can be replaced by a dynamic estimator). |
| **L** Liskov Substitution | `BitcoinCoreWallet` and `MockWallet` are interchangeable behind `WalletGateway` (same inputs, same domain errors). `tests/test_payment_service.py::WalletContract` is a shared contract test run against every adapter. |
| **I** Interface Segregation | `ports.py` splits the wallet into `WalletLookup`, `BalanceProvider`, `TransferExecutor`. `CustomerVerifier` receives only `WalletLookup`, `BalanceChecker` only `BalanceProvider`. `WalletGateway` is just their union for adapters. |
| **D** Dependency Inversion | `PaymentService.__init__` takes `PaymentRepository`, `CustomerDataProvider`, `TransferExecutor`... (abstractions). `container.py` injects the concrete classes. Tests inject fakes without patching anything. |

Other patterns: State (payment lifecycle in `domain/models.py`), Adapter (wallets), Strategy (fees), Repository (storage).

## Payment states

`CREATED → CUSTOMER_VERIFIED → CUSTOMER_DATA_RECEIVED → BALANCE_CONFIRMED → PENDING_CONFIRMATION → COMPLETED`
Failure endings: `REJECTED` (business refusal: no wallet, no funds, inactive) and `FAILED` (technical: merchant/wallet down).
Illegal transitions raise `InvalidTransition`.

## API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/admin/merchants` | `X-Admin-Token` | register merchant, returns API key once |
| POST | `/payments` | `X-API-Key` | collect payment, returns receipt (201) or error |
| GET | `/payments/{id}` | `X-API-Key` | status/receipt; promotes to COMPLETED after confirmations |
| GET | `/health` | none | liveness |

Amounts are integers in satoshi (no floats). Repeating a request with the same `idempotency_key`
returns the original result and never charges twice (200 instead of 201).

Error codes: `UNAUTHORIZED 401`, `VALIDATION_ERROR 400`, `IDEMPOTENCY_CONFLICT 409`,
`WALLET_NOT_FOUND 404`, `CUSTOMER_NOT_FOUND 404`, `CUSTOMER_INACTIVE 403`,
`INSUFFICIENT_FUNDS 402`, `MERCHANT_DATA_UNAVAILABLE 502`, `WALLET_UNAVAILABLE 503`, `TRANSFER_FAILED 502`.

## Run the tests (no dependencies)

```
python3 -m unittest discover -s tests -v
```

## Quick demo (no blockchain, mock wallet)

```
pip install -r requirements.txt
python demo_merchant.py &                                   # fake merchant "ABC" on :9000
export WALLET_BACKEND=mock DEMO_SEED=alice=500000 ADMIN_TOKEN=secret
uvicorn app.api.main:app --port 8000 &

curl -s -X POST localhost:8000/admin/merchants -H 'X-Admin-Token: secret' \
  -H 'Content-Type: application/json' \
  -d '{"name":"ABC","callback_url":"http://localhost:9000","payout_address":"bc1qmerchant"}'
# -> copy api_key

curl -s -X POST localhost:8000/payments -H 'X-API-Key: <api_key>' -H 'Content-Type: application/json' \
  -d '{"customer_id":"alice","amount":30000,"currency":"BTC","idempotency_key":"order-0001"}'
```

## Deploy on a VPS with a real open-source wallet (Bitcoin Core regtest)

1. Install Docker on the server, copy this folder, `cp .env.example .env`, set strong secrets.
2. `docker compose up -d --build`   (bitcoind is not exposed publicly, only the gateway on :8000)
3. `./scripts/regtest_setup.sh alice 1.0`   creates and funds wallet `customer_alice`, prints a merchant payout address.
4. Register the merchant (`/admin/merchants`) with that payout address, then call `/payments`.
5. Regtest confirms only when a block is mined; to confirm a payment run `generatetoaddress 1 <addr>` (printed by the script), then `GET /payments/{id}`.
6. Put Nginx/Caddy with HTTPS in front of port 8000 before exposing it.

The Docker/Bitcoin Core part could not be run in my build environment (no network), so treat
`docker-compose.yml` and `scripts/regtest_setup.sh` as untested on first run. The core logic and
tests were executed (17 tests passing). The FastAPI layer was compile-checked only.

## Database: SQLite or PostgreSQL

Storage is behind the `PaymentRepository` / `MerchantRepository` ports. Pick it with one setting:

- `DATABASE_URL` empty -> SQLite file (`DATABASE_PATH`), good for tests and the quick demo.
- `DATABASE_URL=postgresql://user:pass@host:5432/dbname` -> PostgreSQL (`adapters/postgres_repositories.py`).
  Tables are created automatically on startup. `pip install -r requirements-postgres.txt` installs `psycopg`.

`docker compose up` already starts a PostgreSQL 16 container and points the gateway at it (see `.env.example`).
Run the repository contract tests against Postgres with:
`TEST_DATABASE_URL=postgresql://... python -m unittest discover -s tests -v` (skipped when not set).

## Known limitations / next steps

- **Custodial model:** the service controls customer wallets inside the node (a wallet cannot be debited without its key).
- **Locks are per process.** With several instances, replace `KeyedLocks` with a DB or Redis lock. With PostgreSQL the next step is `pg_advisory_lock` per customer instead of the in-process lock.
- **Crash safety:** if the process dies between `transfer()` and saving `tx_id`, reconcile against the wallet's transaction list (a background job is the next step).
- **Refunds (designed, not built):** `POST /payments/{id}/refunds`, new `Refund` entity with `REFUND_PENDING → REFUNDED/REFUND_FAILED`, sum of refunds ≤ original amount, funds flow back from the merchant payout wallet. It plugs in as a new `Refunder` port without changing `PaymentService`.
- **Not included:** webhooks, rate limiting, KYC.
