"use client";
import Link from "next/link";
import { useApi } from "@/lib/api";
import { money, pct, signClass, num } from "@/lib/format";
import type { Dashboard } from "@/lib/types";
import { Card, Empty, Stat, State, Table } from "@/components/ui";
import { EquityChart, type Point } from "@/components/EquityChart";

const REGIME: Record<string, string> = {
  BULL_HIGH_VOL: "多頭・高波動", BULL_LOW_VOL: "多頭・低波動", BEAR_HIGH_VOL: "空頭・高波動", BEAR_LOW_VOL: "空頭・低波動",
  UNKNOWN: "資料不足（大盤歷史未滿 200 日）",
};

export default function DashboardPage() {
  const d = useApi<Dashboard>("/api/dashboard");
  const first = d.data?.accounts[0];
  const eq = useApi<{ data: Point[] }>(first ? `/api/sim/accounts/${first.account_id}/equity` : null);
  return (
    <>
      <h1>總覽 Dashboard</h1>
      <State loading={d.loading} error={d.error}>
        {d.data?.safe_mode ? (
          <div className="alert" role="alert" data-testid="safe-mode">安全模式啟動中：暫停新開倉。原因：{d.data.safe_mode_reason ?? "未記錄"}</div>
        ) : null}
        <div className="grid">
          <Card title="資料與市場">
            <div className="stats">
              <Stat label="最新行情日" value={d.data?.latest_trade_date ?? "尚無資料"} />
              <Stat label="市場環境" value={d.data?.market_regime ? (REGIME[d.data.market_regime.regime] ?? d.data.market_regime.regime) : "尚無資料"} />
              <Stat label="環境判定日" value={d.data?.market_regime?.date ?? "—"} />
              <Stat label="上漲家數比" value={pct(d.data?.market_regime?.breadth, 0)} />
            </div>
          </Card>
          <Card title="模擬帳戶">
            {d.data && d.data.accounts.length === 0 ? (
              <p className="empty" data-testid="empty">尚無資料。到 <Link href="/settings">設定</Link> 開啟模擬帳戶。</p>
            ) : (
              <Table testId="accounts" head={["帳戶", "狀態", "總資產", "報酬率", "最大回撤", "勝率（已平倉）"]}
                rows={(d.data?.accounts ?? []).map((a) => [
                  `#${a.account_id} ${a.name}`, a.status === "RUNNING" ? "執行中" : "已暫停",
                  money(a.latest_equity?.total ?? a.initial_capital),
                  <span key="r" className={signClass(a.performance.total_return)}>{pct(a.performance.total_return)}</span>,
                  pct(a.performance.max_drawdown), a.performance.win_rate == null ? "—" : `${pct(a.performance.win_rate, 0)}（${a.performance.closed_trades} 筆）`,
                ])} />
            )}
          </Card>
        </div>
        <Card title={first ? `權益曲線 #${first.account_id}（模擬，已扣成本）` : "權益曲線"}>
          {first ? <State loading={eq.loading} error={eq.error}><EquityChart points={eq.data?.data ?? []} /></State> : <Empty />}
        </Card>
        <Card title="最新決策">
          {first?.latest_decision ? (
            <p><b>{first.latest_decision.action}</b>　{first.latest_decision.reasoning}</p>
          ) : <Empty />}
        </Card>
        <p className="note">{d.data?.note} 趨勢分數 {num(d.data?.market_regime?.trend_score, 2)}。</p>
      </State>
    </>
  );
}
