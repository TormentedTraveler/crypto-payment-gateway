import { ArrowRight, BadgeCheck, Blocks, KeyRound, RefreshCcw, ShieldCheck, Wallet } from "lucide-react";
import Link from "next/link";
import { Logo } from "@/components/brand";

const features = [
  { icon: Wallet, title: "A wallet per customer", text: "Add a customer and the gateway creates their wallet on a Bitcoin Core node." },
  { icon: ShieldCheck, title: "Checked before money moves", text: "Customer, wallet and balance are verified first. Refusals never touch funds." },
  { icon: RefreshCcw, title: "Never charged twice", text: "Idempotency keys make retries safe: the same request returns the same payment." },
  { icon: Blocks, title: "Confirmed on chain", text: "Payments turn Completed once the network confirms the transaction." },
  { icon: KeyRound, title: "API for your servers", text: "Your backend uses an API key; your team signs in with email and password." },
  { icon: BadgeCheck, title: "Receipts with every step", text: "See exactly where each payment is in the flow, and why it stopped." },
];

const steps = ["Request received", "Customer verified", "Balance confirmed", "Transfer sent", "Confirmed on chain"];

export default function Landing() {
  return (
    <div className="min-h-screen bg-white">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <Logo />
        <nav className="flex items-center gap-2">
          <Link href="/login" id="nav-login" className="rounded-lg px-3.5 py-2 text-sm font-medium text-zinc-600 hover:text-zinc-900">
            Sign in
          </Link>
          <Link href="/signup" id="nav-signup" className="rounded-lg bg-zinc-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-zinc-800">
            Create account
          </Link>
        </nav>
      </header>

      <section className="bg-grid relative overflow-hidden border-b border-zinc-100">
        <div className="pointer-events-none absolute -top-40 left-1/2 h-96 w-[48rem] -translate-x-1/2 rounded-full bg-brand-400/20 blur-3xl" />
        <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-6 py-20 lg:grid-cols-2 lg:py-28">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1 text-xs font-medium text-zinc-600 shadow-xs ring-1 ring-zinc-200">
              <span className="size-1.5 rounded-full bg-brand-500" /> Bitcoin payments for merchants
            </span>
            <h1 className="mt-5 text-4xl font-semibold tracking-tight text-zinc-900 sm:text-5xl">
              Collect Bitcoin from your customers, <span className="text-brand-600">safely.</span>
            </h1>
            <p className="mt-5 max-w-lg text-lg leading-relaxed text-zinc-600">
              One dashboard to manage customers, take payments and follow every transaction until it is
              confirmed on chain.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/signup" className="inline-flex h-11 items-center gap-2 rounded-lg bg-zinc-900 px-5 text-[15px] font-medium text-white shadow-sm hover:bg-zinc-800">
                Get started <ArrowRight className="size-4" />
              </Link>
              <Link href="/login" className="inline-flex h-11 items-center rounded-lg bg-white px-5 text-[15px] font-medium text-zinc-800 ring-1 ring-zinc-200 hover:bg-zinc-50">
                I have an account
              </Link>
            </div>
          </div>

          <div className="rounded-2xl bg-white p-6 shadow-xl shadow-zinc-900/5 ring-1 ring-zinc-200">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs font-medium uppercase tracking-wide text-zinc-500">Payment</p>
                <p className="mt-1 text-2xl font-semibold tabular-nums">45,000 <span className="text-base font-medium text-zinc-500">sats</span></p>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 ring-1 ring-emerald-600/20">
                <span className="size-1.5 rounded-full bg-emerald-500" /> Completed
              </span>
            </div>
            <ol className="mt-6 space-y-3.5">
              {steps.map((s) => (
                <li key={s} className="flex items-center gap-3 text-sm text-zinc-700">
                  <span className="grid size-5 place-items-center rounded-full bg-emerald-500 text-white">
                    <svg viewBox="0 0 12 12" className="size-3" fill="none" stroke="currentColor" strokeWidth="2"><path d="m2.5 6 2.5 2.5 4.5-5" /></svg>
                  </span>
                  {s}
                </li>
              ))}
            </ol>
            <div className="mt-6 rounded-lg bg-zinc-50 px-3 py-2.5 font-mono text-xs text-zinc-500">tx c3db9a16b9ff0c74…5aca70</div>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-6 py-20">
        <h2 className="text-2xl font-semibold tracking-tight">Everything a payment needs</h2>
        <div className="mt-10 grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
          {features.map((f) => (
            <div key={f.title}>
              <div className="grid size-10 place-items-center rounded-lg bg-brand-50 text-brand-600 ring-1 ring-brand-500/20">
                <f.icon className="size-5" />
              </div>
              <h3 className="mt-4 font-semibold text-zinc-900">{f.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-zinc-600">{f.text}</p>
            </div>
          ))}
        </div>
      </section>

      <footer className="border-t border-zinc-100 py-8 text-center text-sm text-zinc-500">
        Runs on Bitcoin Core regtest. Test coins only, no real funds.
      </footer>
    </div>
  );
}
