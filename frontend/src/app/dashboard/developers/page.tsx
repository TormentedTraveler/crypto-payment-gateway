"use client";

import { Check, Copy, KeyRound, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { Alert, Button, Card, CardHeader, Input, Modal, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";

function CopyButton({ text, id }: { text: string; id?: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button id={id} type="button" variant="secondary" size="sm" onClick={() => {
      navigator.clipboard?.writeText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1500);
    }}>
      {done ? <Check className="size-3.5 text-emerald-600" /> : <Copy className="size-3.5" />} {done ? "Copied" : "Copy"}
    </Button>
  );
}

export default function DevelopersPage() {
  const { merchant } = useSession();
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const [rotating, setRotating] = useState(false);
  const [newKey, setNewKey] = useState("");
  const [origin, setOrigin] = useState("https://your-gateway");

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- window only exists in the browser
    setOrigin(window.location.origin);
  }, []);

  async function rotate() {
    setRotating(true);
    const r = await api<{ api_key: string }>("POST", "/merchant/api-key");
    setRotating(false);
    setConfirming(false);
    if (!r.ok) return toast(r.error.message, "error");
    setNewKey(r.data.api_key);
    toast("New API key created");
  }

  const curl = `curl -X POST ${origin}/api/payments \\
  -H "X-API-Key: ${newKey || "<your API key>"}" \\
  -H "Content-Type: application/json" \\
  -d '{"customer_id": "alice-01", "amount": 25000,
       "currency": "BTC", "idempotency_key": "order-1042"}'`;

  return (
    <div className="animate-fade-in">
      <PageHeader title="Developers" description="Connect your own backend to the gateway." />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="API key" description="Your servers send this in the X-API-Key header. Keep it secret." />
          <div className="space-y-4 p-5">
            {newKey ? (
              <div id="api-key-result" className="space-y-3">
                <Alert tone="success">Copy your key now. For your security it will not be shown again.</Alert>
                <div className="flex gap-2">
                  <Input id="new-api-key" readOnly value={newKey} className="font-mono text-xs" onFocus={(e) => e.currentTarget.select()} />
                  <CopyButton text={newKey} id="copy-api-key" />
                </div>
              </div>
            ) : (
              <div className="flex items-center gap-3 rounded-lg bg-zinc-50 px-4 py-3 ring-1 ring-zinc-200">
                <KeyRound className="size-4 text-zinc-400" />
                <span className="font-mono text-sm tracking-widest text-zinc-400">••••••••••••••••••••••••</span>
              </div>
            )}
            <p className="text-sm text-zinc-500">
              Keys are stored as a hash, so we cannot show an existing key. Generate a new one if you lost it —
              the old key stops working immediately.
            </p>
            <Button id="rotate-key-btn" variant="secondary" onClick={() => setConfirming(true)}>
              <KeyRound className="size-4" /> Generate new API key
            </Button>
          </div>
        </Card>

        <Card>
          <CardHeader title="Payout address" description="Every payment you collect is sent here." />
          <div className="space-y-3 p-5">
            <div className="flex gap-2">
              <Input id="payout-address" readOnly value={merchant.payout_address} className="font-mono text-xs" />
              <CopyButton text={merchant.payout_address} />
            </div>
            <p className="text-sm text-zinc-500">Merchant ID: <span className="font-mono text-xs text-zinc-700">{merchant.merchant_id}</span></p>
          </div>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader title="Collect a payment from your server" description="Same flow as the dashboard. Repeating a request with the same idempotency key never charges twice." />
          <div className="p-5">
            <pre className="overflow-x-auto rounded-lg bg-zinc-950 p-4 font-mono text-xs leading-relaxed text-zinc-100"><code>{curl}</code></pre>
            <p className="mt-3 text-sm text-zinc-500">
              Responses: <code className="rounded bg-zinc-100 px-1">201</code> receipt, <code className="rounded bg-zinc-100 px-1">200</code> replay
              of the same key, <code className="rounded bg-zinc-100 px-1">402</code> insufficient funds, <code className="rounded bg-zinc-100 px-1">403</code> inactive
              customer, <code className="rounded bg-zinc-100 px-1">409</code> key reused with other data.
            </p>
          </div>
        </Card>
      </div>

      <Modal id="rotate-modal" open={confirming} onClose={() => setConfirming(false)} title="Generate a new API key?">
        <div className="flex gap-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-800 ring-1 ring-amber-200">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />
          Your current key stops working right away. Any server using it must be updated.
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirming(false)}>Cancel</Button>
          <Button id="rotate-confirm" onClick={rotate} loading={rotating}>Generate key</Button>
        </div>
      </Modal>
    </div>
  );
}
