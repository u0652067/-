"use client";
import { useApi } from "@/lib/api";
import { dt } from "@/lib/format";
import { Card, State, Table } from "@/components/ui";

type Research = {
  note: string;
  reviews: { id: number; period: string; start: string; end: string; title: string; content_md: string; source: string | null }[];
  proposals: { id: number; weakness: string; hypothesis: string; plan: string; status: string; conclusion: string | null; created_at: string }[];
  factor_studies: { id: number; group: string; factor: string; horizon: number; start: string; end: string; result: Record<string, unknown> }[];
};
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
            rows={(d?.proposals ?? []).map((p) => [dt(p.created_at), p.weakness, p.hypothesis, p.plan, p.status, p.conclusion ?? "—"])} />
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
