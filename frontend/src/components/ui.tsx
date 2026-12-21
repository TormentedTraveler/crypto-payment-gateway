"use client";

import { AlertCircle, CheckCircle2, Info, Loader2, X } from "lucide-react";
import { useEffect, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode,
  type SelectHTMLAttributes } from "react";
import { cn } from "@/lib/cn";
import type { PaymentStatus } from "@/lib/types";

export { cn };

// ------------------------------------------------------------------- Button
type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "brand";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
};

export function Button({ variant = "primary", size = "md", loading, className, children, disabled, ...rest }: ButtonProps) {
  const variants = {
    primary: "bg-zinc-900 text-white hover:bg-zinc-800 shadow-sm",
    brand: "bg-brand-500 text-white hover:bg-brand-600 shadow-sm",
    secondary: "bg-white text-zinc-800 ring-1 ring-inset ring-zinc-200 hover:bg-zinc-50 shadow-xs",
    ghost: "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900",
    danger: "bg-white text-red-600 ring-1 ring-inset ring-red-200 hover:bg-red-50",
  };
  const sizes = { sm: "h-8 px-3 text-sm gap-1.5", md: "h-10 px-4 text-sm gap-2", lg: "h-11 px-5 text-[15px] gap-2" };
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center rounded-lg font-medium transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-60",
        variants[variant], sizes[size], className,
      )}
      disabled={disabled || loading}
      {...rest}
    >
      {loading && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

// ------------------------------------------------------------------- Inputs
const inputBase =
  "block w-full rounded-lg border-0 bg-white px-3 py-2.5 text-sm text-zinc-900 shadow-xs ring-1 ring-inset " +
  "ring-zinc-200 placeholder:text-zinc-400 focus:ring-2 focus:ring-brand-500 focus:outline-none transition";

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(inputBase, className)} {...rest} />;
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(inputBase, "pr-8", className)} {...rest}>
      {children}
    </select>
  );
}

export function Field({ label, htmlFor, hint, children, aside }: {
  label: string; htmlFor: string; hint?: ReactNode; children: ReactNode; aside?: ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <label htmlFor={htmlFor} className="text-sm font-medium text-zinc-800">{label}</label>
        {aside}
      </div>
      {children}
      {hint && <p className="text-xs text-zinc-500">{hint}</p>}
    </div>
  );
}

// ------------------------------------------------------------------- Layout
export function Card({ className, children, id }: { className?: string; children: ReactNode; id?: string }) {
  return (
    <div id={id} className={cn("rounded-xl bg-white shadow-xs ring-1 ring-zinc-200/80", className)}>
      {children}
    </div>
  );
}

export function CardHeader({ title, description, action }: { title: ReactNode; description?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-zinc-100 px-5 py-4">
      <div>
        <h2 className="text-[15px] font-semibold text-zinc-900">{title}</h2>
        {description && <p className="mt-0.5 text-sm text-zinc-500">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-900">{title}</h1>
        {description && <p className="mt-1 text-sm text-zinc-500">{description}</p>}
      </div>
      {action}
    </div>
  );
}

// ------------------------------------------------------------------- Feedback
export function Alert({ tone = "error", id, children }: { tone?: "error" | "info" | "success"; id?: string; children: ReactNode }) {
  const tones = {
    error: { box: "bg-red-50 text-red-800 ring-red-200", Icon: AlertCircle },
    info: { box: "bg-sky-50 text-sky-800 ring-sky-200", Icon: Info },
    success: { box: "bg-emerald-50 text-emerald-800 ring-emerald-200", Icon: CheckCircle2 },
  }[tone];
  return (
    <div id={id} role={tone === "error" ? "alert" : "status"}
      className={cn("flex gap-2.5 rounded-lg px-3.5 py-3 text-sm ring-1 ring-inset", tones.box)}>
      <tones.Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div>{children}</div>
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("size-5 animate-spin text-zinc-400", className)} aria-label="Loading" />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-zinc-100", className)} />;
}

export function EmptyState({ icon, title, description, action, id }: {
  icon: ReactNode; title: string; description: string; action?: ReactNode; id?: string;
}) {
  return (
    <div id={id} className="flex flex-col items-center px-6 py-14 text-center">
      <div className="mb-4 grid size-12 place-items-center rounded-full bg-zinc-100 text-zinc-500">{icon}</div>
      <h3 className="text-sm font-semibold text-zinc-900">{title}</h3>
      <p className="mt-1 max-w-sm text-sm text-zinc-500">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

// ------------------------------------------------------------------- Badges
const STATUS_STYLE: Record<string, { label: string; cls: string; dot: string }> = {
  COMPLETED: { label: "Completed", cls: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", dot: "bg-emerald-500" },
  PENDING_CONFIRMATION: { label: "Pending", cls: "bg-amber-50 text-amber-700 ring-amber-600/20", dot: "bg-amber-500" },
  CREATED: { label: "Processing", cls: "bg-amber-50 text-amber-700 ring-amber-600/20", dot: "bg-amber-500" },
  CUSTOMER_VERIFIED: { label: "Processing", cls: "bg-amber-50 text-amber-700 ring-amber-600/20", dot: "bg-amber-500" },
  BALANCE_CONFIRMED: { label: "Processing", cls: "bg-amber-50 text-amber-700 ring-amber-600/20", dot: "bg-amber-500" },
  REJECTED: { label: "Rejected", cls: "bg-red-50 text-red-700 ring-red-600/20", dot: "bg-red-500" },
  FAILED: { label: "Failed", cls: "bg-red-50 text-red-700 ring-red-600/20", dot: "bg-red-500" },
  active: { label: "Active", cls: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", dot: "bg-emerald-500" },
  inactive: { label: "Inactive", cls: "bg-zinc-100 text-zinc-600 ring-zinc-500/20", dot: "bg-zinc-400" },
};

/** data-status carries the raw value so tests do not depend on the friendly label. */
export function StatusBadge({ status, id }: { status: PaymentStatus | "active" | "inactive"; id?: string }) {
  const s = STATUS_STYLE[status] ?? { label: status, cls: "bg-zinc-100 text-zinc-700 ring-zinc-500/20", dot: "bg-zinc-400" };
  return (
    <span id={id} data-status={status}
      className={cn("inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", s.cls)}>
      <span className={cn("size-1.5 rounded-full", s.dot)} aria-hidden />
      {s.label}
    </span>
  );
}

export function Badge({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center rounded-full bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700 ring-1 ring-inset ring-brand-500/20", className)}>
      {children}
    </span>
  );
}

// ------------------------------------------------------------------- Modal
export function Modal({ open, onClose, title, description, children, id }: {
  open: boolean; onClose: () => void; title: string; description?: string; children: ReactNode; id?: string;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto p-4 sm:items-center">
      <div className="fixed inset-0 bg-zinc-900/40 backdrop-blur-[2px]" onClick={onClose} aria-hidden />
      <div id={id} role="dialog" aria-modal="true" aria-labelledby={`${id}-title`}
        className="animate-fade-in relative w-full max-w-md rounded-2xl bg-white shadow-xl ring-1 ring-zinc-200">
        <div className="flex items-start justify-between gap-4 px-6 pt-5">
          <div>
            <h2 id={`${id}-title`} className="text-base font-semibold text-zinc-900">{title}</h2>
            {description && <p className="mt-1 text-sm text-zinc-500">{description}</p>}
          </div>
          <button type="button" onClick={onClose} className="rounded-md p-1 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-600" aria-label="Close">
            <X className="size-4" />
          </button>
        </div>
        <div className="px-6 pb-6 pt-4">{children}</div>
      </div>
    </div>
  );
}
