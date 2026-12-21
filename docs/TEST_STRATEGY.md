# Test Strategy: Crypto Payment Gateway

## 1. Purpose and scope

The goal is to show that the gateway's **payment sequence flow** works end to end through the user
interface. It should also fail safely: no money moves on a rejection, and a request is never charged twice.

**In scope**

- Merchant dashboard (Next.js web UI, served by its own container) and the REST API behind it, reached
  through the dashboard's `/api` proxy.
- The payment flow and its state machine. The full diagrams (onboarding, payment with all `alt`
  branches, confirmation, state machine) are in [SEQUENCE_FLOW.md](SEQUENCE_FLOW.md). Overview:

```mermaid
sequenceDiagram
    actor M as Merchant (browser)
    participant UI as Dashboard (Next.js)
    participant GW as Gateway API
    participant DB as Database
    participant W as Wallet (Bitcoin Core / mock)
    M->>UI: Pay (customer, amount, idempotency key)
    UI->>GW: POST /payments  (session cookie; a merchant server sends X-API-Key)
    GW->>GW: authenticate merchant
    GW->>DB: idempotency key seen? → replay original (200)
    GW->>DB: store payment CREATED
    GW->>DB: customer belongs to merchant & active?
    GW->>W: wallet exists?
    Note over GW: CUSTOMER_VERIFIED
    GW->>W: get balance ≥ amount + fee reserve?
    Note over GW: BALANCE_CONFIRMED
    GW->>W: transfer to merchant payout address
    W-->>GW: tx_id
    Note over GW: PENDING_CONFIRMATION
    GW-->>UI: 201 receipt
    M->>UI: Mine block / Refresh
    UI->>GW: GET /payments/{id}
    GW->>W: confirmations ≥ required?
    Note over GW: COMPLETED
```

  Failures end in `REJECTED` (business refusal: unknown or inactive customer, no wallet, no funds) or
  `FAILED` (technical: wallet node down, transfer refused).
- Merchant accounts (sign-up, password sign-in, sessions, logout), API-key rotation, customer
  management and the test-network faucet.
- Storage on SQLite and PostgreSQL. Wallet backends: mock (CI) and Bitcoin Core regtest (droplet).

**Out of scope:** mainnet funds, performance/load testing, penetration testing, browser compatibility
beyond Chrome (Firefox is supported by the fixture but not part of the gate).

## 2. Test levels

| Level | Tool | Location | What it proves | Runs |
|---|---|---|---|---|
| Unit | pytest/unittest | `tests/test_payment_service.py`, `tests/test_accounts.py` | Flow orchestration, state machine, idempotency, merchant isolation, faucet rules, amount conversion; password hashing, login throttle, session expiry. In-memory fakes. | Every push / PR |
| Contract | pytest | `tests/test_repositories.py`, `WalletContract` | Each storage adapter (SQLite, PostgreSQL) and wallet adapter behaves the same (Liskov). Old database upgraded. | Every push (Postgres as a CI service) |
| API | FastAPI TestClient | `tests/test_api.py` | HTTP status codes, error format, API-key and session auth, cookie flags, CSRF check, full flow over HTTP. | Every push / PR |
| Static (frontend) | ESLint, TypeScript, `next build`, `npm audit` | `frontend/` | The dashboard compiles, is type-correct, and has no known high-severity dependency issues. | Every push / PR |
| **End-to-end UI** | **Selenium 4 + pytest** | `e2e/` (`test_sequence_flow.py` walks the diagram step by step) | **The sequence flow as a merchant sees it, in a real browser.** | Every push / PR (mock wallet), after deploy against the droplet (regtest, optional) |
| Smoke | curl | CI `docker` and `deploy` jobs | Dashboard container reaches the gateway (`/api/health`). | Every push; after each deploy |

The Selenium suite is the focus of this assignment. The lower levels make it cheap to pin down *where* a
failure is, so the UI tests can concentrate on user-visible behaviour.

## 3. Selenium design

- **Page Object Model.** `e2e/pages/` holds `BasePage` (waits and primitives), `AuthPage` (sign-in,
  sign-up) and `DashboardPage` (navigation, customers, new payment, receipt, payments, developers).
  Tests read as user actions (`dash.pay(cid, 30_000)`) and never use locators directly.
- **Stable locators.** Every interactive element has an `id`. Table rows carry `data-customer-id` /
  `data-payment-id` and raw values (`data-balance`, `data-amount`, `data-status`), so tests never parse
  formatted text like "45,000 sats". The timeline exposes `li[data-step][data-state]`. No XPath tied
  to layout, no generated CSS class names.
