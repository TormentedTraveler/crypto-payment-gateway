"use client";

import { Coins, CreditCard, Plus, Search, Users } from "lucide-react";
import Link from "next/link";
import { useMemo, useState, type FormEvent } from "react";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { Alert, Button, Card, EmptyState, Field, Input, Modal, PageHeader, Skeleton, StatusBadge, cn } from "@/components/ui";
import { api } from "@/lib/api";
import { formatBtc, formatSats, initials } from "@/lib/format";
import type { Customer } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const PRESETS = [10_000, 100_000, 1_000_000];

function AddCustomerModal({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (c: Customer) => void }) {
  const [id, setId] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  function close() {
    setId(""); setName(""); setEmail(""); setError("");
    onClose();
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(id.trim())) return setError("Customer ID can use letters, digits, '-' and '_' (up to 64).");
    if (!name.trim()) return setError("Enter the customer's name.");
    setLoading(true);
    const r = await api<Customer>("POST", "/customers", { customer_id: id.trim(), name, email });
    setLoading(false);
    if (!r.ok) return setError(r.error.code === "CUSTOMER_EXISTS" ? `A customer with ID "${id.trim()}" already exists.` : r.error.message);
    onCreated(r.data);
    close();
  }

  return (
    <Modal id="customer-modal" open={open} onClose={close} title="Add customer"
      description="The gateway creates a Bitcoin wallet for this customer.">
      <form onSubmit={submit} noValidate className="space-y-4">
        <Field label="Customer ID" htmlFor="customer-id" hint="Your own reference, e.g. a user ID. Cannot be changed later.">
          <Input id="customer-id" placeholder="alice-01" maxLength={64} value={id} onChange={(e) => setId(e.target.value)} autoFocus />
        </Field>
        <Field label="Full name" htmlFor="customer-name">
          <Input id="customer-name" placeholder="Alice Example" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Email" htmlFor="customer-email" aside={<span className="text-xs text-zinc-400">Optional</span>}>
          <Input id="customer-email" type="email" placeholder="alice@example.com" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        {error && <Alert id="customer-error">{error}</Alert>}
        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="secondary" onClick={close}>Cancel</Button>
          <Button id="create-customer-btn" type="submit" loading={loading}>Add customer</Button>
        </div>
      </form>
    </Modal>
  );
}

function FundModal({ customer, onClose, onFunded }: { customer: Customer | null; onClose: () => void; onFunded: (c: Customer) => void }) {
  const [amount, setAmount] = useState("100000");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const sats = Number(amount);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!customer) return;
    if (!Number.isInteger(sats) || sats < 1_000) return setError("Enter a whole number of at least 1,000 sats.");
    setLoading(true);
    const r = await api<Customer>("POST", `/customers/${encodeURIComponent(customer.customer_id)}/fund`, { amount: sats });
    setLoading(false);
    if (!r.ok) return setError(r.error.message);
    onFunded(r.data);
    onClose();
  }

  return (
    <Modal id="fund-modal" open={!!customer} onClose={onClose} title="Fund wallet"
      description={customer ? `Send test coins to ${customer.name}'s wallet. Funds are confirmed right away.` : undefined}>
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="flex gap-2">
          {PRESETS.map((p) => (
            <button key={p} type="button" onClick={() => setAmount(String(p))}
              className={cn("flex-1 rounded-lg px-2 py-2 text-sm font-medium ring-1 ring-inset transition",
                sats === p ? "bg-zinc-900 text-white ring-zinc-900" : "bg-white text-zinc-700 ring-zinc-200 hover:bg-zinc-50")}>
              {formatSats(p)}
            </button>
          ))}
        </div>
        <Field label="Amount (sats)" htmlFor="fund-amount" hint={Number.isFinite(sats) && sats > 0 ? `= ${formatBtc(sats)}` : "Minimum 1,000 sats"}>
          <Input id="fund-amount" inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^\d]/g, ""))} />
        </Field>
        {error && <Alert id="fund-error">{error}</Alert>}
        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
          <Button id="fund-submit" type="submit" variant="brand" loading={loading}><Coins className="size-4" /> Fund wallet</Button>
        </div>
      </form>
    </Modal>
  );
}

