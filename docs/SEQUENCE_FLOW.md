# Payment Sequence Flow

This is the flow the Selenium automation tests. Message numbers (from `autonumber`) are the ones the
step-by-step test [e2e/test_sequence_flow.py](../e2e/test_sequence_flow.py) refers to.

"Dashboard" is the Next.js app in `frontend/`. The browser only talks to it; every `UI->>API` call
goes through its `/api/*` route, which forwards the request (cookie and headers included) to the
FastAPI gateway. A merchant's own server can call the same API with an `X-API-Key` header instead of
a session.

## 1. Onboarding: merchant, customer, funds

```mermaid
sequenceDiagram
    autonumber
    actor M as Merchant (browser)
    participant UI as Dashboard (Next.js)
    participant API as Gateway API
    participant DB as Database
    participant W as Wallet node (Bitcoin Core regtest)

    M->>UI: Sign up (business name, email, password)
    UI->>API: POST /auth/signup
    API->>W: getnewaddress (payouts wallet)
    API->>DB: store merchant (scrypt password hash, API key hash) and session (token hash)
    API-->>UI: 201 merchant + Set-Cookie pgs_session (HttpOnly, SameSite=Strict)
    M->>UI: Sign in later (email, password)
    UI->>API: POST /auth/login
    API-->>UI: 200 merchant + new session cookie
    M->>UI: Developers → Generate API key (for the merchant's server)
    UI->>API: POST /merchant/api-key  [session]
    API-->>UI: 200 new key (shown once, old key revoked)
    M->>UI: Add customer (id, name, email)
    UI->>API: POST /customers  [session]
    API->>W: createwallet customer_<id>
    API->>DB: store customer (owned by merchant)
    API-->>UI: 201 customer, balance 0
    M->>UI: Fund wallet (test network faucet)
    UI->>API: POST /customers/{id}/fund
    API->>W: miner sendtoaddress + generatetoaddress 1
    API-->>UI: 200 customer, new balance
```

## 2. Payment

```mermaid
sequenceDiagram
    autonumber
    actor M as Merchant (browser)
    participant UI as Dashboard (Next.js)
    participant API as Gateway API
    participant DB as Database
    participant W as Wallet node

    M->>UI: Pay (customer, amount, idempotency key)
    UI->>API: POST /payments  [session cookie, or X-API-Key from a server]
    API->>API: authenticate merchant (SHA-256 of session token or key)
    API->>DB: payment with (merchant, idempotency_key)?
    alt key already used
        DB-->>API: original payment
        API-->>UI: 200 original receipt (charged once)
    end
    API->>DB: insert payment CREATED
    API->>DB: load customer
    API->>W: wallet customer_<id> exists?
    alt unknown, other merchant's, inactive, or no wallet
        API->>DB: REJECTED (CUSTOMER_NOT_FOUND / CUSTOMER_INACTIVE / WALLET_NOT_FOUND)
        API-->>UI: 404 / 403 error receipt
    end
    API->>DB: CUSTOMER_VERIFIED
    API->>W: getbalances (trusted)
    alt balance < amount + fee reserve
        API->>DB: REJECTED (INSUFFICIENT_FUNDS)
        API-->>UI: 402 error receipt
    end
    API->>DB: BALANCE_CONFIRMED
    API->>W: sendtoaddress(merchant payout address, amount)
    alt node refuses or is down
        API->>DB: FAILED (TRANSFER_FAILED / WALLET_UNAVAILABLE)
        API-->>UI: 502 / 503 error receipt
    end
    W-->>API: tx_id
    API->>DB: PENDING_CONFIRMATION + tx_id
    API-->>UI: 201 receipt
    UI-->>M: receipt + flow steps
```

## 3. Confirmation

```mermaid
sequenceDiagram
    autonumber
    actor M as Merchant (browser)
    participant UI as Dashboard (Next.js)
    participant API as Gateway API
    participant DB as Database
    participant W as Wallet node

    M->>UI: Mine 1 block (regtest) / Refresh status
    UI->>API: POST /dev/mine
    API->>W: generatetoaddress 1
    UI->>API: GET /payments/{id}
    API->>W: gettransaction(tx_id) → confirmations
    alt confirmations ≥ REQUIRED_CONFIRMATIONS
        API->>DB: COMPLETED
    end
    API-->>UI: 200 receipt (COMPLETED)
    M->>UI: Payments tab
    UI->>API: GET /payments
    API-->>UI: history, newest first
```

## 4. Payment states

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> CUSTOMER_VERIFIED: customer known, active, wallet exists
    CREATED --> REJECTED: CUSTOMER_NOT_FOUND / CUSTOMER_INACTIVE / WALLET_NOT_FOUND
    CUSTOMER_VERIFIED --> BALANCE_CONFIRMED: balance ≥ amount + fee
    CUSTOMER_VERIFIED --> REJECTED: INSUFFICIENT_FUNDS
    CUSTOMER_VERIFIED --> FAILED: WALLET_UNAVAILABLE
    BALANCE_CONFIRMED --> PENDING_CONFIRMATION: transfer sent (tx_id)
    BALANCE_CONFIRMED --> FAILED: TRANSFER_FAILED
    PENDING_CONFIRMATION --> COMPLETED: enough confirmations
    COMPLETED --> [*]
    REJECTED --> [*]
    FAILED --> [*]
```

`REJECTED` = business refusal, nothing moved. `FAILED` = technical failure. Terminal states never change.

## 5. What automates each part

| Diagram | Messages | Verified by |
|---|---|---|
| 1. Onboarding | 1–5 sign up, 6–8 sign in, 9–11 API key, 12–16 add customer, 17–20 fund | `test_sequence_flow` steps 1–5 (TC-18), TC-01, TC-04, TC-05, TC-08, TC-20 |
| 2. Payment, happy path | 1–4, 7–9, 12–13, 16–17, 20–23 | `test_sequence_flow` steps 6–8 (TC-18), TC-10 |
| 2. *alt* key already used | 5–6 | TC-19 `replay`, TC-13, TC-14 |
| 2. *alt* customer refused | 10–11 | TC-19 `inactive_customer`, TC-12; unknown/other merchant in API + unit tests |
| 2. *alt* insufficient funds | 14–15 | TC-19 `insufficient_funds`, TC-11 |
| 2. *alt* node refuses | 18–19 | unit tests `test_wallet_down_during_transfer_fails`, `test_wallet_unreachable_on_balance_fails` (a broken node cannot be produced from the UI) |
| 3. Confirmation | 1–7, history 8–10 | `test_sequence_flow` steps 9–10 (TC-18), TC-10, TC-16 |