- **Explicit waits only.** `WebDriverWait` + expected conditions, never `sleep`. Stale elements (React
  re-renders replace nodes) are ignored and re-read. Navigation is awaited by URL path. The payments table exposes a `data-loads`
  counter, so a test can wait for a real reload.
- **Independent tests.** Each test creates its own merchant account and uses `uuid`-suffixed customer ids. The
  suite can therefore run repeatedly against a persistent environment (the droplet) and in any order.
- **Arrange through the API, act and assert through the UI.** Preconditions (for example "a customer with
  1 000 sat") are set up with direct HTTP calls, to keep tests fast and focused. The behaviour under
  test is always driven through the browser. Side effects (balances) are then checked again through the
  API, as an independent oracle. TC-10 and TC-18 do *everything* through the UI, starting from sign-up.
- **Sequence-flow script.** `test_sequence_flow.py` follows the diagram message by message. A
  `FlowRecorder` numbers each step, prints which diagram messages it covered, and screenshots the
  verified state.
- **Every test documents itself.** The same recorder is the `steps` fixture in `conftest.py`, used by
  all 20 test cases. A test calls `steps.step("...")` only after that step's assertions passed, so each
  screenshot shows a verified state. At the end of the session `e2e/artifacts/steps/index.html` is
  written: a summary table (ID, title from the test's docstring, data row, number of steps, result)
  and every step with its screenshot. A failing test adds a "FAILED" screenshot of where it stopped.
- **Evidence.** Besides the step report, a failing test saves a screenshot and the page HTML to `e2e/artifacts/`. The gateway log
  and dashboard logs go to `e2e/artifacts/gateway.log` and `frontend.log`. CI uploads both, plus JUnit XML reports.
- **Environments.** With no settings, the fixture starts a fresh gateway (mock wallet, faucet on, empty
  SQLite) and the production build of the dashboard (`node .next/standalone/server.js`, built first if
  missing) on free ports. The browser only sees the dashboard, exactly as in production. `E2E_BASE_URL` + `E2E_ADMIN_TOKEN` point the same tests at a deployed
  instance. `E2E_HEADLESS=0` shows the browser, `E2E_BROWSER=firefox` switches browser.

## 4. Test design techniques

| Technique | Applied to |
|---|---|
| State transition testing | Each reachable payment state and each failure branch (TC-10, TC-11, TC-12). Illegal transitions in unit tests. |
| Equivalence partitioning | Customer id (valid / invalid characters), amount (positive integer / zero / negative / fraction / empty), password (≥ 8 / shorter), sign-in (right password / wrong password / unknown email), API key (current / rotated-out / missing). |
| Boundary values | Balance exactly equal to amount (unit), amount above 21 M BTC (unit/API), faucet max 1 BTC (unit). |
| Error guessing | Retry with the same idempotency key (TC-13), same key with a different amount (TC-14), stale data after logout and opening another merchant's payment by URL (TC-16), account enumeration through the sign-in message (TC-03), double submit. |
| Use-case / scenario testing | TC-10 and TC-18: the complete merchant journey from sign-up to a confirmed payment. |

## 5. Entry and exit criteria

**Entry:** the build installs, the gateway starts, and the dashboard answers `/api/health` with 200.
**Exit (merge / deploy gate):** 100 % of unit, API and Selenium tests pass in CI, and the Docker image
and dashboard images build, start and reach each other. Deployment only runs from `main` after that.

## 6. Environments

| Environment | Wallet | Database | Used for |
|---|---|---|---|
| Developer machine | mock | temp SQLite | `pytest tests e2e` (dashboard production build) |
| GitHub Actions | mock | temp SQLite + PostgreSQL service | CI gate |
| Local compose / droplet | Bitcoin Core regtest | PostgreSQL 16 | Manual exploratory testing, optional production Selenium run (`RUN_PRODUCTION_E2E=true`) |

## 7. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Flaky UI tests (timing) | Explicit waits, stale-element tolerance, reload counter, unique data per test. |
| Regtest fees make balances inexact | `assert_charged()` accepts up to the fee reserve below the expected balance. The mock is exact. |
| Tests polluting production data | Unique names, a regtest network with no real value, and the production run is opt-in. |
| Login throttle blocking test runs | The throttle is per email and every test uses a fresh email. |
| Faucet left on in a real network | Off by default (`ENABLE_FAUCET=false`). The API returns `403 FEATURE_DISABLED`, which is covered by tests. |

## 8. Reporting

JUnit XML (`reports/*.xml`), the step report (`e2e/artifacts/steps/index.html` with all screenshots)
and failure screenshots are attached to every CI run as artifacts. Test
cases with their expected results are listed in [TEST_CASES.md](TEST_CASES.md). Defects found while
building the UI tests are recorded in [FLAWS_AND_FIXES.md](FLAWS_AND_FIXES.md) (F16, F17).