export default function CustomersPage() {
  const { config } = useSession();
  const toast = useToast();
  const { data, loading, reload, setData } = useApi<Customer[]>("/customers");
  const [adding, setAdding] = useState(false);
  const [funding, setFunding] = useState<Customer | null>(null);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  const customers = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (data ?? []).filter((c) => !q || [c.customer_id, c.name, c.email].some((v) => v.toLowerCase().includes(q)));
  }, [data, query]);

  function replace(updated: Customer) {
    setData((list) => (list ?? []).map((c) => (c.customer_id === updated.customer_id ? { ...c, ...updated } : c)));
  }

  async function toggle(c: Customer) {
    setBusy(c.customer_id);
    const r = await api<Customer>("PATCH", `/customers/${encodeURIComponent(c.customer_id)}`, { active: !c.active });
    setBusy(null);
    if (!r.ok) return toast(r.error.message, "error");
    replace(r.data);
    toast(`${r.data.name} ${r.data.active ? "activated" : "deactivated"}`);
  }

  return (
    <div className="animate-fade-in">
      <PageHeader title="Customers" description="People you collect payments from. Each one has their own wallet."
        action={<Button id="add-customer-btn" onClick={() => setAdding(true)}><Plus className="size-4" /> Add customer</Button>} />

      <Card className="overflow-hidden">
        <div className="flex items-center gap-3 border-b border-zinc-100 px-5 py-3">
          <Search className="size-4 text-zinc-400" />
          <input id="customer-search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by name, ID or email"
            className="flex-1 bg-transparent text-sm outline-none placeholder:text-zinc-400" />
        </div>

        {loading ? <div className="space-y-3 p-5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-10" />)}</div>
          : (data ?? []).length === 0 ? (
            <EmptyState id="customers-empty" icon={<Users className="size-5" />} title="No customers yet"
              description="Add a customer to create their wallet and start collecting payments."
              action={<Button onClick={() => setAdding(true)}><Plus className="size-4" /> Add customer</Button>} />
          ) : (
            <div className="overflow-x-auto">
              <table id="customers-table" className="w-full text-sm">
                <thead>
                  <tr className="border-b border-zinc-100 text-left text-xs font-medium uppercase tracking-wide text-zinc-500">
                    <th className="px-5 py-3 font-medium">Customer</th>
                    <th className="px-5 py-3 font-medium">Status</th>
                    <th className="px-5 py-3 text-right font-medium">Wallet balance</th>
                    <th className="px-5 py-3" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100">
                  {customers.map((c) => (
                    <tr key={c.customer_id} data-customer-id={c.customer_id} data-status={c.active ? "active" : "inactive"}
                      data-balance={c.balance ?? ""} className="hover:bg-zinc-50/60">
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-3">
                          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-zinc-100 text-xs font-semibold text-zinc-600">{initials(c.name)}</span>
                          <div className="min-w-0">
                            <p className="customer-name truncate font-medium text-zinc-900">{c.name}</p>
                            <p className="truncate text-xs text-zinc-500"><span className="font-mono">{c.customer_id}</span>{c.email && ` · ${c.email}`}</p>
                          </div>
                        </div>
                      </td>
                      <td className="px-5 py-3.5"><StatusBadge status={c.active ? "active" : "inactive"} /></td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-right">
                        <p className="balance font-semibold tabular-nums text-zinc-900">{c.balance === null ? "Unavailable" : `${formatSats(c.balance)} sats`}</p>
                        <p className="text-xs text-zinc-500">{formatBtc(c.balance)}</p>
                      </td>
                      <td className="px-5 py-3.5">
                        <div className="flex justify-end gap-1.5">
                          {config.faucet_enabled && (
                            <Button size="sm" variant="secondary" className="fund-btn" onClick={() => setFunding(c)}><Coins className="size-3.5" /> Fund</Button>
                          )}
                          <Link href={`/dashboard/payments/new?customer=${encodeURIComponent(c.customer_id)}`}
                            className={cn("charge-btn inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-sm font-medium ring-1 ring-inset ring-zinc-200 hover:bg-zinc-50",
                              !c.active && "pointer-events-none opacity-50")}>
                            <CreditCard className="size-3.5" /> Charge
                          </Link>
                          <Button size="sm" variant="ghost" className="toggle-active" loading={busy === c.customer_id} onClick={() => toggle(c)}>
                            {c.active ? "Deactivate" : "Activate"}
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {customers.length === 0 && <p className="px-5 py-8 text-center text-sm text-zinc-500">No customers match “{query}”.</p>}
            </div>
          )}
      </Card>

      <AddCustomerModal open={adding} onClose={() => setAdding(false)}
        onCreated={(c) => { toast(`Customer ${c.customer_id} added`); reload(); }} />
      <FundModal customer={funding} onClose={() => setFunding(null)}
        onFunded={(c) => { replace(c); toast(`Funded ${c.customer_id} — new balance ${formatSats(c.balance)} sats`); }} />
    </div>
  );
}
