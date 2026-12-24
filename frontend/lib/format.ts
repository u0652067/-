export const dash = "—";
export function money(v: number | string | null | undefined): string {
  if (v === null || v === undefined || v === "") return dash;
  const n = Number(v);
  return Number.isFinite(n) ? n.toLocaleString("zh-TW", { maximumFractionDigits: 0 }) : dash;
}
export function pct(v: number | string | null | undefined, digits = 2): string {
  if (v === null || v === undefined || v === "") return dash;
  const n = Number(v);
  return Number.isFinite(n) ? `${(n * 100).toFixed(digits)}%` : dash;
}
export function num(v: number | string | null | undefined, digits = 1): string {
  if (v === null || v === undefined || v === "") return dash;
  const n = Number(v);
  return Number.isFinite(n) ? n.toFixed(digits) : dash;
}
export function dt(v: string | null | undefined): string {
  if (!v) return dash;
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return v;
  return d.toLocaleString("zh-TW", { timeZone: "Asia/Taipei", hour12: false });
}
export const signClass = (v: number | null | undefined) => (v == null ? "" : v > 0 ? "up" : v < 0 ? "down" : "");
