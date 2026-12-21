import type { ApiError } from "./types";

/** Result of a gateway call. Error responses can still carry a body (e.g. a rejected payment). */
export type ApiResult<T> =
  | { ok: true; status: number; data: T }
  | { ok: false; status: number; error: ApiError; data: unknown };

// Every request goes through the Next.js proxy (/api/*), so the browser only talks to one origin
// and the HttpOnly session cookie is sent automatically. The custom header is the gateway's CSRF
// check: a cross-site page cannot add it without a CORS preflight, which the gateway refuses.
export async function api<T>(method: string, path: string, body?: unknown): Promise<ApiResult<T>> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "X-Requested-With": "pgs-dashboard",
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    return { ok: false, status: 0, error: { code: "NETWORK", message: "Cannot reach the server. Check your connection." }, data: null };
  }
  let data: unknown = null;
  if (res.status !== 204) {
    try {
      data = await res.json();
    } catch {
      data = null;
    }
  }
  if (res.ok) return { ok: true, status: res.status, data: data as T };
  const error = (data as { error?: ApiError } | null)?.error ?? {
    code: `HTTP_${res.status}`,
    message: "Something went wrong. Please try again.",
  };
  return { ok: false, status: res.status, error, data };
}

/** Friendlier wording for the error codes people actually see. */
export function describeError(e: ApiError): string {
  const friendly: Record<string, string> = {
    INSUFFICIENT_FUNDS: "The customer's wallet does not have enough funds for this amount plus the network fee.",
    CUSTOMER_INACTIVE: "This customer is deactivated. Activate them before charging.",
    CUSTOMER_NOT_FOUND: "This customer does not exist for your account.",
    WALLET_NOT_FOUND: "The customer's wallet could not be found on the node.",
    WALLET_UNAVAILABLE: "The wallet node is not reachable right now. Try again in a moment.",
    TRANSFER_FAILED: "The wallet node refused the transfer.",
    IDEMPOTENCY_CONFLICT: "This idempotency key was already used for a different payment. Generate a new key.",
  };
  return friendly[e.code] ?? e.message;
}
