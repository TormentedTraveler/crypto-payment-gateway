"use client";

import { ArrowLeft, ChevronDown, RefreshCw, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Alert, Button, Card, Field, Input, PageHeader, Select, cn } from "@/components/ui";
import { api, describeError } from "@/lib/api";
import { formatBtc, formatSats, newIdempotencyKey } from "@/lib/format";
import type { Customer, Payment } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function NewPaymentPage() {
  const router = useRouter();
  const customers = useApi<Customer[]>("/customers");
  const [customerId, setCustomerId] = useState("");
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const [idem, setIdem] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- random key + URL only exist in the browser
    setIdem(newIdempotencyKey());
    const preselect = new URLSearchParams(window.location.search).get("customer");
    if (preselect) setCustomerId(preselect);
  }, []);

  const list = useMemo(() => customers.data ?? [], [customers.data]);
  const selected = list.find((c) => c.customer_id === customerId);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- default to the first customer once loaded
    if (!customerId && list.length) setCustomerId(list.find((c) => c.active)?.customer_id ?? list[0].customer_id);
  }, [customerId, list]);

  const sats = Number(amount);
  const validAmount = amount !== "" && /^\d+$/.test(amount) && sats > 0;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!customerId) return setError("Add a customer first.");
    if (!validAmount) return setError("Amount must be a whole number of sats greater than zero.");
    if (idem.trim().length < 8) return setError("The idempotency key must be at least 8 characters.");
    setLoading(true);
    const r = await api<Payment>("POST", "/payments", {
      customer_id: customerId, amount: sats, currency: "BTC", idempotency_key: idem.trim(), description: description.trim(),
    });
    // a payment that was refused still has a receipt: show it
    const payment = (r.ok ? r.data : (r.data as Payment | null)) ?? null;
    if (payment?.payment_id) {
      router.push(`/dashboard/payments/${payment.payment_id}?replay=${r.status === 200 ? 1 : 0}`);
      return;
    }
    setLoading(false);
    if (!r.ok) setError(describeError(r.error));
  }

  return (
    <div className="animate-fade-in mx-auto max-w-2xl">
      <Link href="/dashboard/payments" className="mb-4 inline-flex items-center gap-1.5 text-sm text-zinc-500 hover:text-zinc-900">
        <ArrowLeft className="size-4" /> Payments
      </Link>
      <PageHeader title="New payment" description="Charge a customer's wallet. The money goes to your payout address." />

      <Card>
        <form id="pay-form" onSubmit={submit} noValidate className="space-y-5 p-6">
          <Field label="Customer" htmlFor="pay-customer"
            hint={selected ? <>Wallet balance: <span className="font-medium text-zinc-700">{formatSats(selected.balance)} sats</span>{!selected.active && " · inactive"}</> : undefined}>
            <Select id="pay-customer" value={customerId} onChange={(e) => setCustomerId(e.target.value)} disabled={!list.length}>
              {!list.length && <option value="">{customers.loading ? "Loading…" : "No customers yet"}</option>}
              {list.map((c) => (
                <option key={c.customer_id} value={c.customer_id}>
                  {c.name} ({c.customer_id}){c.active ? "" : " — inactive"}
                </option>
              ))}
            </Select>
          </Field>
          {!customers.loading && !list.length && (
            <Alert tone="info">You need a customer first. <Link href="/dashboard/customers" className="font-medium underline">Add one</Link>.</Alert>
          )}

          <Field label="Amount" htmlFor="pay-amount" hint={validAmount ? `= ${formatBtc(sats)}` : "Whole sats. 1 BTC = 100,000,000 sats."}>
            <div className="relative">
              <Input id="pay-amount" inputMode="numeric" placeholder="25000" className="pr-14 text-base font-medium tabular-nums"
                value={amount} onChange={(e) => setAmount(e.target.value.trim())} />
              <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-zinc-400">sats</span>
            </div>
          </Field>

          <Field label="Description" htmlFor="pay-description" aside={<span className="text-xs text-zinc-400">Optional</span>}>
            <Input id="pay-description" placeholder="Order #1042" maxLength={255} value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>

          <div className="rounded-lg ring-1 ring-zinc-200">
            <button type="button" id="advanced-toggle" onClick={() => setAdvanced((v) => !v)} aria-expanded={advanced}
              className="flex w-full items-center justify-between px-4 py-3 text-sm font-medium text-zinc-700">
              <span className="flex items-center gap-2"><ShieldCheck className="size-4 text-zinc-400" /> Duplicate protection</span>
              <ChevronDown className={cn("size-4 text-zinc-400 transition", advanced && "rotate-180")} />
            </button>
            {advanced && (
              <div className="space-y-2 border-t border-zinc-100 px-4 py-4">
                <Field label="Idempotency key" htmlFor="pay-idem"
                  hint="Sending the same key again returns the original payment and never charges twice.">
                  <div className="flex gap-2">
                    <Input id="pay-idem" className="font-mono text-xs" maxLength={100} value={idem} onChange={(e) => setIdem(e.target.value)} />
                    <Button id="new-idem-btn" type="button" variant="secondary" onClick={() => setIdem(newIdempotencyKey())} title="New key">
                      <RefreshCw className="size-4" />
                    </Button>
                  </div>
                </Field>
              </div>
            )}
          </div>

          {error && <Alert id="pay-error">{error}</Alert>}

          <div className="flex items-center justify-between border-t border-zinc-100 pt-5">
            <p className="text-sm text-zinc-500">
              {validAmount ? <>You will charge <span className="font-semibold text-zinc-900">{formatSats(sats)} sats</span></> : "Enter an amount"}
            </p>
            <Button id="pay-btn" type="submit" size="lg" loading={loading} disabled={!list.length}>Charge customer</Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
