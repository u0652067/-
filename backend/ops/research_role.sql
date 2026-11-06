-- PROPOSAL ONLY. NOT APPLIED. Nothing in this repository runs it; it needs a person with database admin rights.
--
-- Purpose: a database login for backtest / evaluate / factor-study that cannot read the three rule-timed tables
-- (institutional_trades, margin_trades, valuations), whatever the research code does. That closes the gap the application
-- guard cannot: raw SQL outside a research entry, driver cursors and code that goes around the guard in the same process.
--
-- Use: psql -v research_password='...' -f research_role.sql, then set AQT_RESEARCH_DATABASE_URL for the research commands
-- (aqt.db.research_engine reads it). The application keeps its own login for ingestion, the API and audit services.
CREATE ROLE aqt_research LOGIN PASSWORD :'research_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM aqt_research;
GRANT USAGE ON SCHEMA public TO aqt_research;

-- read: the research allowlist (aqt.capability.RESEARCH_READ_TABLES)
GRANT SELECT ON daily_prices, technical_indicators, securities, corporate_actions, trading_restrictions,
    data_quality_issues, market_indices, trading_calendar, financial_statements, system_state, raw_payloads,
    backtest_runs, backtest_trades, backtest_run_invalidations, strategies, strategy_versions, strategy_stage_changes,
    research_proposals, market_regimes, factor_studies TO aqt_research;

-- write: its own append-only records (aqt.capability.RESEARCH_WRITE_TABLES); the tables carry no UPDATE/DELETE grant
GRANT INSERT ON backtest_runs, backtest_trades, strategies, strategy_versions, strategy_stage_changes,
    research_proposals, factor_studies, market_regimes TO aqt_research;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO aqt_research;

-- deliberately NO grant on: institutional_trades, margin_trades, valuations
