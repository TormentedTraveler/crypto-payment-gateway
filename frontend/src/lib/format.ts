const SATS = 100_000_000;

export function formatSats(sats: number | null | undefined): string {
  if (sats === null || sats === undefined) return "—";
  return new Intl.NumberFormat("en-US").format(sats);
}

export function formatBtc(sats: number | null | undefined): string {
  if (sats === null || sats === undefined) return "—";
  return `${(sats / SATS).toFixed(8)} BTC`;
}

export function formatDate(iso: string): string {
  const d = new Date(iso);
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(d);
}

export function timeAgo(iso: string): string {
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return formatDate(iso);
}

export function shortId(id: string, keep = 8): string {
  return id.length > keep * 2 ? `${id.slice(0, keep)}…${id.slice(-4)}` : id;
}

/** crypto.randomUUID only exists over HTTPS/localhost; getRandomValues works everywhere. */
export function newIdempotencyKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  return "order-" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function initials(name: string): string {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("") || "?";
}
