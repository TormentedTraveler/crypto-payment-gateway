"use strict";
// Merchant dashboard. Plain JS, no build step. All server text goes through textContent (no XSS).

const $ = (id) => document.getElementById(id);
const KEY = "pgs.apiKey";
const FLOW = ["CREATED", "CUSTOMER_VERIFIED", "BALANCE_CONFIRMED", "PENDING_CONFIRMATION", "COMPLETED"];
// which step a failure code stops at
const FAILED_AT = {
  CUSTOMER_NOT_FOUND: "CUSTOMER_VERIFIED", CUSTOMER_INACTIVE: "CUSTOMER_VERIFIED",
  WALLET_NOT_FOUND: "CUSTOMER_VERIFIED", INSUFFICIENT_FUNDS: "BALANCE_CONFIRMED",
  WALLET_UNAVAILABLE: "BALANCE_CONFIRMED", TRANSFER_FAILED: "PENDING_CONFIRMATION",
};

const state = { config: null, merchant: null, currentPayment: null };

// ----------------------------------------------------------------- utilities
function apiKey() { return sessionStorage.getItem(KEY); }

async function api(method, path, body, extraHeaders = {}) {
  const headers = { ...extraHeaders };
  if (apiKey() && !("X-Admin-Token" in headers)) headers["X-API-Key"] = apiKey();
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch (e) {
    return { status: 0, data: { error: { code: "NETWORK", message: "Cannot reach the gateway" } } };
  }
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  return { status: res.status, data };
}

function errorText(data) {
  const e = data && data.error;
  return e ? `${e.code}: ${e.message}` : "Unexpected error";
}

function show(el, text) { el.textContent = text; el.hidden = !text; }

let flashTimer = null;
function flash(text, bad = false) {
  const el = $("flash");
  el.textContent = text;
  el.classList.toggle("bad", bad);
  el.hidden = false;
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => { el.hidden = true; }, 4000);
}

function newIdempotencyKey() {
  // crypto.randomUUID only exists on HTTPS/localhost; getRandomValues works everywhere
  const b = crypto.getRandomValues(new Uint8Array(12));
  return "order-" + Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

function btc(sats) { return (Number(sats) / 1e8).toFixed(8) + " BTC"; }

function td(text, cls) {
  const cell = document.createElement("td");
  cell.textContent = text;
  if (cls) cell.className = cls;
  return cell;
}

function statusPill(text, cls) {
  const s = document.createElement("span");
  s.className = "status " + cls;
  s.textContent = text;
  return s;
}

async function busy(button, fn) {
  button.disabled = true;
  try { return await fn(); } finally { button.disabled = false; }
}

// --------------------------------------------------------------------- views
function showAuth() {
  $("auth-view").hidden = false;
  $("app-view").hidden = true;
  $("session").hidden = true;
}

async function showApp() {
  $("auth-view").hidden = true;
  $("app-view").hidden = false;
  $("session").hidden = false;
  $("merchant-name-label").textContent = state.merchant.name;
  const faucet = state.config && state.config.faucet_enabled;
  $("fund-form").hidden = !faucet;
  $("mine-btn").hidden = !faucet;
  $("pay-idem").value = newIdempotencyKey();
  selectTab("customers");  // also loads the customers
}

function selectTab(name) {
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.tab === name)));
  for (const p of ["customers", "pay", "payments"]) $("panel-" + p).hidden = p !== name;
  if (name === "payments") loadPayments();
  if (name === "pay" || name === "customers") loadCustomers();
}

// -------------------------------------------------------------------- session
async function signIn(key) {
  sessionStorage.setItem(KEY, key);
  const r = await api("GET", "/merchant/me");
  if (r.status !== 200) {
    sessionStorage.removeItem(KEY);
    return errorText(r.data);
  }
  state.merchant = r.data;
  await showApp();
  return "";
}

function logout() {
  sessionStorage.removeItem(KEY);
  state.merchant = null;
  state.currentPayment = null;
  $("receipt").hidden = true;
  $("api-key").value = "";
  // drop the previous merchant's data from the page, not just hide it
  for (const t of ["customers-table", "payments-table"]) $(t).querySelector("tbody").replaceChildren();
  fillCustomerSelects([]);
  for (const f of ["customer-form", "fund-form", "pay-form"]) $(f).reset();
  showAuth();
}

