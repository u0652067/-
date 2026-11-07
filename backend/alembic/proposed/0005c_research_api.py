"""PROPOSAL ONLY. NOT APPLIED. Not in the alembic version chain (it lives in alembic/proposed/, outside versions/).

DB-side narrow interface for the research login (see evidence/2026-11-05_institutional_pit/DB_SIDE_INTERFACE_PROPOSAL.md).

The research role (backend/ops/research_role.sql) has no privilege on raw_payloads and data_quality_issues. The only way
it reaches their reviewed subsets is through these functions, which run with the rights of their owner (SECURITY DEFINER)
and apply the filtering inside the database. EVERY function needs a decision time, and the two that read payloads also need the data-date range; a missing
value raises an error, it never means "everything":

  research_api.observed_payloads(dataset, since, as_of, decision_at)
      two reviewed datasets only (twse_institutional <- source twse, tpex_institutional <- source tpex),
      fetched_at <= decision_at, http_status 200, parse_status 'OK', newest version of each day, with its sha256
  research_api.raw_payload_marker(since, as_of, decision_at)
      the highest id among exactly the payloads observed_payloads can return for the same window and cutoff (same datasets,
      sources, status filters, data_date > since AND data_date <= as_of, fetched_at <= decision_at): a payload fetched or
      revised later, or about a date outside the window, cannot change the marker of an earlier decision window. since and
      as_of are required and since < as_of
  research_api.quality_issues(known_at)
      declared datasets only (daily_prices, corporate_actions, trading_restrictions, market_indices), and only issues with
      known_at <= known_at AND effective_at <= known_at

What the database cannot do: tell a naive from an aware timestamp (a timestamptz parameter is always an instant). Rejecting
naive datetimes is the application's job (aqt.capability.require_cutoff) and stays there; this file does not claim otherwise.

Review points before anything like this is applied: the functions are a new door; the owner needs SELECT on the two
tables; search_path is pinned; EXECUTE is revoked from PUBLIC and granted to aqt_research only; the whitelists here must
stay equal to aqt.capability (OBSERVED_DATASETS, RESEARCH_QUALITY_DATASETS). tests/test_pit_cutoffs.py runs the function
bodies below in the disposable test database and compares them with the SQLAlchemy behaviour; that shows the SEMANTICS
agree, not that any role or privilege is enforced anywhere.

Downgrade drops the schema. Revision ids are placeholders: this file is a design, not a revision.
"""
from alembic import op

revision = "0005c_proposed"
down_revision = "0005a"
branch_labels = None
depends_on = None

# a function without a cutoff must fail, not return everything
OBSERVED = """
CREATE OR REPLACE FUNCTION research_api.observed_payloads(p_dataset text, p_since date, p_as_of date, p_decision_at timestamptz)
RETURNS TABLE (id bigint, data_date date, fetched_at timestamptz, content_gz bytea, sha256 text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
    IF p_decision_at IS NULL THEN
        RAISE EXCEPTION 'observed_payloads needs decision_at (PIT revision-time risk)' USING ERRCODE = '22004';
    END IF;
    IF p_since IS NULL OR p_as_of IS NULL OR NOT (p_since < p_as_of) THEN
        RAISE EXCEPTION 'observed_payloads needs since < as_of (PIT revision-time risk)' USING ERRCODE = '22004';
    END IF;
    IF p_dataset IS NULL OR p_dataset NOT IN ('twse_institutional', 'tpex_institutional') THEN
        RAISE EXCEPTION USING MESSAGE = 'dataset ' || coalesce(p_dataset, '<null>') || ' is not readable by research (PIT revision-time risk)', ERRCODE = '42501';
    END IF;
    RETURN QUERY
    SELECT DISTINCT ON (r.data_date) r.id, r.data_date, r.fetched_at, r.content_gz, r.sha256::text
    FROM public.raw_payloads r
    WHERE ((p_dataset = 'twse_institutional' AND r.source = 'twse') OR (p_dataset = 'tpex_institutional' AND r.source = 'tpex'))
      AND r.dataset = p_dataset
      AND r.data_date > p_since AND r.data_date <= p_as_of
      AND r.fetched_at <= p_decision_at AND r.http_status = 200 AND r.parse_status = 'OK'
    ORDER BY r.data_date, r.fetched_at DESC, r.id DESC;
END
$$;
"""
MARKER = """
CREATE OR REPLACE FUNCTION research_api.raw_payload_marker(p_since date, p_as_of date, p_decision_at timestamptz) RETURNS bigint
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
    IF p_decision_at IS NULL THEN
        RAISE EXCEPTION 'raw_payload_marker needs decision_at (PIT revision-time risk)' USING ERRCODE = '22004';
    END IF;
    IF p_since IS NULL OR p_as_of IS NULL OR NOT (p_since < p_as_of) THEN
        RAISE EXCEPTION 'raw_payload_marker needs since < as_of (PIT revision-time risk)' USING ERRCODE = '22004';
    END IF;
    RETURN (SELECT max(r.id) FROM public.raw_payloads r
            WHERE ((r.dataset = 'twse_institutional' AND r.source = 'twse') OR (r.dataset = 'tpex_institutional' AND r.source = 'tpex'))
              AND r.data_date > p_since AND r.data_date <= p_as_of
              AND r.fetched_at <= p_decision_at AND r.http_status = 200 AND r.parse_status = 'OK');
END
$$;
"""
QUALITY = """
CREATE OR REPLACE FUNCTION research_api.quality_issues(p_known_at timestamptz)
RETURNS TABLE (id bigint, check_name text, severity text, dataset text, security_id integer, trade_date date,
               classification text, blocks_backtest boolean, known_at timestamptz, effective_at timestamptz,
               detection_method text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
    IF p_known_at IS NULL THEN
        RAISE EXCEPTION 'quality_issues needs known_at (PIT revision-time risk)' USING ERRCODE = '22004';
    END IF;
    RETURN QUERY
    SELECT q.id, q.check_name::text, q.severity::text, q.dataset::text, q.security_id, q.trade_date, q.classification::text,
           q.blocks_backtest, q.known_at, q.effective_at, q.detection_method::text
    FROM public.data_quality_issues q
    WHERE q.dataset IN ('daily_prices', 'corporate_actions', 'trading_restrictions', 'market_indices')
      AND q.known_at <= p_known_at AND q.effective_at <= p_known_at;
END
$$;
"""
FUNCTIONS = ("observed_payloads(text, date, date, timestamptz)", "raw_payload_marker(date, date, timestamptz)", "quality_issues(timestamptz)")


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
