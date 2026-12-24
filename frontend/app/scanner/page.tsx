"use client";
import { useApi } from "@/lib/api";
import { dt, num } from "@/lib/format";
import type { ScanResp } from "@/lib/types";
import { Card, Stat, State, Table } from "@/components/ui";

const REASON: Record<string, string> = {};

export default function ScannerPage() {
  const s = useApi<ScanResp>("/api/scan/latest?limit=100");
  const d = s.data;
  return (
    <>
      <h1>選股掃描 Stock Scanner</h1>
      <p className="note">分數是排序工具，不是獲利機率。只用技術面資料（趨勢、動能、量能、風險），只用決策時間以前已公開的資料。</p>
      <State loading={s.loading} error={s.error} empty={!d?.scan_date}>
        <Card title="本次掃描">
          <div className="stats">
            <Stat label="掃描日" value={d?.scan_date ?? "—"} />
            <Stat label="資料截止" value={dt(d?.data_cutoff_at)} />
            <Stat label="評分版本" value={d?.scoring_version ?? "—"} />
            <Stat label="可交易檔數" value={d?.universe_count ?? "—"} />
          </div>
          {d?.exclusions && Object.keys(d.exclusions).length ? (
            <p className="note">排除：{Object.entries(d.exclusions).map(([k, v]) => `${REASON[k] ?? k} ${v}`).join("、")}</p>
          ) : null}
        </Card>
        <Card title="排名（前 100）" note={d?.note}>
          <Table testId="scan" head={["名次", "代號", "名稱", "市場", "總分", "趨勢", "動能", "量能", "風險"]}
            rows={(d?.data ?? []).map((x) => [x.rank, x.code, x.name, x.market === "TWSE" ? "上市" : x.market === "TPEX" ? "上櫃" : x.market,
              num(x.total), num(x.trend), num(x.momentum), num(x.volume), num(x.risk)])} />
        </Card>
      </State>
    </>
  );
}
