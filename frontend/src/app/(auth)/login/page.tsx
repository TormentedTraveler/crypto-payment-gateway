"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { PasswordInput } from "@/components/password-input";
import { Alert, Button, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import type { Merchant } from "@/lib/types";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!email.trim() || !password) {
      setError("Enter your email and password.");
      return;
    }
    setLoading(true);
    const r = await api<Merchant>("POST", "/auth/login", { email, password });
    setLoading(false);
    if (!r.ok) {
      setError(r.error.message);
      return;
    }
    router.replace("/dashboard");
  }

  return (
    <div className="animate-fade-in">
      <h1 className="text-2xl font-semibold tracking-tight">Welcome back</h1>
      <p className="mt-1.5 text-sm text-zinc-500">Sign in to your merchant dashboard.</p>

      <form id="login-form" onSubmit={submit} noValidate className="mt-8 space-y-5">
        <Field label="Email" htmlFor="login-email">
          <Input id="login-email" type="email" autoComplete="email" placeholder="you@business.com"
            value={email} onChange={(e) => setEmail(e.target.value)} autoFocus />
        </Field>
        <Field label="Password" htmlFor="login-password">
          <PasswordInput id="login-password" autoComplete="current-password" placeholder="••••••••"
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        {error && <Alert id="login-error">{error}</Alert>}
        <Button id="login-btn" type="submit" size="lg" className="w-full" loading={loading}>Sign in</Button>
      </form>

      <p className="mt-8 text-center text-sm text-zinc-500">
        New here?{" "}
        <Link href="/signup" id="to-signup" className="font-medium text-zinc-900 underline-offset-4 hover:underline">
          Create an account
        </Link>
      </p>
    </div>
  );
}
