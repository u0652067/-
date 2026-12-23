"use client";
import type { ReactNode } from "react";

export const NO_DATA = "尚無資料";

export function Empty({ text = NO_DATA }: { text?: string }) {
  return <p className="empty" data-testid="empty">{text}</p>;
}

export function Card({ title, children, note }: { title: string; children: ReactNode; note?: string }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {children}
      {note ? <p className="note">{note}</p> : null}
    </section>
  );
}

/** Loading / error / empty states shared by every page. Errors are shown as they are, never replaced by numbers. */
export function State({ loading, error, empty, children }: { loading: boolean; error: string | null; empty?: boolean; children: ReactNode }) {
  if (loading) return <p className="muted">載入中…</p>;
  if (error) return <p className="error" role="alert">無法取得資料：{error}</p>;
  if (empty) return <Empty />;
  return <>{children}</>;
}

export function Stat({ label, value, cls }: { label: string; value: ReactNode; cls?: string }) {
  return (
    <div className="stat">
      <span className="label">{label}</span>
      <span className={`value ${cls ?? ""}`}>{value}</span>
    </div>
  );
}

export function Table({ head, rows, testId }: { head: string[]; rows: ReactNode[][]; testId?: string }) {
  if (rows.length === 0) return <Empty />;
  return (
    <div className="table-wrap">
      <table data-testid={testId}>
        <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} data-label={head[j]}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