// ------------------------------------------------------------------ customers
let customersSeq = 0;
async function loadCustomers() {
  const seq = ++customersSeq;
  const r = await api("GET", "/customers");
  if (seq !== customersSeq) return;
  if (r.status !== 200) { flash(errorText(r.data), true); return; }
  const body = $("customers-table").querySelector("tbody");
  body.replaceChildren();
  for (const c of r.data) {
    const tr = document.createElement("tr");
    tr.dataset.customerId = c.customer_id;
    tr.append(td(c.customer_id, "mono"), td(c.name), td(c.email || "—"));
    const st = document.createElement("td");
    st.append(statusPill(c.active ? "active" : "inactive", c.active ? "active" : "inactive"));
    tr.append(st, td(c.balance === null ? "unavailable" : String(c.balance), "num balance"));
    const actions = document.createElement("td");
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "btn ghost toggle-active";
    toggle.textContent = c.active ? "Deactivate" : "Activate";
    toggle.addEventListener("click", () => busy(toggle, () => setActive(c.customer_id, !c.active)));
    actions.append(toggle);
    tr.append(actions);
    body.append(tr);
  }
  $("customers-empty").hidden = r.data.length > 0;
  fillCustomerSelects(r.data);
}

function fillCustomerSelects(customers) {
  for (const id of ["pay-customer", "fund-customer"]) {
    const sel = $(id);
    const previous = sel.value;
    sel.replaceChildren();
    for (const c of customers) {
      const o = document.createElement("option");
      o.value = c.customer_id;
      o.textContent = `${c.customer_id} — ${c.name}` + (c.balance === null ? "" : ` (${c.balance} sat)`);
      sel.append(o);
    }
    if (customers.some((c) => c.customer_id === previous)) sel.value = previous;
  }
}

async function setActive(id, active) {
  const r = await api("PATCH", `/customers/${encodeURIComponent(id)}`, { active });
  if (r.status !== 200) { flash(errorText(r.data), true); return; }
  flash(`Customer ${id} ${active ? "activated" : "deactivated"}`);
  await loadCustomers();
}

// ------------------------------------------------------------------- payments
function renderReceipt(p, status) {
  state.currentPayment = p.payment_id;
  $("receipt").hidden = false;
  const pill = $("receipt-status");
  pill.textContent = p.status;
  pill.className = "status " + p.status;
  $("receipt-id").textContent = p.payment_id;
  $("receipt-customer").textContent = p.customer_id;
  $("receipt-amount").textContent = `${p.amount} sat (${btc(p.amount)})`;
  $("receipt-tx").textContent = p.tx_id || "—";
  if (status !== null) {  // null = a status refresh, keep what the original response said
    $("receipt-replay").textContent = status === 200 ? "Yes — same payment returned, not charged again" : "No";
  }
  show($("receipt-error"), p.error ? `${p.error.code}: ${p.error.message}` : "");

  const failedAt = p.error ? (FAILED_AT[p.error.code] || "CUSTOMER_VERIFIED") : null;
  const reached = failedAt ? FLOW.indexOf(failedAt) - 1 : FLOW.indexOf(p.status);
  document.querySelectorAll("#flow-steps li").forEach((li) => {
    const i = FLOW.indexOf(li.dataset.step);
    li.classList.toggle("done", i <= reached);
    li.classList.toggle("failed", li.dataset.step === failedAt);
  });
  $("refresh-payment-btn").hidden = p.status !== "PENDING_CONFIRMATION";
  $("mine-btn").hidden = !(state.config.faucet_enabled && p.status === "PENDING_CONFIRMATION");
}

async function refreshPayment() {
  if (!state.currentPayment) return;
  const r = await api("GET", `/payments/${encodeURIComponent(state.currentPayment)}`);
  if (r.data && r.data.payment_id) renderReceipt(r.data, null);
}

let paymentsSeq = 0;
async function loadPayments() {
  const seq = ++paymentsSeq;
  const r = await api("GET", "/payments");
  if (seq !== paymentsSeq) return;  // a newer reload is on its way: do not render stale data
  if (r.status !== 200) { flash(errorText(r.data), true); return; }
  const body = $("payments-table").querySelector("tbody");
  body.replaceChildren();
  for (const p of r.data) {
    const tr = document.createElement("tr");
    tr.dataset.paymentId = p.payment_id;
    const st = document.createElement("td");
    st.append(statusPill(p.status, p.status));
    tr.append(td(p.created_at.replace("T", " ").replace("+00:00", " UTC")), td(p.payment_id, "mono"),
      td(p.customer_id, "mono"), td(String(p.amount), "num"), st, td(p.failure_code || "—", "reason"));
    body.append(tr);
  }
  $("payments-empty").hidden = r.data.length > 0;
  const table = $("payments-table");
  table.dataset.loads = String(Number(table.dataset.loads || 0) + 1);  // lets tests wait for a reload
}

