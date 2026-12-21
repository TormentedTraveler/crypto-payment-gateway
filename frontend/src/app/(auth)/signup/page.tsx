"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { PasswordInput } from "@/components/password-input";
import { Alert, Button, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import type { Merchant } from "@/lib/types";

export default function SignupPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const strongEnough = password.length >= 8;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!name.trim()) return setError("Enter your business name.");
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(email.trim())) return setError("Enter a valid email address.");
    if (!strongEnough) return setError("Use at least 8 characters for your password.");
    setLoading(true);
    const r = await api<Merchant>("POST", "/auth/signup", { name, email, password });
    setLoading(false);
    if (!r.ok) {
      setError(r.error.code === "EMAIL_TAKEN" ? "An account with this email already exists. Try signing in." : r.error.message);
      return;
    }
    router.replace("/dashboard?welcome=1");
  }

  return (
    <div className="animate-fade-in">
      <h1 className="text-2xl font-semibold tracking-tight">Create your account</h1>
      <p className="mt-1.5 text-sm text-zinc-500">Start accepting Bitcoin payments in a few minutes.</p>

      <form id="signup-form" onSubmit={submit} noValidate className="mt-8 space-y-5">
        <Field label="Business name" htmlFor="signup-name">
          <Input id="signup-name" autoComplete="organization" placeholder="Acme Coffee" maxLength={100}
            value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </Field>
        <Field label="Work email" htmlFor="signup-email">
          <Input id="signup-email" type="email" autoComplete="email" placeholder="you@business.com"
            value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" htmlFor="signup-password"
          hint={<span className={strongEnough ? "text-emerald-600" : undefined}>
            {strongEnough ? "✓ " : ""}At least 8 characters
          </span>}>
          <PasswordInput id="signup-password" autoComplete="new-password" placeholder="••••••••" maxLength={128}
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        {error && <Alert id="signup-error">{error}</Alert>}
        <Button id="signup-btn" type="submit" size="lg" className="w-full" loading={loading}>Create account</Button>
      </form>

      <p className="mt-8 text-center text-sm text-zinc-500">
        Already have an account?{" "}
        <Link href="/login" id="to-login" className="font-medium text-zinc-900 underline-offset-4 hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
