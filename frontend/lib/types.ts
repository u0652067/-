export type Perf = {
  closed_trades: number; win_rate: number | null; avg_win: number | null; avg_loss: number | null;
  profit_factor: number | null; expectancy_per_trade: number | null; total_return: number | null;
  max_drawdown: number | null; costs_total: number | null; net_of_costs: boolean;
};
export type Account = {
  account_id: number; name: string; mode: string; status: string; purpose: string | null;
  initial_capital: number; cash: number;
  latest_equity: { date: string; total: number; drawdown: number } | null;
  positions: { security_id: number; code: string; quantity: number; avg_cost: number }[];
  performance: Perf;
  latest_decision: { action: string; reasoning: string; decided_at: string } | null;
};
export type AccountsResp = { note: string; data: Account[] };
export type Dashboard = {
  note: string; safe_mode: boolean; safe_mode_reason: string | null; latest_trade_date: string | null;
  market_regime: { date: string; regime: string; trend_score: number | null; volatility: number | null; breadth: number | null } | null;
  accounts: Account[]; empty_text: string;
};
export type Decision = {
  id: number; decided_at: string; action: string; security_id: number | null; approved: boolean; reasoning: string;
  risk_rule: string | null; planned_stop: string | null; planned_target: string | null; row_hash: string | null;
};
export type Fill = {
  id: number; time: string; security_id: number; side: string; quantity: number; reference_price: string;
  fill_price: string; commission: string; tax: string; slippage_cost: string; net_amount: string;
  price_source: string; price_delay_seconds: number | null;
};
export type ClosedTrade = {
  id: number; security_id: number; entry_time: string; exit_time: string; quantity: number; net_pnl: string;
  return_pct: string; exit_reason: string; holding_days: number;
};
export type ScanResp = {
  scan_date?: string; data_cutoff_at?: string; scoring_version?: string; regime?: string | null;
  universe_count?: number; exclusions?: Record<string, number>; note: string;
  data: { rank: number; code: string; name: string; market: string; total: number; trend: number; momentum: number; volume: number; risk: number }[];
};
export type SettingsResp = {
  note: string; current: Record<string, string | number | boolean | null>;
  presets: Record<string, Record<string, string | number | boolean | null>>;
  history: { at: string; settings: Record<string, unknown>; changed_by: string }[];
};
