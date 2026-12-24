"use client";
import { useCallback, useEffect, useState } from "react";

export type Loaded<T> = { data: T | null; error: string | null; loading: boolean; reload: () => void };

/** GET a backend endpoint. Nothing is ever filled in when the request fails: the page shows the error. */
export function useApi<T>(path: string | null): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(path !== null);
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  useEffect(() => {
    if (path === null) return;
    let alive = true;
    setLoading(true);
    fetch(path, { cache: "no-store" })
      .then(async (r) => {
        if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`);
        return (await r.json()) as T;
      })
      .then((j) => alive && (setData(j), setError(null)))
      .catch((e: Error) => alive && (setData(null), setError(e.message || "request failed")))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [path, tick]);
  return { data, error, loading, reload };
}

const TOKEN_KEY = "aqt-write-token";
export const getToken = () => (typeof window === "undefined" ? "" : sessionStorage.getItem(TOKEN_KEY) || "");
export const setToken = (t: string) => sessionStorage.setItem(TOKEN_KEY, t);

/** Simulation controls only (open account, risk settings, pause/resume). The token stays in this browser tab. */
export async function write<T>(method: "POST" | "PUT", path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await r.text();
  if (!r.ok) {
    let msg = text;
    try {
      const j = JSON.parse(text);
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {}
    throw new Error(`${r.status}: ${msg}`);
  }
  return JSON.parse(text) as T;
}
