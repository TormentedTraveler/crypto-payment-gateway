"use client";

import { ArrowLeft, Blocks, Copy, RefreshCw, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { PaymentTimeline } from "@/components/payment-timeline";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { Alert, Button, Card, CardHeader, Skeleton, StatusBadge } from "@/components/ui";
import { api, describeError } from "@/lib/api";
import { formatBtc, formatDate, formatSats } from "@/lib/format";
import type { ApiError, Payment } from "@/lib/types";

function Row({ label, children, id, mono }: { label: string; children: ReactNode; id?: string; mono?: boolean }) {
  return (
    <div className="grid grid-cols-3 gap-4 px-5 py-3 text-sm">
      <dt className="text-zinc-500">{label}</dt>
      <dd id={id} className={`col-span-2 break-all text-zinc-900 ${mono ? "font-mono text-xs leading-5" : ""}`}>{children}</dd>
    </div>
  );
}

export default function PaymentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { config } = useSession();
  const toast = useToast();
  const [payment, setPayment] = useState<Payment | null>(null);
  const [notFound, setNotFound] = useState<ApiError | null>(null);
  const [replay, setReplay] = useState<boolean | null>(null);
  const [mining, setMining] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    const r = await api<Payment>("GET", `/payments/${encodeURIComponent(id)}`);
    // rejected payments come back with an error status but still carry their receipt
    const p = (r.ok ? r.data : (r.data as Payment | null)) ?? null;
    if (p?.payment_id) setPayment(p);
    else if (!r.ok) setNotFound(r.error);
  }, [id]);

  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("replay");
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read once from the URL, then fetch
    setReplay(q === null ? null : q === "1");
    load();
  }, [load]);

  const pending = payment?.status === "PENDING_CONFIRMATION";
  useEffect(() => {               // follow the payment until the network confirms it
    if (!pending) return;
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [pending, load]);

  async function mine() {
    setMining(true);
    const r = await api("POST", "/dev/mine", { blocks: 1 });
    if (!r.ok) toast(r.error.message, "error");
    else toast("Mined 1 block");
    await load();
    setMining(false);
  }

  async function refresh() {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  }

  if (notFound) {
    return (
      <div id="payment-not-found" data-code={notFound.code} className="mx-auto max-w-xl py-16 text-center">
        <h1 className="text-lg font-semibold">Payment not found</h1>
        <p className="mt-1 text-sm text-zinc-500">{notFound.message}</p>
        <Link href="/dashboard/payments" className="mt-6 inline-block text-sm font-medium underline">Back to payments</Link>
      </div>
    );
  }
  if (!payment) {
    return <div className="space-y-4"><Skeleton className="h-8 w-48" /><Skeleton className="h-64 rounded-xl" /></div>;
  }

  const error = payment.error?.code ? payment.error : null;

  return (
    <div id="receipt" className="animate-fade-in">
      <Link href="/dashboard/payments" className="mb-4 inline-flex items-center gap-1.5 text-sm text-zinc-500 hover:text-zinc-900">
        <ArrowLeft className="size-4" /> Payments
      </Link>

      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-zinc-500">Payment</p>
          <div className="mt-1 flex items-center gap-3">
            <h1 id="receipt-amount" data-amount={payment.amount} className="text-3xl font-semibold tabular-nums tracking-tight">
              {formatSats(payment.amount)} <span className="text-lg font-medium text-zinc-500">sats</span>
            </h1>
            <StatusBadge id="receipt-status" status={payment.status} />
          </div>
          <p className="mt-1 text-sm text-zinc-500">{formatBtc(payment.amount)} · {formatDate(payment.created_at)}</p>
        </div>
        <div className="flex gap-2">
          {pending && (
            <Button id="refresh-payment-btn" variant="secondary" onClick={refresh} loading={refreshing}>
              {!refreshing && <RefreshCw className="size-4" />} Refresh
            </Button>
          )}
          {pending && config.faucet_enabled && (
            <Button id="mine-btn" variant="brand" onClick={mine} loading={mining}>
              {!mining && <Blocks className="size-4" />} Mine 1 block
            </Button>
          )}
          <Link href={`/dashboard/payments/new?customer=${encodeURIComponent(payment.customer_id)}`}
            className="inline-flex h-10 items-center gap-2 rounded-lg bg-white px-4 text-sm font-medium text-zinc-800 shadow-xs ring-1 ring-inset ring-zinc-200 hover:bg-zinc-50">
            <RotateCcw className="size-4" /> Charge again
          </Link>
        </div>
      </div>

      {replay && (
        <div className="mb-6"><Alert tone="info">This request reused an idempotency key, so the original payment is shown. The customer was not charged again.</Alert></div>
      )}
      {error && (
        <div className="mb-6"><Alert id="receipt-error"><span className="font-semibold">{error.code}</span>: {describeError(error)}</Alert></div>
      )}

      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader title="Progress" description="Each step of the payment flow." />
          <div className="p-5"><PaymentTimeline payment={payment} /></div>
        </Card>
        <Card className="lg:col-span-3">
          <CardHeader title="Receipt" />
          <dl className="divide-y divide-zinc-100">
            <Row label="Payment ID" id="receipt-id" mono>{payment.payment_id}</Row>
            <Row label="Customer" id="receipt-customer" mono>{payment.customer_id}</Row>
            <Row label="Description">{payment.description || "—"}</Row>
            <Row label="Transaction" id="receipt-tx" mono>
              {payment.tx_id ? (
                <span className="inline-flex items-start gap-2">
                  {payment.tx_id}
                  <button type="button" className="text-zinc-400 hover:text-zinc-700" aria-label="Copy transaction id"
                    onClick={() => { navigator.clipboard?.writeText(payment.tx_id!); toast("Transaction id copied"); }}>
                    <Copy className="size-3.5" />
                  </button>
                </span>
              ) : "—"}
            </Row>
            <Row label="Duplicate request" id="receipt-replay">
              {replay === null ? "—" : replay ? "Yes — original payment returned, not charged again" : "No"}
            </Row>
            <Row label="Last update">{formatDate(payment.issued_at)}</Row>
          </dl>
        </Card>
      </div>
    </div>
  );
}
