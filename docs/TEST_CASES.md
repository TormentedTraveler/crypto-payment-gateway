# Selenium Test Cases

Automated in `e2e/` (pytest + Selenium 4, Page Object Model) against the Next.js dashboard. Every test
creates its own merchant account (email + password), so the tests are independent and can run in any
order. *Pre* = precondition, arranged through the dashboard's `/api` proxy unless it says "UI".
"Signed in" = signed in through the sign-in form.

Run: `pytest e2e -v` (gateway and dashboard started automatically), or
`E2E_BASE_URL=http://<droplet>:3000 E2E_ADMIN_TOKEN=... pytest e2e -v`.

## Authentication & session (`e2e/test_auth.py`)

| ID | Title | Pre | Steps | Expected result |
|---|---|---|---|---|
| TC-01 | Sign up creates an account and opens the dashboard | Sign-up enabled | 1. Open `/signup`  2. Enter business name, a new email, a password  3. **Create account** | Overview `/dashboard` opens with the business name in the sidebar, a welcome banner and the getting-started checklist. The `pgs_session` cookie is HttpOnly (not visible to `document.cookie`). |
| TC-02 | Sign-up refuses a taken email and a weak password | Account with email E exists | 1. Sign up with E  2. Sign up with a new email and password `short` | Step 1: "An account with this email already exists". Step 2: "at least 8 characters". Still on `/signup`. |
| TC-03 | Wrong password is refused with a generic message | Account exists | 1. Sign in with the right email and a wrong password  2. Sign in with an unknown email | Both show the same "Incorrect email or password" message, so the form does not reveal which emails have accounts. Dashboard not shown. |
| TC-04 | Session survives reload, logout ends it | Account exists | 1. Sign in  2. Reload  3. **Log out**  4. Open `/dashboard/customers` | After step 2 the user is still signed in. After step 4 the browser is redirected to `/login`. |

## Customers & wallets (`e2e/test_customers.py`)

| ID | Title | Pre | Steps | Expected result |
|---|---|---|---|---|
| TC-05 | Add a customer creates a wallet | Signed in | 1. Customers page  2. **Add customer**  3. Enter id, name, email  4. **Add customer** | Toast with the customer id, dialog closes. Row shows the name, `active`, balance `0`. The API returns balance 0. |
| TC-06 | Duplicate customer id is refused | Customer X exists | Add customer with id X | Error "A customer with ID "X" already exists" in the dialog. The existing customer is unchanged. |
| TC-07 | Invalid customer id rejected (×3: `has space`, `semi;colon`, `slash/id`) | Signed in | Add customer with the invalid id | Dialog error "Customer ID can use letters, digits…". Nothing created (API 404). |
| TC-08 | Faucet funds a wallet | Faucet enabled, customer with 0 | **Fund** on the customer's row, 250 000 sat, **Fund wallet** | Row balance becomes 250 000. The API agrees. |
| TC-09 | Deactivate and reactivate a customer | Active customer | Click **Deactivate**, then **Activate** | Status changes to `inactive`, then `active`. The API agrees each time. |

## Payment sequence flow (`e2e/test_payment_flow.py`)

| ID | Title | Pre | Steps | Expected result |
|---|---|---|---|---|
| TC-10 | **Full sequence flow, entirely through the UI** | – | 1. Sign up (UI)  2. Add customer  3. Fund 100 000 sat  4. **New payment** 30 000 sat "Order #1"  5. **Mine 1 block**  6. Open Payments | Step 4: receipt page `PENDING_CONFIRMATION`, transaction id present, replay "No". Timeline steps *Request received → Customer verified → Balance confirmed → Transfer sent* are done, *Confirmed on chain* is current (waiting for a block). Balance ≈ 70 000 (minus network fee on regtest). Step 5: status `COMPLETED`, last step done, the Mine button is gone. Step 6: payment listed as `COMPLETED`, 30000. |
| TC-11 | Insufficient funds is rejected, nothing moves | Customer with 1 000 sat | Pay 50 000 | `REJECTED`, `INSUFFICIENT_FUNDS`. Step "Balance confirmed" marked failed, "Customer verified" done. Balance still 1 000. |
| TC-12 | Inactive customer is rejected | Inactive customer with 100 000 | Pay 10 000 | `REJECTED`, `CUSTOMER_INACTIVE`. Step "Customer & wallet verified" failed. Balance unchanged. |
| TC-13 | Same idempotency key charges once | Customer with 100 000 | 1. Pay 20 000 with key K  2. Pay 20 000 with key K again | The second receipt shows the **same payment id** and "Replay: Yes". Balance ≈ 80 000 (one charge). The payment is listed once. |
| TC-14 | Same key, different amount, is a conflict | Customer with 100 000 | 1. Pay 20 000 with key K  2. Pay 25 000 with key K | Form error "…already used for a different payment" (`IDEMPOTENCY_CONFLICT`); the form stays open. Only the first charge happened. |
| TC-15 | Invalid amount refused before sending (×4: `0`, `-5`, `1.5`, empty) | Customer with funds | Pay with the amount | Form error "Amount …". No receipt. No payment created (API list empty). |
| TC-16 | History shows outcomes and is private per merchant | Customers "ok" (funded) and "poor" (1 000 sat) | 1. Pay 5 000 from ok  2. Pay 5 000 from poor  3. Payments page  4. Log out, sign in as another merchant, open Payments  5. Open the first merchant's payment URL | Step 3: newest first. The first payment is pending/completed, the second is `REJECTED` / `INSUFFICIENT_FUNDS`. Step 4: empty state (no data from the previous merchant). Step 5: "Payment not found" (`PAYMENT_NOT_FOUND`), no receipt. |
| TC-17 | Each payment gets a fresh idempotency key | Customer with 100 000 | 1. Open New payment, note key (Advanced)  2. Pay 1 000  3. Open New payment, note key  4. Pay 1 000 | The keys differ, two different payments are created, and the balance ≈ 98 000. |
| TC-20 | Rotating the API key revokes the old one | Signed in; the account has key K1 | 1. Developers page  2. **Generate new key**  3. Confirm | A new ≥32-character key K2 is shown once. K2 works on the API, K1 gets `401`. The payout address is shown. The browser session keeps working. |

