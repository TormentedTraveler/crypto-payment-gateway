"use client";

import { ChevronRight } from "lucide-react";
import { useRouter } from "next/navigation";
import { StatusBadge } from "./ui";
import { formatSats, shortId, timeAgo } from "@/lib/format";
import type { Payment } from "@/lib/types";

/** Rows carry data-* attributes with raw values so tests never parse formatted text. */
export function PaymentsTable({ payments, compact = false }: { payments: Payment[]; compact?: boolean }) {
  const router = useRouter();
  return (
    <div className="overflow-x-auto">
      <table id="payments-table" className="w-full text-sm">
        <thead>
          <tr className="border-b border-zinc-100 text-left text-xs font-medium uppercase tracking-wide text-zinc-500">
            <th className="px-5 py-3 font-medium">Amount</th>
            <th className="px-5 py-3 font-medium">Status</th>
            <th className="px-5 py-3 font-medium">Customer</th>
            {!compact && <th className="px-5 py-3 font-medium">Description</th>}
            {!compact && <th className="px-5 py-3 font-medium">Payment ID</th>}
            <th className="px-5 py-3 font-medium">Date</th>
            <th className="w-8" />
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {payments.map((p) => (
            <tr key={p.payment_id}
              data-payment-id={p.payment_id} data-status={p.status} data-customer={p.customer_id}
              data-amount={p.amount} data-reason={p.failure_code ?? p.error?.code ?? ""}
              onClick={() => router.push(`/dashboard/payments/${p.payment_id}`)}
              className="group cursor-pointer transition-colors hover:bg-zinc-50">
              <td className="whitespace-nowrap px-5 py-3.5">
                <span className="font-semibold tabular-nums text-zinc-900">{formatSats(p.amount)}</span>
                <span className="ml-1 text-xs text-zinc-500">sats</span>
              </td>
              <td className="px-5 py-3.5">
                <div className="flex items-center gap-2">
                  <StatusBadge status={p.status} />
                  {(p.failure_code ?? p.error?.code) && (
                    <span className="hidden text-xs text-zinc-500 sm:inline">{(p.failure_code ?? p.error?.code)!.replaceAll("_", " ").toLowerCase()}</span>
                  )}
                </div>
              </td>
              <td className="px-5 py-3.5 font-mono text-xs text-zinc-700">{p.customer_id}</td>
              {!compact && <td className="max-w-[14rem] truncate px-5 py-3.5 text-zinc-600">{p.description || "—"}</td>}
              {!compact && <td className="px-5 py-3.5 font-mono text-xs text-zinc-500">{shortId(p.payment_id)}</td>}
              <td className="whitespace-nowrap px-5 py-3.5 text-zinc-500">{timeAgo(p.created_at)}</td>
              <td className="pr-4 text-zinc-300 group-hover:text-zinc-500"><ChevronRight className="size-4" /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
