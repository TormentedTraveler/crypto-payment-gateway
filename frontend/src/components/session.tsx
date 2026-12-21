"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import type { GatewayConfig, Merchant } from "@/lib/types";

interface SessionValue {
  merchant: Merchant;
  config: GatewayConfig;
  logout: () => Promise<void>;
}

const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession outside SessionProvider");
  return value;
}

/** Loads the signed-in merchant; sends people without a session to /login. */
export function SessionProvider({ children, fallback }: { children: ReactNode; fallback: ReactNode }) {
  const router = useRouter();
  const [value, setValue] = useState<Omit<SessionValue, "logout"> | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const [me, config] = await Promise.all([api<Merchant>("GET", "/merchant/me"), api<GatewayConfig>("GET", "/config")]);
      if (cancelled) return;
      if (!me.ok) {
        router.replace("/login");
        return;
      }
      setValue({
        merchant: me.data,
        config: config.ok ? config.data
          : { currency: "BTC", wallet_backend: "mock", faucet_enabled: false, signup_enabled: false, required_confirmations: 1 },
      });
    })();
    return () => { cancelled = true; };
  }, [router]);

  const logout = useCallback(async () => {
    await api("POST", "/auth/logout");
    setValue(null);              // drop the merchant's data from memory and the page
    router.replace("/login");
  }, [router]);

  if (!value) return <>{fallback}</>;
  return <SessionContext.Provider value={{ ...value, logout }}>{children}</SessionContext.Provider>;
}
