# Selenium Test Cases

Automated in `e2e/` (pytest + Selenium 4, Page Object Model). Every test registers its own merchant, so
the tests are independent and can run in any order. *Pre* = precondition, arranged via the API unless it
says "UI".

Run: `pytest e2e -v` (local server started automatically), or
`E2E_BASE_URL=http://<droplet>:8000 E2E_ADMIN_TOKEN=... pytest e2e -v`.

## Authentication & session (`e2e/test_auth.py`)

| ID | Title | Pre | Steps | Expected result |
|---|---|---|---|---|
| TC-01 | Register a merchant and sign in with the new key | Admin token known | 1. Open `/`  2. Fill admin token and merchant name, leave payout address empty  3. Click **Register**  4. Click **Sign in with this key** | A ≥32-character API key and a generated payout address are shown. The key works on the API. The dashboard opens with the merchant's name in the header. |
| TC-02 | Registration with a wrong admin token is refused | – | 1. Open `/`  2. Register with token `definitely-wrong-token` | Error `UNAUTHORIZED`. No API key shown. |
| TC-03 | Sign-in with an invalid API key | – | 1. Open `/`  2. Enter `not-a-real-api-key`  3. **Sign in** | Error `UNAUTHORIZED`. Dashboard not shown. |
| TC-04 | Session survives reload, logout ends it | Merchant exists | 1. Sign in  2. Reload  3. **Log out**  4. Reload | After step 2 the user is still signed in. After step 4 the sign-in screen is shown. |

## Customers & wallets (`e2e/test_customers.py`)

| ID | Title | Pre | Steps | Expected result |
|---|---|---|---|---|
| TC-05 | Add a customer creates a wallet | Signed in | 1. Customers tab  2. Enter id, name, email  3. **Add customer** | Confirmation message. Row shows the name, `active`, balance `0`. The API returns balance 0. |
| TC-06 | Duplicate customer id is refused | Customer X exists | Add customer with id X | Error `CUSTOMER_EXISTS`. |
| TC-07 | Invalid customer id rejected (×3: `has space`, `semi;colon`, `slash/id`) | Signed in | Add customer with the invalid id | Form error "Customer ID: …". Nothing created (API 404). |
| TC-08 | Faucet funds a wallet | Faucet enabled, customer with 0 | **Fund wallet**: select customer, 250 000 sat | Row balance becomes 250 000. The API agrees. |
| TC-09 | Deactivate and reactivate a customer | Active customer | Click **Deactivate**, then **Activate** | Status changes to `inactive`, then `active`. The API agrees each time. |

## Payment sequence flow (`e2e/test_payment_flow.py`)

| ID | Title | Pre | Steps | Expected result |
|---|---|---|---|---|
| TC-10 | **Full sequence flow, entirely through the UI** | Admin token | 1. Register a merchant (UI)  2. Sign in with the new key  3. Add customer  4. Fund 100 000 sat  5. Pay 30 000 sat "Order #1"  6. **Mine 1 block**  7. Open Payments tab | Step 5: receipt `PENDING_CONFIRMATION`, transaction id present, replay "No". Steps *Request received → Customer & wallet verified → Balance confirmed → Transfer sent* are done, *Confirmed on chain* is not yet. Balance ≈ 70 000 (minus network fee on regtest). Step 6: status `COMPLETED`, last step done. Step 7: payment listed as `COMPLETED`, 30000. |
| TC-11 | Insufficient funds is rejected, nothing moves | Customer with 1 000 sat | Pay 50 000 | `REJECTED`, `INSUFFICIENT_FUNDS`. Step "Balance confirmed" marked failed, "Customer verified" done. Balance still 1 000. |
| TC-12 | Inactive customer is rejected | Inactive customer with 100 000 | Pay 10 000 | `REJECTED`, `CUSTOMER_INACTIVE`. Step "Customer & wallet verified" failed. Balance unchanged. |
| TC-13 | Same idempotency key charges once | Customer with 100 000 | 1. Pay 20 000 with key K  2. Pay 20 000 with key K again | The second receipt shows the **same payment id** and "Replay: Yes". Balance ≈ 80 000 (one charge). The payment is listed once. |
| TC-14 | Same key, different amount, is a conflict | Customer with 100 000 | 1. Pay 20 000 with key K  2. Pay 25 000 with key K | Error `IDEMPOTENCY_CONFLICT`. Only the first charge happened. |
| TC-15 | Invalid amount refused before sending (×4: `0`, `-5`, `1.5`, empty) | Customer with funds | Pay with the amount | Form error "Amount …". No receipt. No payment created (API list empty). |
| TC-16 | History shows outcomes and is private per merchant | Customers "ok" (funded) and "poor" (10 sat) | 1. Pay 5 000 from ok  2. Pay 5 000 from poor  3. Payments tab  4. Log out, sign in as another merchant, open Payments | Step 3: newest first. The first payment is pending/completed, the second is `REJECTED` / `INSUFFICIENT_FUNDS`. Step 4: empty list (no data from the previous merchant). |
| TC-17 | Each payment gets a fresh idempotency key | Customer with 100 000 | 1. Note key  2. Pay 1 000  3. Note key  4. Pay 1 000 | The keys differ, two different payments are created, and the balance ≈ 98 000. |

