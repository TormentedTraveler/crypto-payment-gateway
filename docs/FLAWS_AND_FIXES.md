# Audit of the original project: flaws found and what was done

Reviewed version: commit `58b2d90 init`. Severity: **High** = breaks the main flow or loses money/data,
**Medium** = wrong behaviour in realistic cases, **Low** = hygiene / hardening.

| # | Severity | Flaw | Fix |
|---|---|---|---|
| F1 | High | **Every payment depended on an external "merchant callback" service** (`GET <callback_url>/customers/<id>`, served by `demo_merchant.py`). That service was not in `docker-compose.yml`, so on the droplet each payment ended with `MERCHANT_DATA_UNAVAILABLE` after 3 retries (≈1 s of sleeping per request). | Callback removed. The gateway keeps its own customer records (`customers` table, `CustomerRegistry`). Creating a customer also creates its wallet. New flow: authenticate → customer known, active, has a wallet → balance → transfer → receipt. |
| F2 | High | **No way to create or fund customer wallets except by hand** (`scripts/regtest_setup.sh` on the server). The script created wallets with no customer record. | `POST /customers` creates the wallet. A test-network faucet (`ENABLE_FAUCET=true`, regtest/mock only) funds wallets and mines blocks from the UI. The script was removed. |
| F3 | High | **No user interface**: the assignment needs one for the Selenium tests. | Merchant dashboard in Next.js (`frontend/`): sign-up / sign-in, overview, customers, faucet, new payment, receipt with a live timeline, payment history, API keys. |
| F4 | Medium | **Second payment refused until the next block.** `getbalance("*", 1)` counts confirmed coins only. After a payment the change output is unconfirmed, so the balance looked too low even though Bitcoin Core can spend that change. | Balance now uses `getbalances().mine.trusted` (confirmed + own unconfirmed change). |
| F5 | Medium | **Amounts sent to Bitcoin Core as `float`** (`float(Decimal(amount) / SATS)`). | Sent as an exact 8-decimal string (`to_btc()`), which Bitcoin Core accepts. Covered by a unit test. |
| F6 | Medium | **Merchants could charge any wallet in the node.** `customer_id` was only checked against the wallet list, so merchant A could charge merchant B's customer. | Customers belong to one merchant. Another merchant's customer is answered with `CUSTOMER_NOT_FOUND` (it does not reveal that the customer exists). Test: `test_customer_of_another_merchant_is_rejected`. |
| F7 | Medium | **Merchant registration required a payout address.** A merchant without a regtest address could not be registered. | The address is optional; if empty, the gateway creates one in a `payouts` wallet (`new_payout_address`). |
| F8 | Medium | **No way for a merchant to list payments.** Only `GET /payments/{id}` existed. | `GET /payments` (newest first, refreshes confirmations) and `GET /customers`. |
| F9 | Medium | **Mock demo mode lost wallets on restart**, while records stayed in the database. | On start the mock wallet recreates (empty) wallets for stored customers. Test: `test_mock_wallets_survive_restart`. |
| F10 | Medium | **Replay of an in-flight request returned an error body with `null` code and HTTP 200.** | Returns `202` with the current receipt. |
| F11 | Low | **Compiled `.pyc` files and `payments.db` were committed**, and there was no `.gitignore`. | Removed from git. `.gitignore` and `.dockerignore` added. |
| F12 | Low | **`bitcoind` accepted RPC from `0.0.0.0/0`.** The port was not published, but the node would accept any network that reaches it. | `-rpcallowip` limited to private (Docker) ranges. |
| F13 | Low | **Validation errors came back in FastAPI's default 422 format**, unlike every other error. | Unified as `400 {"error":{"code":"VALIDATION_ERROR","message":...}}`. |
| F14 | Low | **No upper bound on `amount`.** | Bounded by 21 M BTC in satoshi (API + service). |
| F15 | Low | **No container health check and no CI.** | `HEALTHCHECK` in the Dockerfile. GitHub Actions: unit + Postgres → Selenium → image → deploy → smoke test. |
| F16 | Low | **The UI keeps the previous merchant's data in the page after logout** (found by Selenium TC-16 while building the UI). | Tables, selects and forms are cleared on logout. |
| F18 | Low | **Faucet amounts below Bitcoin's dust limit** were refused by the node and reported as `503 WALLET_UNAVAILABLE` (found by running Selenium against real regtest). | The faucet requires at least 1 000 sat and answers `400 VALIDATION_ERROR` below that. |
| F19 | Medium | **People signed in with the API key**, the same secret a merchant's server uses for payments, and the first dashboard kept it in `sessionStorage`, where any injected script could read it. Accounts could only be created by an admin. | Email + password accounts (scrypt hashes, public sign-up that `ALLOW_SIGNUP=false` turns off). Server-side sessions in an HttpOnly, SameSite=Strict cookie; only the token's SHA-256 is stored. Cookie-authenticated writes need the `X-Requested-With` header (CSRF). 5 wrong passwords per email lock sign-in for 5 minutes, and an unknown email takes as long as a wrong password. API keys are only for servers and are rotated on the Developers page. |
| F17 | Low | **`crypto.randomUUID()` only works over HTTPS or on localhost**, and the droplet serves plain HTTP. The idempotency-key generator would have crashed there. | Uses `crypto.getRandomValues`, which works everywhere. |

Also hardened: React escapes all rendered text (no HTML injection from customer names). Dashboard
responses send a `Content-Security-Policy`, `X-Frame-Options: DENY`, `nosniff` and `no-referrer`. In
compose the gateway is published only on `127.0.0.1`; the dashboard is the public entry point. A legacy database (old
`merchants.callback_url` column, no `customers` table) is upgraded in place. Test: `SqliteLegacyDatabaseTest`.

## Still open (documented, not fixed)

| Item | Why it is not fixed here | Suggested next step |
|---|---|---|
| **No HTTPS** on the droplet (port 3000 is plain HTTP, so passwords, session cookies and API keys travel in clear text). | Needs a domain name and certificates. | Caddy or Nginx + Let's Encrypt in front of the dashboard, then `COOKIE_SECURE=true`. |
| **Per-process lock** against double spending (`KeyedLocks`). | Correct with the single uvicorn worker that the Dockerfile pins. | `pg_advisory_xact_lock(hashtext(customer_id))` once several workers or instances are needed. |
| **Crash between `transfer()` and saving `tx_id`.** | Needs a reconciliation job. | Background job that matches `PENDING`/`BALANCE_CONFIRMED` payments against `listtransactions`. |
| **Login throttle is in memory** and there is no rate limit on sign-up, `/admin/merchants` or API-key checks. | Correct for the single worker; general rate limits are usually done at the reverse proxy. | Rate limits in Caddy/Nginx, or keep the throttle in PostgreSQL. |
| **No email verification or password reset.** | Needs an email provider. | Signed, expiring reset links sent by email. |
| **`ruimarinho/bitcoin-core:24` image is no longer maintained.** | Changing the node image on a running droplet risks the wallet volume. | Move to a maintained image (e.g. `bitcoin/bitcoin`) and test the volume migration. |
| **Regtest coin supply**: the regtest block reward halves every 150 blocks, so after thousands of "Mine block" clicks the faucet runs dry. | Only matters for a very long-lived demo node. | Reset the `btc` volume. |
