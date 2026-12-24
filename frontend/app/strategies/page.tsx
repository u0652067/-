"use client";
import { useApi } from "@/lib/api";
import { dt, pct } from "@/lib/format";
import { Card, State, Table } from "@/components/ui";

type Run = { id: number; kind: string; start: string; end: string; metrics: Record<string, unknown> };
type Version = {
  id: number; version: string; stage: string; params: Record<string, unknown>; change_reason: string; created_at: string;
  stage_changes: { at: string; from_stage: string | null; to_stage: string; reason: string }[]; backtests: Run[];
};
type Strat = { id: number; code: string; name: string; horizon: string; description: string; versions: Version[] };

const STAGE: Record<string, string> = {
  CANDIDATE: "候選", BACKTESTED: "已回測", OOS_REVIEWED: "樣本外已審", WF_REVIEWED: "Walk-forward 已審",
  PAPER: "模擬交易中", ACTIVE: "啟用", RETIRED: "淘汰", REJECTED: "否決",
};
const m = (r: Run, k: string) => (typeof r.metrics?.[k] === "number" ? (r.metrics[k] as number) : null);

export default function StrategiesPage() {
  const s = useApi<{ note: string; data: Strat[] }>("/api/strategies");
  return (
    <>
      <h1>策略中心 Strategy Center</h1>
      <p className="note">晉級流程：回測 → 樣本外 → Walk-forward → 模擬交易 → 穩定性。版本參數寫入後不可修改，只能新增版本；舊版永遠保留、可回復。{s.data?.note}</p>
      <State loading={s.loading} error={s.error} empty={s.data?.data.length === 0}>
        {(s.data?.data ?? []).map((st) => (
          <Card key={st.id} title={`${st.name}（${st.code}，${st.horizon === "SHORT" ? "短線" : "波段"}）`} note={st.description}>
            <Table testId={`versions-${st.code}`} head={["版本", "階段", "建立", "修改原因", "參數"]}
              rows={st.versions.map((v) => [v.version, STAGE[v.stage] ?? v.stage, dt(v.created_at), v.change_reason,
                <code key="p">{JSON.stringify(v.params)}</code>])} />
            {st.versions.map((v) => (
              <details key={v.id}>
                <summary>{v.version}：晉級紀錄與回測（{v.backtests.length}）</summary>
                <Table head={["時間", "從", "到", "理由"]}
                  rows={v.stage_changes.map((c) => [dt(c.at), c.from_stage ? (STAGE[c.from_stage] ?? c.from_stage) : "—", STAGE[c.to_stage] ?? c.to_stage, c.reason])} />
                <Table head={["#", "類型", "期間", "總報酬", "最大回撤", "Sharpe", "交易數"]}
                  rows={v.backtests.map((r) => [r.id, r.kind, `${r.start} ~ ${r.end}`, pct(m(r, "total_return")),
                    pct(m(r, "max_drawdown")), m(r, "sharpe")?.toFixed(2) ?? "—", String(r.metrics?.trades ?? r.metrics?.n_trades ?? "—")])} />
              </details>
            ))}
          </Card>
        ))}
      </State>
    </>
  );
}
