"use client";
import { useEffect, useState, type FormEvent } from "react";
import { getToken, setToken, useApi, write } from "@/lib/api";
import { dt } from "@/lib/format";
import type { AccountsResp, SettingsResp } from "@/lib/types";
import { AccountPicker } from "@/components/AccountPicker";
import { Card, State, Table } from "@/components/ui";

const LEVELS = [["CONSERVATIVE", "保守"], ["BALANCED", "平衡"], ["AGGRESSIVE", "積極"]] as const;
const FIELDS: [string, string, "pct" | "int"][] = [
  ["position_size_pct", "單筆投入比例（占總資產）", "pct"],
  ["max_positions", "最大持倉數", "int"],
  ["max_daily_loss_pct", "單日最大虧損", "pct"],
  ["max_drawdown_pct", "最大資產回撤", "pct"],
  ["stop_loss_pct", "停損（自成本下跌）", "pct"],
  ["take_profit_pct", "停利（自成本上漲，空白＝不設）", "pct"],
  ["trailing_stop_pct", "移動停利（自最高收盤回落，空白＝不設）", "pct"],
];
const toPct = (v: unknown) => (v === null || v === undefined || v === "" ? "" : String(+(Number(v) * 100).toFixed(4)));
const fromPct = (v: string) => (v.trim() === "" ? null : String(Number(v) / 100));

function TokenBox() {
  const [t, setT] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => setT(getToken()), []);
  return (
    <Card title="操作權杖" note="開帳戶、改設定、暫停都需要後端的 AQT_API_WRITE_TOKEN。權杖只存在這個瀏覽器分頁，關閉即清除。">
      <div className="row" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <input type="password" aria-label="操作權杖" value={t} onChange={(e) => setT(e.target.value)} placeholder="AQT_API_WRITE_TOKEN" style={{ flex: 1, minWidth: 200 }} />
        <button type="button" onClick={() => { setToken(t); setSaved(true); }}>使用</button>
      </div>
      {saved ? <p className="ok">已設定（僅此分頁）。</p> : null}
    </Card>
  );
}

function OpenAccount({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState("");
  const [capital, setCapital] = useState("");
  const [level, setLevel] = useState("BALANCED");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      const r = await write<{ account_id: number }>("POST", "/api/sim/accounts", { name, capital, risk_level: level });
      setMsg({ ok: true, text: `已開啟模擬帳戶 #${r.account_id}。` });
      onDone();
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  }
  return (
    <Card title="開啟模擬帳戶" note="只會建立模擬帳戶，不連接券商。帳戶使用評分策略；在策略版本通過 Walk-forward 審查前，系統每天只記錄「觀望」，不會為了交易而交易。">
      <form onSubmit={submit}>
        <div className="row"><label htmlFor="n">名稱</label><input id="n" required value={name} onChange={(e) => setName(e.target.value)} /></div>
        <div className="row"><label htmlFor="c">模擬本金（新台幣）</label><input id="c" required inputMode="numeric" value={capital} onChange={(e) => setCapital(e.target.value)} /></div>
        <div className="row"><label htmlFor="l">風險程度</label>
          <select id="l" value={level} onChange={(e) => setLevel(e.target.value)}>{LEVELS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></div>
        <button type="submit">開始模擬交易</button>
      </form>
      {msg ? <p className={msg.ok ? "ok" : "error"} role="status">{msg.text}</p> : null}
    </Card>
  );
}

function AccountSettings({ aid, status, onDone }: { aid: number; status: string; onDone: () => void }) {
  const s = useApi<SettingsResp>(`/api/sim/accounts/${aid}/settings`);
  const [form, setForm] = useState<Record<string, string>>({});
  const [level, setLevel] = useState("BALANCED");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    const c = s.data?.current;
    if (!c) return;
    setLevel(String(c.risk_level));
    setForm(Object.fromEntries(FIELDS.map(([k, , t]) => [k, t === "pct" ? toPct(c[k]) : String(c[k] ?? "")])));
  }, [s.data]);
  async function save(e: FormEvent) {
    e.preventDefault();
    const body: Record<string, unknown> = { risk_level: level };
    for (const [k, , t] of FIELDS) body[k] = t === "pct" ? fromPct(form[k] ?? "") : Number(form[k]);
    try {
      await write("PUT", `/api/sim/accounts/${aid}/settings`, body);
      setMsg({ ok: true, text: "已儲存，下一次決策起生效。" });
      s.reload();
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  }
  async function toggle() {
    try {
      await write("POST", `/api/sim/accounts/${aid}/${status === "RUNNING" ? "pause" : "resume"}`);
      onDone();
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  }
  return (
    <State loading={s.loading} error={s.error}>
      <Card title={`帳戶 #${aid} 風控設定`} note="每一項設定都會改變交易行為；每次修改都另存歷史，不覆蓋。">
        <form onSubmit={save}>
          <div className="row"><label htmlFor="rl">風險程度（預設值）</label>
            <select id="rl" value={level} onChange={(e) => {
              const v = e.target.value; setLevel(v);
              const p = s.data?.presets[v];
              if (p) setForm(Object.fromEntries(FIELDS.map(([k, , t]) => [k, t === "pct" ? toPct(p[k]) : String(p[k] ?? "")])));
            }}>{LEVELS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></div>
          {FIELDS.map(([k, label, t]) => (
            <div className="row" key={k}><label htmlFor={k}>{label}{t === "pct" ? "（%）" : ""}</label>
              <input id={k} inputMode="decimal" value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></div>
          ))}
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="submit">儲存設定</button>
            <button type="button" className="secondary" onClick={toggle}>{status === "RUNNING" ? "暫停模擬" : "恢復模擬"}</button>
          </div>
        </form>
        {msg ? <p className={msg.ok ? "ok" : "error"} role="status">{msg.text}</p> : null}
      </Card>
      <Card title="設定歷史">
        <Table testId="settings-history" head={["時間", "修改者", "設定"]}
          rows={(s.data?.history ?? []).map((h) => [dt(h.at), h.changed_by, <code key="s">{JSON.stringify(h.settings)}</code>])} />
      </Card>
    </State>
  );
}

export default function SettingsPage() {
  const [aid, setAid] = useState<number | null>(null);
  const a = useApi<AccountsResp>("/api/sim/accounts");
  const cur = a.data?.data.find((x) => x.account_id === aid);
  return (
    <>
      <h1>設定 Settings</h1>
      <TokenBox />
      <OpenAccount onDone={a.reload} />
      <State loading={a.loading} error={a.error} empty={!a.data?.data.length}>
        <AccountPicker value={aid} onChange={setAid} />
        {aid !== null && cur ? <AccountSettings key={`${aid}-${cur.status}`} aid={aid} status={cur.status} onDone={a.reload} /> : null}
      </State>
    </>
  );
}
