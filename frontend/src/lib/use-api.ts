"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { ApiError } from "./types";

/** GET `path` on mount; `reload()` refetches. Responses that arrive out of order are ignored. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);

  const reload = useCallback(async () => {
    if (!path) return;
    const mine = ++seq.current;
    const r = await api<T>("GET", path);
    if (mine !== seq.current) return;
    if (r.ok) {
      setData(r.data);
      setError(null);
    } else {
      setError(r.error);
    }
    setLoading(false);
  }, [path]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetch-on-mount
    reload();
  }, [reload]);

  return { data, error, loading, reload, setData };
}
