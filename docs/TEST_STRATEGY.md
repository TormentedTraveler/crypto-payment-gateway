# Test Strategy: Crypto Payment Gateway

## 1. Purpose and scope

The goal is to show that the gateway's **payment sequence flow** works end to end through the user
interface. It should also fail safely: no money moves on a rejection, and a request is never charged twice.

**In scope**

- Merchant dashboard (web UI) and the REST API behind it.
- The payment flow and its state machine. The full diagrams (onboarding, payment with all `alt`
  branches, confirmation, state machine) are in [SEQUENCE_FLOW.md](SEQUENCE_FLOW.md). Overview:

```mermaid
sequenceDiagram
    actor M as Merchant (browser)
    participant UI as Dashboard
    participant GW as Gateway API
    participant DB as Database
    participant W as Wallet (Bitcoin Core / mock)
    M->>UI: Pay (customer, amount, idempotency key)
    UI->>GW: POST /payments  (X-API-Key)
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
- Customer management, the test-network faucet, merchant registration and sign-in.
- Storage on SQLite and PostgreSQL. Wallet backends: mock (CI) and Bitcoin Core regtest (droplet).

**Out of scope:** mainnet funds, performance/load testing, penetration testing, browser compatibility
beyond Chrome (Firefox is supported by the fixture but not part of the gate).

## 2. Test levels

| Level | Tool | Location | What it proves | Runs |
|---|---|---|---|---|
| Unit | pytest/unittest | `tests/test_payment_service.py` | Flow orchestration, state machine, idempotency, merchant isolation, faucet rules, amount conversion, with in-memory fakes. | Every push / PR |
| Contract | pytest | `tests/test_repositories.py`, `WalletContract` | Each storage adapter (SQLite, PostgreSQL) and wallet adapter behaves the same (Liskov). Old database upgraded. | Every push (Postgres as a CI service) |
| API | FastAPI TestClient | `tests/test_api.py` | HTTP status codes, error format, auth, headers, full flow over HTTP. | Every push / PR |
| **End-to-end UI** | **Selenium 4 + pytest** | `e2e/` (`test_sequence_flow.py` walks the diagram step by step) | **The sequence flow as a merchant sees it, in a real browser.** | Every push / PR (mock wallet), after deploy against the droplet (regtest, optional) |
| Smoke | curl | CI `deploy` job | Deployed container answers `/health`. | After each deploy |

The Selenium suite is the focus of this assignment. The lower levels make it cheap to pin down *where* a
failure is, so the UI tests can concentrate on user-visible behaviour.

## 3. Selenium design

- **Page Object Model.** `e2e/pages/` holds `BasePage` (waits and primitives), `AuthPage` and `DashboardPage`.
  Tests read as user actions (`dash.pay(cid, 30_000)`) and never use locators directly.
- **Stable locators.** Every interactive element has an `id`. Table rows carry `data-customer-id` /
  `data-payment-id`. No XPath tied to layout.
- **Explicit waits only.** `WebDriverWait` + expected conditions, never `sleep`. Stale elements (tables
  re-render after each change) are ignored and re-read. The payments table exposes a `data-loads`
  counter, so a test can wait for a real reload.
- **Independent tests.** Each test registers its own merchant and uses `uuid`-suffixed customer ids. The
  suite can therefore run repeatedly against a persistent environment (the droplet) and in any order.
- **Arrange through the API, act and assert through the UI.** Preconditions (for example "a customer with
  1 000 sat") are set up with direct HTTP calls, to keep tests fast and focused. The behaviour under
  test is always driven through the browser. Side effects (balances) are then checked again through the
  API, as an independent oracle. TC-10 does *everything* through the UI.
- **Sequence-flow script.** `test_sequence_flow.py` follows the diagram message by message. A
  `FlowRecorder` numbers each step, prints which diagram messages it covered, and screenshots the
  verified state. One run documents the whole flow (`e2e/artifacts/sequence/`).
- **Evidence.** A failing test saves a screenshot and the page HTML to `e2e/artifacts/`. The gateway log
  goes to `e2e/artifacts/server.log`. CI uploads both, plus JUnit XML reports.
- **Environments.** With no settings, the fixture starts a fresh gateway (mock wallet, faucet on, empty
  SQLite) on a free port. `E2E_BASE_URL` + `E2E_ADMIN_TOKEN` point the same tests at a deployed
  instance. `E2E_HEADLESS=0` shows the browser, `E2E_BROWSER=firefox` switches browser.

## 4. Test design techniques

| Technique | Applied to |
|---|---|
| State transition testing | Each reachable payment state and each failure branch (TC-10, TC-11, TC-12). Illegal transitions in unit tests. |
| Equivalence partitioning | Customer id (valid / invalid characters), amount (positive integer / zero / negative / fraction / empty), API key (valid / invalid / missing). |
| Boundary values | Balance exactly equal to amount (unit), amount above 21 M BTC (unit/API), faucet max 1 BTC (unit). |
| Error guessing | Retry with the same idempotency key (TC-13), same key with a different amount (TC-14), stale data after logout (TC-16), double submit. |
| Use-case / scenario testing | TC-10: the complete merchant journey. |

## 5. Entry and exit criteria

**Entry:** the build installs, the gateway starts and `/health` returns 200.
**Exit (merge / deploy gate):** 100 % of unit, API and Selenium tests pass in CI, and the Docker image
builds and becomes healthy. Deployment only runs from `main` after that.

## 6. Environments

| Environment | Wallet | Database | Used for |
|---|---|---|---|
| Developer machine | mock | temp SQLite | `pytest tests e2e` |
| GitHub Actions | mock | temp SQLite + PostgreSQL service | CI gate |
| Local compose / droplet | Bitcoin Core regtest | PostgreSQL 16 | Manual exploratory testing, optional production Selenium run (`RUN_PRODUCTION_E2E=true`) |

## 7. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Flaky UI tests (timing) | Explicit waits, stale-element tolerance, reload counter, unique data per test. |
| Regtest fees make balances inexact | `assert_charged()` accepts up to the fee reserve below the expected balance. The mock is exact. |
| Tests polluting production data | Unique names, a regtest network with no real value, and the production run is opt-in. |
| Faucet left on in a real network | Off by default (`ENABLE_FAUCET=false`). The API returns `403 FEATURE_DISABLED`, which is covered by tests. |

## 8. Reporting

JUnit XML (`reports/*.xml`) and failure screenshots are attached to every CI run as artifacts. Test
cases with their expected results are listed in [TEST_CASES.md](TEST_CASES.md). Defects found while
building the UI tests are recorded in [FLAWS_AND_FIXES.md](FLAWS_AND_FIXES.md) (F16, F17).
