"use client";

import { CreditCard, Plus, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { PaymentsTable } from "@/components/payments-table";
import { Button, Card, EmptyState, PageHeader, Skeleton, cn } from "@/components/ui";
import type { Payment } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const FILTERS = [
  { key: "all", label: "All", match: () => true },
  { key: "completed", label: "Completed", match: (p: Payment) => p.status === "COMPLETED" },
  { key: "pending", label: "Pending", match: (p: Payment) => !["COMPLETED", "REJECTED", "FAILED"].includes(p.status) },
  { key: "failed", label: "Failed", match: (p: Payment) => ["REJECTED", "FAILED"].includes(p.status) },
] as const;

export default function PaymentsPage() {
  const { data, loading, reload } = useApi<Payment[]>("/payments?limit=200");
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["key"]>("all");
  const [refreshing, setRefreshing] = useState(false);
  // bumps after every load, so automated tests can wait for a real refresh
  const [loads, setLoads] = useState(0);

  const counts = useMemo(() => Object.fromEntries(FILTERS.map((f) => [f.key, (data ?? []).filter(f.match).length])), [data]);
  const shown = (data ?? []).filter(FILTERS.find((f) => f.key === filter)!.match);

  async function refresh() {
    setRefreshing(true);
    await reload();
    setRefreshing(false);
    setLoads((n) => n + 1);
  }

  return (
    <div className="animate-fade-in">
      <PageHeader title="Payments" description="Every payment, newest first. Click one to see its receipt."
        action={
          <div className="flex gap-2">
            <Button id="refresh-payments-btn" variant="secondary" onClick={refresh} loading={refreshing}>
              {!refreshing && <RefreshCw className="size-4" />} Refresh
            </Button>
            <Link href="/dashboard/payments/new" className="inline-flex h-10 items-center gap-2 rounded-lg bg-zinc-900 px-4 text-sm font-medium text-white shadow-sm hover:bg-zinc-800">
              <Plus className="size-4" /> New payment
            </Link>
          </div>
        } />

      <div className="mb-4 inline-flex rounded-lg bg-zinc-100 p-1" role="tablist">
        {FILTERS.map((f) => (
          <button key={f.key} id={`filter-${f.key}`} role="tab" aria-selected={filter === f.key} onClick={() => setFilter(f.key)}
            className={cn("rounded-md px-3 py-1.5 text-sm font-medium transition",
              filter === f.key ? "bg-white text-zinc-900 shadow-sm" : "text-zinc-600 hover:text-zinc-900")}>
            {f.label} <span className="ml-1 text-xs text-zinc-400">{counts[f.key] ?? 0}</span>
          </button>
        ))}
      </div>

      <Card className="overflow-hidden">
        <div id="payments-panel" data-loads={loads} data-loading={loading || refreshing}>
          {loading ? <div className="space-y-3 p-5">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-9" />)}</div>
            : shown.length === 0 ? (
              <EmptyState id="payments-empty" icon={<CreditCard className="size-5" />}
                title={filter === "all" ? "No payments yet" : "Nothing here"}
                description={filter === "all" ? "Collect your first payment to see it here." : "No payments match this filter."} />
            ) : <PaymentsTable payments={shown} />}
        </div>
      </Card>
    </div>
  );
}
