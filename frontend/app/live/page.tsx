"use client";
import { useState } from "react";
import { useApi } from "@/lib/api";
import { dt, money } from "@/lib/format";
import type { Decision } from "@/lib/types";
import { AccountPicker } from "@/components/AccountPicker";
import { Card, Empty, State, Table } from "@/components/ui";

const ACTION: Record<string, string> = { BUY: "買進", SELL: "賣出", HOLD: "續抱", SKIP: "觀望" };

export default function LivePage() {
  const [aid, setAid] = useState<number | null>(null);
  const dec = useApi<{ note: string; data: Decision[] }>(aid ? `/api/sim/accounts/${aid}/decisions?limit=200` : null);
  return (
    <>
      <h1>模擬交易 Live Trading</h1>
      <p className="note">非即時：系統在每個交易日收盤後（18:00 後）用當天官方日資料做決策，隔一交易日以開盤價模擬成交。每筆決策在下單前寫入，含被風控拒絕與觀望的紀錄，且不可修改。</p>
      <AccountPicker value={aid} onChange={setAid} />
      {aid === null ? <Card title="決策紀錄"><Empty /></Card> : (
        <Card title="決策紀錄（新到舊）" note={dec.data?.note}>
          <State loading={dec.loading} error={dec.error}>
            <Table testId="decisions" head={["時間", "動作", "證券", "風控", "理由", "停損價", "目標價"]}
              rows={(dec.data?.data ?? []).map((x) => [
                dt(x.decided_at), ACTION[x.action] ?? x.action, x.security_id ?? "全帳戶",
                x.approved ? "通過" : `拒絕${x.risk_rule ? `（${x.risk_rule}）` : ""}`, x.reasoning,
                money(x.planned_stop), money(x.planned_target),
              ])} />
          </State>
        </Card>
      )}
    </>
  );
}