## Sequence-flow automation (`e2e/test_sequence_flow.py`)

Walks the diagrams in [SEQUENCE_FLOW.md](SEQUENCE_FLOW.md) message by message. Each step prints a log
line with the diagram messages it covers and saves a screenshot to `e2e/artifacts/steps/<test>/`.
Run: `pytest e2e/test_sequence_flow.py -v -s`.

| ID | Title | Pre | Steps (diagram messages) | Expected result |
|---|---|---|---|---|
| TC-18 | Sequence flow, step by step (happy path) | – | 1. Sign up (onboarding 1-5)  2. Log out and sign in (6-8)  3. Generate API key (9-11)  4. Add customer (12-16)  5. Fund 200 000 (17-20)  6. Pay 45 000 (payment 1-4, 7)  7. Check steps (8-9, 12-13, 16)  8. Check receipt (17, 20-23)  9. Mine block (confirmation 1-7)  10. Payments page (8-10) | Each step verified before its screenshot: signed in with an HttpOnly session cookie; signed in again with the password; the key works for this account; wallet with 0; balance 200 000; payment stored on the server; *Customer verified* and *Balance confirmed* done; `PENDING_CONFIRMATION` with the server's tx id, balance ≈ 155 000; `COMPLETED` with all steps done; listed as `COMPLETED`. |
| TC-19 | Sequence flow, alternative branches (×3) | Customer per branch | `insufficient_funds`: 1 000 sat, pay 50 000 (payment 14-15). `inactive_customer`: inactive, pay 50 000 (10-11). `replay`: pay 20 000 twice with one key (5-6) | Rejections: `REJECTED` + code, no tx, the flow stops at the failed step, balance unchanged. Replay: same payment id, "Replay: Yes", charged once. |

The payment tests (TC-10…TC-17), TC-19 and TC-20 sign in through the form; only their data is arranged
through the API.

**Evidence:** every test case (not only TC-18/19) records its verified steps with a screenshot each.
After a run, `e2e/artifacts/steps/index.html` shows the summary table and every step of every execution.

**Total:** 20 test cases, 27 executions (parametrised cases count once per data row).

## Traceability (requirement → tests)

| Requirement | Selenium | Lower-level tests |
|---|---|---|
| Merchant accounts: sign-up, password sign-in, session | TC-01..04, 18 | `tests/test_accounts.py` (hashing, throttle, sessions), `SessionApiTest` (cookie flags, CSRF, logout) |
| Server-to-server authentication (API key) | TC-20 | `test_api_key_required`, `test_admin_token_required`, `test_rotate_api_key_requires_session` |
| Customer must exist, belong to the merchant, be active, have a wallet | TC-05, 06, 07, 09, 12, 16 | `test_unknown_customer_is_rejected`, `test_customer_of_another_merchant_is_rejected`, `test_customer_without_wallet_is_rejected` |
| Balance check (amount + fee) before transfer | TC-11 | `test_fee_reserve_counts_towards_required_balance`, `test_exact_balance_is_enough` |
| Transfer → receipt → confirmation | TC-10 | `test_success_moves_money_and_waits_for_confirmation`, `test_full_sequence_flow` |
| Idempotency (never charge twice) | TC-13, 14, 17 | `test_idempotency_charges_once`, `test_idempotent_replay_is_200_and_charges_once` |
| Input validation | TC-07, 15 | `test_validation`, `test_body_validation` |
| Technical failures end as FAILED | – (needs a broken node) | `test_wallet_down_during_transfer_fails`, `test_wallet_unreachable_on_balance_fails`, `test_unexpected_exception_becomes_internal_error` |
