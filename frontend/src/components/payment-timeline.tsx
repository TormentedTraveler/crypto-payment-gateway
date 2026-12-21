import { Check, X } from "lucide-react";
import { cn } from "@/lib/cn";
import type { Payment } from "@/lib/types";

const STEPS = [
  { key: "CREATED", title: "Request received", text: "Merchant authenticated, payment stored." },
  { key: "CUSTOMER_VERIFIED", title: "Customer verified", text: "Customer is known, active and has a wallet." },
  { key: "BALANCE_CONFIRMED", title: "Balance confirmed", text: "Wallet holds the amount plus the network fee." },
  { key: "PENDING_CONFIRMATION", title: "Transfer sent", text: "Coins sent to your payout address." },
  { key: "COMPLETED", title: "Confirmed on chain", text: "The network confirmed the transaction." },
] as const;

// which step a failure code stops at
const FAILED_AT: Record<string, string> = {
  CUSTOMER_NOT_FOUND: "CUSTOMER_VERIFIED", CUSTOMER_INACTIVE: "CUSTOMER_VERIFIED", WALLET_NOT_FOUND: "CUSTOMER_VERIFIED",
  INSUFFICIENT_FUNDS: "BALANCE_CONFIRMED", WALLET_UNAVAILABLE: "BALANCE_CONFIRMED", TRANSFER_FAILED: "PENDING_CONFIRMATION",
};

export type StepState = "done" | "failed" | "current" | "todo";

export function stepStates(p: Payment): Record<string, StepState> {
  const keys = STEPS.map((s) => s.key as string);
  const code = p.error?.code ?? p.failure_code ?? null;
  const failedAt = code ? FAILED_AT[code] ?? "CUSTOMER_VERIFIED" : null;
  const reached = failedAt ? keys.indexOf(failedAt) - 1 : keys.indexOf(p.status);
  return Object.fromEntries(keys.map((k, i) => [k,
    k === failedAt ? "failed" : i <= reached ? "done" : !failedAt && i === reached + 1 ? "current" : "todo"]));
}

/** The payment sequence flow as a vertical timeline. li[data-step][data-state] is what tests read. */
export function PaymentTimeline({ payment }: { payment: Payment }) {
  const states = stepStates(payment);
  return (
    <ol id="flow-steps" className="relative">
      {STEPS.map((s, i) => {
        const state = states[s.key];
        return (
          <li key={s.key} data-step={s.key} data-state={state} className="relative flex gap-4 pb-6 last:pb-0">
            {i < STEPS.length - 1 && (
              <span className={cn("absolute left-[13px] top-7 h-[calc(100%-20px)] w-0.5",
                state === "done" ? "bg-emerald-500" : "bg-zinc-200")} aria-hidden />
            )}
            <span className={cn("relative z-10 grid size-7 shrink-0 place-items-center rounded-full",
              state === "done" && "bg-emerald-500 text-white",
              state === "failed" && "bg-red-500 text-white",
              state === "current" && "bg-amber-50 ring-2 ring-inset ring-amber-400",
              state === "todo" && "bg-zinc-100")}>
              {state === "done" && <Check className="size-4" />}
              {state === "failed" && <X className="size-4" />}
              {state === "current" && <span className="size-2.5 animate-pulse rounded-full bg-amber-500" />}
            </span>
            <div className="pt-0.5">
              <p className={cn("text-sm font-medium",
                state === "failed" ? "text-red-700" : state === "todo" ? "text-zinc-400" : "text-zinc-900")}>{s.title}</p>
              <p className={cn("text-sm", state === "todo" ? "text-zinc-300" : "text-zinc-500")}>
                {state === "current" ? "Waiting for the next block…" : s.text}
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
