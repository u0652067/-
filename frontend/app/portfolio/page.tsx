"use client";
import { useState } from "react";
import { useApi } from "@/lib/api";
import { dt, money, num, pct, signClass } from "@/lib/format";
import type { AccountsResp, ClosedTrade, Fill } from "@/lib/types";
import { AccountPicker } from "@/components/AccountPicker";
import { Card, Empty, Stat, State, Table } from "@/components/ui";
import { EquityChart, type Point } from "@/components/EquityChart";

const EXIT: Record<string, string> = { STOP: "停損", TARGET: "停利", TRAIL: "移動停利", SIGNAL: "策略訊號" };

export default function PortfolioPage() {
  const [aid, setAid] = useState<number | null>(null);
  const accts = useApi<AccountsResp>("/api/sim/accounts");
  const a = accts.data?.data.find((x) => x.account_id === aid) ?? null;
  const eq = useApi<{ data: Point[] }>(aid ? `/api/sim/accounts/${aid}/equity` : null);
  const tr = useApi<{ note: string; fills: Fill[]; closed_trades: ClosedTrade[] }>(aid ? `/api/sim/accounts/${aid}/trades` : null);
  const p = a?.performance;
  return (
    <>
      <h1>持倉與績效 Portfolio</h1>
      <AccountPicker value={aid} onChange={setAid} />
      <State loading={accts.loading} error={accts.error} empty={!accts.data?.data.length}>
        {a && p ? (
          <>
            <Card title="績效（模擬，全部已扣手續費、證交稅、滑價）">
              <div className="stats">
                <Stat label="初始本金" value={money(a.initial_capital)} />
                <Stat label="總資產" value={money(a.latest_equity?.total ?? a.initial_capital)} />
                <Stat label="現金" value={money(a.cash)} />
                <Stat label="總報酬率" value={pct(p.total_return)} cls={signClass(p.total_return)} />
                <Stat label="最大回撤" value={pct(p.max_drawdown)} />
                <Stat label="已平倉筆數" value={p.closed_trades} />
                <Stat label="勝率（只計已平倉）" value={pct(p.win_rate, 0)} />
                <Stat label="盈虧比" value={num(p.profit_factor, 2)} />
                <Stat label="平均獲利" value={money(p.avg_win)} />
                <Stat label="平均虧損" value={money(p.avg_loss)} />
                <Stat label="每筆期望值" value={money(p.expectancy_per_trade)} />
                <Stat label="累計交易成本" value={money(p.costs_total)} />
              </div>
            </Card>
            <Card title="權益曲線"><State loading={eq.loading} error={eq.error}><EquityChart points={eq.data?.data ?? []} /></State></Card>
            <Card title="目前持倉">
              <Table testId="positions" head={["代號", "股數", "平均成本（含買進手續費）"]}
                rows={a.positions.map((x) => [x.code, x.quantity.toLocaleString(), money(x.avg_cost)])} />
            </Card>
            <Card title="已平倉交易（含虧損，全部保留）">
              <State loading={tr.loading} error={tr.error}>
                <Table testId="closed" head={["證券", "進場", "出場", "股數", "淨損益", "報酬率", "出場原因", "持有天數"]}
                  rows={(tr.data?.closed_trades ?? []).map((t) => [
                    t.security_id, dt(t.entry_time), dt(t.exit_time), t.quantity,
                    <span key="p" className={signClass(Number(t.net_pnl))}>{money(t.net_pnl)}</span>,
                    pct(t.return_pct), EXIT[t.exit_reason] ?? t.exit_reason, t.holding_days,
                  ])} />
              </State>
            </Card>
            <Card title="成交明細" note="價格來源：官方日資料開盤價（非即時）。">
              <State loading={tr.loading} error={tr.error}>
                <Table testId="fills" head={["時間", "證券", "買賣", "股數", "參考價", "成交價", "手續費", "證交稅", "滑價", "淨額"]}
                  rows={(tr.data?.fills ?? []).map((f) => [
                    dt(f.time), f.security_id, f.side === "BUY" ? "買" : "賣", f.quantity, f.reference_price, f.fill_price,
                    money(f.commission), money(f.tax), money(f.slippage_cost), money(f.net_amount),
                  ])} />
              </State>
            </Card>
          </>
        ) : <Card title="帳戶"><Empty /></Card>}
      </State>
    </>
  );
}
