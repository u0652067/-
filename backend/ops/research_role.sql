-- PROPOSAL ONLY. NOT APPLIED. Nothing in this repository runs it; it needs a person with database admin rights.
--
-- Purpose: a database login for backtest / evaluate / factor-study that cannot read any of the five restricted or
-- derived tables, whatever the research code does:
--     institutional_trades, margin_trades, valuations      (rule-timed, revised after their available_at)
--     raw_payloads                                          (original responses of those datasets)
--     data_quality_issues                                   (flags that may be derived from them, no provenance column)
-- That closes the gap the application guard cannot: raw SQL outside a research entry, driver cursors and code that goes
-- around the guard in the same process.
--
-- IMPORTANT, what this role does to the application as it is today: the two narrow application interfaces
-- (ResearchSession.observed_payloads, quality_view) read raw_payloads and data_quality_issues THROUGH THE SESSION OF THE
-- CALLER. Under this role they fail with "permission denied", and so do build_universe, blocked_securities, the data
-- fingerprint and institutional_as_observed. That is deliberate: the role fails closed. Research runs under it only after
-- a DB-side interface exists (functions that do the filtering inside the database, see
-- backend/alembic/proposed/0005c_research_api.py and evidence/.../DB_SIDE_INTERFACE_PROPOSAL.md) AND the application calls
-- them instead. Neither exists as applied or reviewed code, so condition C3 of SOURCE_OF_TRUTH.md does NOT hold.
--
-- Use (only after the DB-side interface is applied and approved): psql -v research_password='...' -f research_role.sql,
-- then set AQT_RESEARCH_DATABASE_URL for the research commands (aqt.db.research_engine reads it). The application keeps its
-- own login for ingestion, the API and audit services.
CREATE ROLE aqt_research LOGIN PASSWORD :'research_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM aqt_research;
GRANT USAGE ON SCHEMA public TO aqt_research;

-- read: the research allowlist (aqt.capability.RESEARCH_READ_TABLES), nothing else
GRANT SELECT ON daily_prices, technical_indicators, securities, corporate_actions, trading_restrictions,
    market_indices, trading_calendar, financial_statements, system_state,
    backtest_runs, backtest_trades, backtest_run_invalidations, strategies, strategy_versions, strategy_stage_changes,
    research_proposals, market_regimes, factor_studies TO aqt_research;

-- write: its own append-only records (aqt.capability.RESEARCH_WRITE_TABLES); the tables carry no UPDATE/DELETE grant
GRANT INSERT ON backtest_runs, backtest_trades, strategies, strategy_versions, strategy_stage_changes,
    research_proposals, factor_studies, market_regimes TO aqt_research;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO aqt_research;

-- deliberately NO grant on: institutional_trades, margin_trades, valuations, raw_payloads, data_quality_issues
