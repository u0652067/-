"use client";
import { useEffect } from "react";
import { useApi } from "@/lib/api";
import type { AccountsResp } from "@/lib/types";

/** Lists the simulated accounts the backend has; picks the first one when none is chosen. */
export function AccountPicker({ value, onChange }: { value: number | null; onChange: (id: number) => void }) {
  const { data } = useApi<AccountsResp>("/api/sim/accounts");
  const list = data?.data ?? [];
  useEffect(() => {
    if (value === null && list.length) onChange(list[0].account_id);
  }, [value, list, onChange]);
  if (!list.length) return null;
  return (
    <label className="picker">
      模擬帳戶{" "}
      <select value={value ?? ""} onChange={(e) => onChange(Number(e.target.value))} data-testid="account-picker">
        {list.map((a) => <option key={a.account_id} value={a.account_id}>#{a.account_id} {a.name}</option>)}
      </select>
    </label>
  );
}
