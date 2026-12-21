import Link from "next/link";
import { cn } from "@/lib/cn";

export function Logo({ href = "/", className, compact = false }: { href?: string; className?: string; compact?: boolean }) {
  return (
    <Link href={href} className={cn("inline-flex items-center gap-2.5 font-semibold tracking-tight text-zinc-900", className)}>
      <span className="grid size-8 place-items-center rounded-lg bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-sm shadow-brand-500/30">
        <svg viewBox="0 0 24 24" className="size-4.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden>
          <path d="M8 5v14M8 5h6a3 3 0 0 1 0 6H8m0 0h7a3.5 3.5 0 0 1 0 7H8M11 3v2m0 14v2" />
        </svg>
      </span>
      <span className={cn("whitespace-nowrap", compact && "text-[15px]")}>
        Crypto <span className="font-medium text-zinc-500">{compact ? "Gateway" : "Payment Gateway"}</span>
      </span>
    </Link>
  );
}
