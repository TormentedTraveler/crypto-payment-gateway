import { CheckCircle2 } from "lucide-react";
import { Logo } from "@/components/brand";

const points = [
  "Wallets created for every customer",
  "Funds checked before anything moves",
  "Safe retries with idempotency keys",
  "Live status until confirmed on chain",
];

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_1.05fr]">
      <div className="flex flex-col bg-white px-6 py-6 sm:px-12">
        <Logo />
        <main className="flex flex-1 items-center justify-center py-12">
          <div className="w-full max-w-sm">{children}</div>
        </main>
      </div>
      <aside className="relative hidden overflow-hidden bg-zinc-950 lg:block">
        <div className="absolute -right-24 -top-24 size-[28rem] rounded-full bg-brand-500/25 blur-3xl" />
        <div className="absolute -bottom-32 -left-20 size-[22rem] rounded-full bg-brand-600/15 blur-3xl" />
        <div className="relative flex h-full flex-col justify-center px-16">
          <p className="text-sm font-medium text-brand-400">Crypto Payment Gateway</p>
          <h2 className="mt-3 max-w-md text-3xl font-semibold leading-tight tracking-tight text-white">
            Bitcoin payments your team can follow, step by step.
          </h2>
          <ul className="mt-10 space-y-4">
            {points.map((p) => (
              <li key={p} className="flex items-center gap-3 text-zinc-300">
                <CheckCircle2 className="size-5 text-brand-400" /> {p}
              </li>
            ))}
          </ul>
        </div>
      </aside>
    </div>
  );
}