## Sequence-flow automation (`e2e/test_sequence_flow.py`)

Walks the diagrams in [SEQUENCE_FLOW.md](SEQUENCE_FLOW.md) message by message. Each step prints a log
line with the diagram messages it covers and saves a screenshot to `e2e/artifacts/sequence/<test>/`.
Run: `pytest e2e/test_sequence_flow.py -v -s`.

| ID | Title | Pre | Steps (diagram messages) | Expected result |
|---|---|---|---|---|
| TC-18 | Sequence flow, step by step (happy path) | Admin token | 1. Register merchant (onboarding 1-5)  2. Sign in (6-8)  3. Add customer (9-13)  4. Fund 200 000 (14-17)  5. Pay 45 000 (payment 1-4, 7)  6. Check steps (8-9, 12-13, 16)  7. Check receipt (17, 20-23)  8. Mine block (confirmation 1-7)  9. Payments tab (8-10) | Each step verified before its screenshot: key and payout address; signed in; wallet with 0; balance 200 000; payment stored on the server; *Customer verified* and *Balance confirmed* done; `PENDING_CONFIRMATION` with the server's tx id, balance ≈ 155 000; `COMPLETED` with all steps done; listed as `COMPLETED`. |
| TC-19 | Sequence flow, alternative branches (×3) | Customer per branch | `insufficient_funds`: 1 000 sat, pay 50 000 (payment 14-15). `inactive_customer`: inactive, pay 50 000 (10-11). `replay`: pay 20 000 twice with one key (5-6) | Rejections: `REJECTED` + code, no tx, the flow stops at the failed step, balance unchanged. Replay: same payment id, "Replay: Yes", charged once. |

**Total:** 19 test cases, 26 executions (parametrised cases count once per data row).

## Traceability (requirement → tests)

| Requirement | Selenium | Lower-level tests |
|---|---|---|
| Merchant authentication | TC-01..04 | `Auth`, `test_api_key_required`, `test_admin_token_required` |
| Customer must exist, belong to the merchant, be active, have a wallet | TC-05, 06, 07, 09, 12, 16 | `test_unknown_customer_is_rejected`, `test_customer_of_another_merchant_is_rejected`, `test_customer_without_wallet_is_rejected` |
| Balance check (amount + fee) before transfer | TC-11 | `test_fee_reserve_counts_towards_required_balance`, `test_exact_balance_is_enough` |
| Transfer → receipt → confirmation | TC-10 | `test_success_moves_money_and_waits_for_confirmation`, `test_full_sequence_flow` |
| Idempotency (never charge twice) | TC-13, 14, 17 | `test_idempotency_charges_once`, `test_idempotent_replay_is_200_and_charges_once` |
| Input validation | TC-07, 15 | `test_validation`, `test_body_validation` |
| Technical failures end as FAILED | – (needs a broken node) | `test_wallet_down_during_transfer_fails`, `test_wallet_unreachable_on_balance_fails`, `test_unexpected_exception_becomes_internal_error` |