// ------------------------------------------------------------------- wiring
function wire() {
  $("login-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const key = $("api-key").value.trim();
    if (!key) { show($("login-error"), "Enter an API key"); return; }
    await busy($("login-btn"), async () => show($("login-error"), await signIn(key)));
  });

  $("register-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    show($("register-error"), "");
    $("register-result").hidden = true;
    const name = $("merchant-name").value.trim();
    if (!name) { show($("register-error"), "Enter a merchant name"); return; }
    await busy($("register-btn"), async () => {
      const r = await api("POST", "/admin/merchants",
        { name, payout_address: $("payout-address").value.trim() },
        { "X-Admin-Token": $("admin-token").value });
      if (r.status !== 201) { show($("register-error"), errorText(r.data)); return; }
      $("new-merchant-name").textContent = r.data.name;
      $("new-api-key").value = r.data.api_key;
      $("new-payout-address").textContent = r.data.payout_address;
      $("register-result").hidden = false;
    });
  });

  $("use-key-btn").addEventListener("click", async () => {
    const err = await signIn($("new-api-key").value);
    if (err) show($("register-error"), err);
  });

  $("logout-btn").addEventListener("click", logout);
  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => selectTab(t.dataset.tab)));
  $("refresh-customers-btn").addEventListener("click", loadCustomers);
  $("refresh-payments-btn").addEventListener("click", loadPayments);

  $("customer-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    show($("customer-error"), "");
    const id = $("customer-id").value.trim(), name = $("customer-name").value.trim();
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(id)) {
      show($("customer-error"), "Customer ID: 1-64 letters, digits, '-' or '_'"); return;
    }
    if (!name) { show($("customer-error"), "Enter a name"); return; }
    await busy($("create-customer-btn"), async () => {
      const r = await api("POST", "/customers", { customer_id: id, name, email: $("customer-email").value.trim() });
      if (r.status !== 201) { show($("customer-error"), errorText(r.data)); return; }
      $("customer-form").reset();
      flash(`Customer ${id} added`);
      await loadCustomers();
    });
  });

  $("fund-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    show($("fund-error"), "");
    const id = $("fund-customer").value, amount = Number($("fund-amount").value);
    if (!id) { show($("fund-error"), "Add a customer first"); return; }
    if (!Number.isInteger(amount) || amount <= 0) { show($("fund-error"), "Amount must be a positive whole number"); return; }
    await busy($("fund-btn"), async () => {
      const r = await api("POST", `/customers/${encodeURIComponent(id)}/fund`, { amount });
      if (r.status !== 200) { show($("fund-error"), errorText(r.data)); return; }
      flash(`Funded ${id} with ${amount} sat`);
      await loadCustomers();
    });
  });

  $("new-idem-btn").addEventListener("click", () => { $("pay-idem").value = newIdempotencyKey(); });

  $("pay-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    show($("pay-error"), "");
    const customer = $("pay-customer").value, amount = Number($("pay-amount").value);
    const key = $("pay-idem").value.trim();
    if (!customer) { show($("pay-error"), "Add a customer first"); return; }
    if (!Number.isInteger(amount) || amount <= 0) { show($("pay-error"), "Amount must be a positive whole number of satoshi"); return; }
    if (key.length < 8) { show($("pay-error"), "Idempotency key must be at least 8 characters"); return; }
    await busy($("pay-btn"), async () => {
      const r = await api("POST", "/payments", {
        customer_id: customer, amount, currency: "BTC", idempotency_key: key,
        description: $("pay-description").value.trim(),
      });
      if (!r.data || !r.data.payment_id) { show($("pay-error"), errorText(r.data)); return; }
      renderReceipt(r.data, r.status);
      $("pay-idem").value = newIdempotencyKey();   // next payment gets a fresh key
      loadCustomers();
    });
  });

  $("refresh-payment-btn").addEventListener("click", () => busy($("refresh-payment-btn"), refreshPayment));
  $("mine-btn").addEventListener("click", () => busy($("mine-btn"), async () => {
    const r = await api("POST", "/dev/mine", { blocks: 1 });
    if (r.status !== 200) { flash(errorText(r.data), true); return; }
    flash("Mined 1 block");
    await refreshPayment();
  }));

  document.querySelectorAll("[data-btc-for]").forEach((hint) => {
    const input = $(hint.dataset.btcFor);
    const update = () => { hint.textContent = input.value ? "= " + btc(input.value) : ""; };
    input.addEventListener("input", update);
    update();
  });
}

async function init() {
  wire();
  const r = await api("GET", "/api/config");
  state.config = r.status === 200 ? r.data : { faucet_enabled: false, wallet_backend: "?" };
  const badge = $("network-badge");
  badge.textContent = state.config.wallet_backend === "bitcoin"
    ? (state.config.faucet_enabled ? "bitcoin regtest" : "bitcoin") : "mock wallet";
  badge.hidden = false;
  if (apiKey() && !(await signIn(apiKey()))) return;
  showAuth();
}

document.addEventListener("DOMContentLoaded", init);
