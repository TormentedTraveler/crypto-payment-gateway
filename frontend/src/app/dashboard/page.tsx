"use client";

import { ArrowRight, Check, CircleDollarSign, Clock3, CreditCard, Percent, Users } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { PaymentsTable } from "@/components/payments-table";
import { useSession } from "@/components/session";
import { Alert, Card, CardHeader, EmptyState, PageHeader, Skeleton, cn } from "@/components/ui";
import { formatBtc, formatSats } from "@/lib/format";
import type { Customer, Payment } from "@/lib/types";
import { useApi } from "@/lib/use-api";

function Stat({ label, value, sub, icon: Icon, id }: {
  label: string; value: string; sub?: string; icon: typeof Users; id: string;
}) {
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-zinc-500">{label}</p>
        <Icon className="size-4 text-zinc-400" />
      </div>
      <p id={id} className="mt-2 text-2xl font-semibold tabular-nums tracking-tight text-zinc-900">{value}</p>
      {sub && <p className="mt-1 text-xs text-zinc-500">{sub}</p>}
    </Card>
  );
}

function GettingStarted({ customers, funded, paid }: { customers: boolean; funded: boolean; paid: boolean }) {
  const steps = [
    { done: customers, title: "Add your first customer", text: "A wallet is created for them automatically.", href: "/dashboard/customers" },
    { done: funded, title: "Fund their wallet", text: "Use the test-network faucet on the Customers page.", href: "/dashboard/customers" },
    { done: paid, title: "Collect a payment", text: "Charge the customer and watch each step.", href: "/dashboard/payments/new" },
  ];
  return (
    <Card id="getting-started" className="mb-8 overflow-hidden">
      <CardHeader title="Get started" description="Three steps to your first Bitcoin payment." />
      <ol className="divide-y divide-zinc-100">
        {steps.map((s, i) => (
          <li key={s.title}>
            <Link href={s.href} className="flex items-center gap-4 px-5 py-4 hover:bg-zinc-50">
              <span className={cn("grid size-7 shrink-0 place-items-center rounded-full text-xs font-semibold",
                s.done ? "bg-emerald-500 text-white" : "bg-zinc-100 text-zinc-600")}>
                {s.done ? <Check className="size-4" /> : i + 1}
              </span>
              <div className="flex-1">
                <p className={cn("text-sm font-medium", s.done ? "text-zinc-400 line-through" : "text-zinc-900")}>{s.title}</p>
                <p className="text-sm text-zinc-500">{s.text}</p>
              </div>
              {!s.done && <ArrowRight className="size-4 text-zinc-400" />}
            </Link>
          </li>
        ))}
      </ol>
    </Card>
  );
}

export default function OverviewPage() {
  const { merchant } = useSession();
  const payments = useApi<Payment[]>("/payments?limit=200");
  const customers = useApi<Customer[]>("/customers");
  const [welcome, setWelcome] = useState(false);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read once from the URL
    setWelcome(new URLSearchParams(window.location.search).has("welcome"));
  }, []);

  const list = payments.data ?? [];
  const completed = list.filter((p) => p.status === "COMPLETED");
  const pending = list.filter((p) => p.status === "PENDING_CONFIRMATION");
  const finished = list.filter((p) => ["COMPLETED", "REJECTED", "FAILED"].includes(p.status));
  const collected = completed.reduce((sum, p) => sum + p.amount, 0);
  const successRate = finished.length ? Math.round((completed.length / finished.length) * 100) : null;
  const custList = customers.data ?? [];
  const loading = payments.loading || customers.loading;
  const showChecklist = !loading && (custList.length === 0 || list.length === 0);

  return (
    <div className="animate-fade-in">
      <PageHeader title={`Hello, ${merchant.name}`} description="Here is how your payments are doing." />

      {welcome && (
        <div className="mb-6"><Alert id="welcome-banner" tone="success">Your account is ready. Follow the steps below to take your first payment.</Alert></div>
      )}

      <div className="mb-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {loading ? [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[118px] rounded-xl" />) : (
          <>
            <Stat id="stat-collected" label="Collected" icon={CircleDollarSign} value={`${formatSats(collected)} sats`} sub={formatBtc(collected)} />
            <Stat id="stat-pending" label="Awaiting confirmation" icon={Clock3} value={String(pending.length)}
              sub={`${formatSats(pending.reduce((s, p) => s + p.amount, 0))} sats in flight`} />
            <Stat id="stat-success" label="Success rate" icon={Percent} value={successRate === null ? "—" : `${successRate}%`}
              sub={`${finished.length} finished payments`} />
            <Stat id="stat-customers" label="Customers" icon={Users} value={String(custList.length)}
              sub={`${custList.filter((c) => c.active).length} active`} />
          </>
        )}
      </div>

      {showChecklist && (
        <GettingStarted customers={custList.length > 0} funded={custList.some((c) => (c.balance ?? 0) > 0)} paid={list.length > 0} />
      )}

      <Card className="overflow-hidden">
        <CardHeader title="Recent payments" action={
          <Link href="/dashboard/payments" className="text-sm font-medium text-zinc-600 hover:text-zinc-900">View all</Link>
        } />
        {loading ? <div className="space-y-3 p-5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-8" />)}</div>
          : list.length === 0 ? (
            <EmptyState icon={<CreditCard className="size-5" />} title="No payments yet"
              description="Payments you collect will appear here with their status." />
          ) : <PaymentsTable payments={list.slice(0, 6)} compact />}
      </Card>
    </div>
  );
}
