"use client";
import { useApi } from "@/lib/api";
import { dt } from "@/lib/format";
import { Card, State, Table } from "@/components/ui";

type Research = {
  note: string;
  reviews: { id: number; period: string; start: string; end: string; title: string; content_md: string; source: string | null }[];
  proposals: Proposal[];
  factor_studies: { id: number; group: string; factor: string; horizon: number; start: string; end: string; result: Record<string, unknown> }[];
};
type Gate = {
  at: string; from_stage: string | null; to_stage: string; reason: string; failures?: string[];
  overfitting?: { dsr: number | null; trials: number | null; stable_share: number | null };
};
type Version = { id: number; version: string; stage: string; params: Record<string, unknown>; status: string; conclusion: string | null; gates: Gate[] };
type Proposal = { id: number; weakness: string; hypothesis: string; plan: string; status: string; conclusion: string | null; created_at: string; versions: Version[] };
const STATUS: Record<string, string> = { OPEN: "待檢驗", TESTING: "檢驗中", ACCEPTED: "通過", REJECTED: "否決" };
const STAGE: Record<string, string> = { CANDIDATE: "候選", BACKTESTED: "回測通過", OOS_REVIEWED: "樣本外通過", WF_REVIEWED: "Walk-forward 通過" };

function gateText(g: Gate): string {
  if (g.reason === "registered before evaluation") return "登記為候選（先登記再測試）";
  if (g.overfitting) {
    const o = g.overfitting;
    const dsr = o.dsr == null ? "無法計算" : o.dsr.toFixed(3);
    const st = o.stable_share == null ? "—" : `${Math.round(o.stable_share * 100)}%`;
    return `過度擬合檢查${g.reason.includes("NOT") ? "未過" : "通過"}：Deflated Sharpe ${dsr}（${o.trials ?? "—"} 個試驗）、鄰近參數穩定 ${st}`;
  }
  const moved = g.from_stage !== g.to_stage;
  const name = STAGE[g.to_stage] ?? g.to_stage;
  if (moved) return `晉級：${name}`;
  return `未過關卡${g.failures?.length ? "：" + g.failures.join("；") : ""}`;
}

function Versions({ p }: { p: Proposal }) {
  if (!p.versions.length) return null;
  return (
    <details data-testid="proposal-versions">
      <summary>{p.weakness}　→　{STATUS[p.status] ?? p.status}（{p.versions.length} 個版本）</summary>
      {p.versions.map((v) => (
        <div key={v.id} className="version" data-testid="version">
          <p><b>版本 {v.id}</b>　階段：{STAGE[v.stage] ?? v.stage}　參數：<code>{JSON.stringify(v.params)}</code></p>
          {v.conclusion ? <p className="note">{v.conclusion}</p> : null}
          <Table testId={`gates-${v.id}`} head={["時間", "紀錄"]} rows={v.gates.map((g) => [dt(g.at), gateText(g)])} />
        </div>
      ))}
    </details>
  );
}

const PERIOD: Record<string, string> = { DAILY: "每日", WEEKLY: "每週", MONTHLY: "每月", QUARTERLY: "每季", YEARLY: "每年" };
const SRC: Record<string, string> = { CLAUDE: "Claude 撰寫", FALLBACK: "程式產生" };

export default function LearningPage() {
  const r = useApi<Research>("/api/research");
  const d = r.data;
  return (
    <>
      <h1>AI 學習中心 AI Learning Center</h1>
      <p className="note">檢討、研究提案與因子研究。決策由程式做出；Claude 只撰寫摘要與提出研究假說，每次呼叫都有成本紀錄。{d?.note}</p>
      <State loading={r.loading} error={r.error}>
        <Card title="檢討與報告">
          <State loading={false} error={null} empty={!d?.reviews.length}>
            {(d?.reviews ?? []).map((x) => (
              <details key={x.id} data-testid="review">
                <summary>{PERIOD[x.period] ?? x.period}　{x.end}　{x.title}{x.source ? `（${SRC[x.source] ?? x.source}）` : ""}</summary>
                <pre className="md">{x.content_md}</pre>
              </details>
            ))}
          </State>
        </Card>
        <Card title="研究提案（發現的弱點 → 研究方法）">
          <Table testId="proposals" head={["建立", "弱點", "假說", "研究計畫", "狀態", "結論"]}
            rows={(d?.proposals ?? []).map((p) => [dt(p.created_at), p.weakness, p.hypothesis, p.plan, STATUS[p.status] ?? p.status, p.conclusion ?? "—"])} />
        </Card>
        <Card title="策略版本循環（每個版本過了哪些關卡）"
          note="依序：回測 → 樣本外 → 過度擬合檢查 → Walk-forward。沒過的版本與關卡也都保留。通過不代表會獲利；正式模擬帳戶要操作者指定版本才會換。">
          <State loading={false} error={null} empty={!(d?.proposals ?? []).some((p) => p.versions.length)}>
            {(d?.proposals ?? []).map((p) => <Versions key={p.id} p={p} />)}
          </State>
        </Card>
        <Card title="因子研究" note="分數與因子結果是排序工具，不是獲利機率；多重檢定已校正（Holm）。">
          <Table testId="studies" head={["組別", "因子", "持有天數", "期間", "結論"]}
            rows={(d?.factor_studies ?? []).map((f) => [f.group, f.factor, f.horizon, `${f.start} ~ ${f.end}`,
              String((f.result as Record<string, unknown>)?.evidence_label ?? (f.result as Record<string, unknown>)?.label ?? "—")])} />
        </Card>
      </State>
    </>
  );
}
