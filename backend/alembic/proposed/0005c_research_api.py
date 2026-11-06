"""PROPOSAL ONLY. NOT APPLIED. Not in the alembic version chain (it lives in alembic/proposed/, outside versions/).

DB-side narrow interface for the research login (see evidence/2026-11-05_institutional_pit/DB_SIDE_INTERFACE_PROPOSAL.md).

The research role (backend/ops/research_role.sql) has no SELECT on raw_payloads and data_quality_issues. The only way it
reaches their reviewed subsets is through these functions, which run with the rights of their owner (SECURITY DEFINER)
and apply the filtering inside the database:

  research_api.observed_payloads(dataset, since, as_of, decision_at)
      two reviewed datasets only (twse_institutional <- source twse, tpex_institutional <- source tpex),
      fetched_at <= decision_at, http_status 200, parse_status 'OK', newest version of each day, with its sha256
  research_api.raw_payload_marker()
      the highest payload id, a number
  research_api.quality_issues(known_at)
      declared datasets only (daily_prices, corporate_actions, trading_restrictions, market_indices); when known_at is not
      null, known_at <= cutoff and effective_at <= cutoff

Review points before anything like this is applied: the functions are a new door; the owner needs SELECT on the two
tables; search_path is pinned; EXECUTE is revoked from PUBLIC and granted to aqt_research only; the whitelists here must
stay equal to aqt.capability (OBSERVED_DATASETS, RESEARCH_QUALITY_DATASETS), which a test compares.

Downgrade drops the schema. Revision ids are placeholders: this file is a design, not a revision.
"""
from alembic import op

revision = "0005c_proposed"
down_revision = "0005a"
branch_labels = None
depends_on = None

OBSERVED = """
CREATE OR REPLACE FUNCTION research_api.observed_payloads(p_dataset text, p_since date, p_as_of date, p_decision_at timestamptz)
RETURNS TABLE (id bigint, data_date date, fetched_at timestamptz, content_gz bytea, sha256 text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    SELECT DISTINCT ON (r.data_date) r.id, r.data_date, r.fetched_at, r.content_gz, r.sha256
    FROM public.raw_payloads r
    WHERE p_decision_at IS NOT NULL
      AND ((p_dataset = 'twse_institutional' AND r.source = 'twse') OR (p_dataset = 'tpex_institutional' AND r.source = 'tpex'))
      AND r.dataset = p_dataset
      AND r.data_date > p_since AND r.data_date <= p_as_of
      AND r.fetched_at <= p_decision_at AND r.http_status = 200 AND r.parse_status = 'OK'
    ORDER BY r.data_date, r.fetched_at DESC, r.id DESC
$$;
"""
MARKER = """
CREATE OR REPLACE FUNCTION research_api.raw_payload_marker() RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$ SELECT max(id) FROM public.raw_payloads $$;
"""
QUALITY = """
CREATE OR REPLACE FUNCTION research_api.quality_issues(p_known_at timestamptz)
RETURNS TABLE (id bigint, check_name text, severity text, dataset text, security_id integer, trade_date date,
               classification text, blocks_backtest boolean, known_at timestamptz, effective_at timestamptz,
               detection_method text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    SELECT q.id, q.check_name::text, q.severity::text, q.dataset::text, q.security_id, q.trade_date, q.classification::text,
           q.blocks_backtest, q.known_at, q.effective_at, q.detection_method::text
    FROM public.data_quality_issues q
    WHERE q.dataset IN ('daily_prices', 'corporate_actions', 'trading_restrictions', 'market_indices')
      AND (p_known_at IS NULL OR (q.known_at <= p_known_at AND q.effective_at <= p_known_at))
$$;
"""
FUNCTIONS = ("observed_payloads(text, date, date, timestamptz)", "raw_payload_marker()", "quality_issues(timestamptz)")


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS research_api")
    for ddl in (OBSERVED, MARKER, QUALITY):
        op.execute(ddl)
    for f in FUNCTIONS:
        op.execute(f"REVOKE ALL ON FUNCTION research_api.{f} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION research_api.{f} TO aqt_research")  # the role is created by ops/research_role.sql
    op.execute("GRANT USAGE ON SCHEMA research_api TO aqt_research")


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS research_api CASCADE")
