"use client";

import { Code2, CreditCard, LayoutDashboard, LogOut, Menu, Plus, Users, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Logo } from "@/components/brand";
import { SessionProvider, useSession } from "@/components/session";
import { Badge, Spinner, cn } from "@/components/ui";
import { initials } from "@/lib/format";

const NAV = [
  { href: "/dashboard", label: "Overview", icon: LayoutDashboard, id: "nav-overview" },
  { href: "/dashboard/payments", label: "Payments", icon: CreditCard, id: "nav-payments" },
  { href: "/dashboard/customers", label: "Customers", icon: Users, id: "nav-customers" },
  { href: "/dashboard/developers", label: "Developers", icon: Code2, id: "nav-developers" },
];

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { merchant, logout } = useSession();
  const [leaving, setLeaving] = useState(false);
  return (
    <div className="flex h-full flex-col">
      <div className="px-5 py-5"><Logo href="/dashboard" compact /></div>
      <nav className="flex-1 space-y-0.5 px-3">
        {NAV.map((item) => {
          const active = item.href === "/dashboard" ? pathname === item.href : pathname.startsWith(item.href);
          return (
            <Link key={item.href} href={item.href} id={item.id} onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                active ? "bg-zinc-900 text-white shadow-sm" : "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900",
              )}>
              <item.icon className="size-4" />
              {item.label}
            </Link>
          );
        })}
      </nav>
      <div className="border-t border-zinc-200/80 p-3">
        <div className="flex items-center gap-3 rounded-lg px-2 py-2">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-zinc-700 to-zinc-900 text-xs font-semibold text-white">
            {initials(merchant.name)}
          </span>
          <div className="min-w-0 flex-1">
            <p id="merchant-name" className="truncate text-sm font-medium text-zinc-900">{merchant.name}</p>
            <p className="truncate text-xs text-zinc-500">{merchant.email ?? "API-key account"}</p>
          </div>
          <button id="logout-btn" type="button" title="Sign out" aria-label="Sign out" disabled={leaving}
            onClick={async () => { setLeaving(true); await logout(); }}
            className="rounded-md p-2 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700">
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

function Shell({ children }: { children: ReactNode }) {
  const { config } = useSession();
  const [menuOpen, setMenuOpen] = useState(false);
  const network = config.wallet_backend === "bitcoin" ? (config.faucet_enabled ? "Bitcoin regtest" : "Bitcoin") : "Mock wallet";
  return (
    <div className="min-h-screen lg:pl-64">
      <aside className="fixed inset-y-0 left-0 hidden w-64 border-r border-zinc-200/80 bg-white lg:block">
        <Sidebar />
      </aside>
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-zinc-900/40" onClick={() => setMenuOpen(false)} />
          <aside className="animate-fade-in absolute inset-y-0 left-0 w-72 bg-white shadow-xl">
            <button className="absolute right-3 top-5 rounded-md p-1.5 text-zinc-500" onClick={() => setMenuOpen(false)} aria-label="Close menu">
              <X className="size-5" />
            </button>
            <Sidebar onNavigate={() => setMenuOpen(false)} />
          </aside>
        </div>
      )}
      <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-zinc-200/80 bg-white/80 px-4 backdrop-blur sm:px-8">
        <button className="rounded-md p-2 text-zinc-600 lg:hidden" onClick={() => setMenuOpen(true)} aria-label="Open menu">
          <Menu className="size-5" />
        </button>
        <Badge className="gap-1.5"><span className="size-1.5 rounded-full bg-brand-500" />{network}</Badge>
        <div className="flex-1" />
        <Link href="/dashboard/payments/new" id="header-new-payment"
          className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-zinc-900 px-3.5 text-sm font-medium text-white shadow-sm hover:bg-zinc-800">
          <Plus className="size-4" /> New payment
        </Link>
      </header>
      <main id="app-view" className="mx-auto max-w-6xl px-4 py-8 sm:px-8">{children}</main>
    </div>
  );
}

export default function DashboardLayout({ children }: LayoutProps<"/dashboard">) {
  return (
    <SessionProvider fallback={<div className="grid min-h-screen place-items-center"><Spinner className="size-6" /></div>}>
      <Shell>{children}</Shell>
    </SessionProvider>
  );
}
