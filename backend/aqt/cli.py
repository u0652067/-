"""Command-line entry point: `python -m aqt.cli <command>`."""
import argparse
import json
import logging
import os
import signal
import sys
from datetime import date, datetime, timedelta

from aqt.config import get_settings
from aqt.data.pit import TPE


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _setup_logging(cmd: str) -> None:
    fmt = "%(asctime)s %(levelname)s %(name)s %(message)s"
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    from aqt.config import get_settings
    log_dir = get_settings().log_dir
    if log_dir:
        from logging.handlers import TimedRotatingFileHandler
        os.makedirs(log_dir, exist_ok=True)
        handlers.append(TimedRotatingFileHandler(os.path.join(log_dir, f"{cmd}.log"), when="midnight",
                                                 backupCount=90, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format=fmt, handlers=handlers)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _sigterm_as_exit() -> None:
    """`docker stop` sends SIGTERM: turn it into SystemExit so progress is saved in finally-blocks."""
    def handler(signum, frame):
        raise SystemExit(f"signal {signum}")
    signal.signal(signal.SIGTERM, handler)


def _require_schema_unless_offline(cmd: str) -> None:
    """Every database command refuses to run on a schema this build was not made for."""
    if cmd in ("health-check", "check-sources"):  # these never touch the database
        return
    from aqt.db import get_engine
    from aqt.schema_guard import SchemaMismatch, require_schema
    try:
        require_schema(get_engine())
    except SchemaMismatch as e:
        logging.getLogger("aqt").error(str(e))
        raise SystemExit(str(e)) from None


def _open_research_engine():
    """The only way a research command gets its engine. Prints, on stderr, what protects the run (never 'C3 established') and
    refuses when production-safe mode is on and no research login is configured."""
    from aqt.db import ResearchLoginRequired, research_engine, research_protection
    try:
        engine = research_engine()
    except ResearchLoginRequired as e:
        raise SystemExit(str(e)) from None
    p = research_protection()
    print(f"RESEARCH PROTECTION: {p['mode']}; C3 (database role) NOT established; {p['note']}", file=sys.stderr)
    return engine


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="aqt")
    sub = p.add_subparsers(dest="cmd", required=True)
    db = sub.add_parser("init-db", help="apply all migrations (explicit: use scripts\\migrate.ps1)")
    db.add_argument("--apply-migrations", action="store_true", help="required: migrations never run implicitly")
    sub.add_parser("schema-status", help="database schema vs what this build expects")
    sub.add_parser("rollback-check", help="may alembic downgrade be used? (only before any audit record exists)")
    ta = sub.add_parser("table-audit", help="row count + content hash of every table")
    ta.add_argument("--out", required=True)
    ta.add_argument("--columns-from", help="earlier audit: hash the columns it listed")
    rj = sub.add_parser("reconcile-job", help="verify a stuck daily_update; --record appends the audit event")
    rj.add_argument("--job-id", type=int, required=True)
    rj.add_argument("--out", help="write the evidence JSON here")
    rj.add_argument("--record", action="store_true", help="append to job_reconciliations (needs the schema)")
    rj.add_argument("--reason", default="")
    rj.add_argument("--by", default="")
    rj.add_argument("--rows-out", help="write the row-by-row comparison as CSV")
    rj.add_argument("--ledger", help="append an interim entry to this hash-chained file (never affects readiness)")
    lv = sub.add_parser("reconcile-ledger-verify", help="check the hash chain of an interim ledger file")
    lv.add_argument("path")
    tc = sub.add_parser("table-compare", help="compare two table-audit files")
    tc.add_argument("before")
    tc.add_argument("after")
    u = sub.add_parser("update-daily", help="run the EOD pipeline for one date (default: today)")
    u.add_argument("--date", type=_d)
    b = sub.add_parser("backfill", help="date-by-date historical backfill")
    b.add_argument("--start", type=_d, required=True)
    b.add_argument("--end", type=_d, required=True)
    b.add_argument("--only-missing", action="store_true", help="skip datasets already stored (resume)")
    sub.add_parser("sync-securities")
    c = sub.add_parser("sync-calendar")
    c.add_argument("--year", type=int, default=datetime.now(TPE).year)
    sub.add_parser("sync-fundamentals")
    r = sub.add_parser("backfill-revenue")
    r.add_argument("--year", type=int, required=True)
    r.add_argument("--month", type=int, required=True)
    i = sub.add_parser("compute-indicators")
    i.add_argument("--start", type=_d, required=True)
    i.add_argument("--end", type=_d, required=True)
    sub.add_parser("check-sources", help="live smoke test: fetch + parse one sample of every source")
    h = sub.add_parser("health-check", help="transport-level reachability + format evidence for every source")
    h.add_argument("--out", help="report directory (default: $AQT_REPORT_DIR/health)")
    f = sub.add_parser("backfill-full", help="resumable full backfill with persisted progress")
    f.add_argument("--start", type=_d, default=date(2019, 1, 1))
    f.add_argument("--end", type=_d, help="default: yesterday (Asia/Taipei)")
    f.add_argument("--no-revenue", action="store_true")
    f.add_argument("--rerun-done", action="store_true", help="re-check months already marked DONE")
    f.add_argument("--phases", default="corporate_actions,daily,revenue,adjust")
    f.add_argument("--state-key", default="backfill_full", help="separate progress record (e.g. for a smoke run)")
    bs = sub.add_parser("backfill-status", help="progress of backfill-full")
    bs.add_argument("--state-key", default="backfill_full")
    ic = sub.add_parser("integrity-check", help="row counts, gaps, failed sources, re-runnable days")
    ic.add_argument("--start", type=_d, default=date(2019, 1, 1))
    ic.add_argument("--end", type=_d)
    ic.add_argument("--out")
    rq = sub.add_parser("review-quality", help="G13: classify price anomalies + independent sample verification")
    rq.add_argument("--sample", type=int, default=5, help="verified samples per classification (0 = none)")
    rq.add_argument("--out")
    bt = sub.add_parser("backtest", help="PHASE 2: technical backtest (research only, saved append-only)")
    bt.add_argument("--strategy", required=True)
    bt.add_argument("--start", type=_d, required=True)
    bt.add_argument("--end", type=_d, required=True)
    bt.add_argument("--params", default="{}", help='JSON, e.g. {"top_n": 20}')
    bt.add_argument("--cash", type=float, default=10_000_000)
    ev = sub.add_parser("evaluate", help="PHASE 2: chronological out-of-sample or walk-forward evaluation")
    ev.add_argument("--mode", choices=("oos", "walk-forward"), required=True)
    ev.add_argument("--strategy", required=True)
    ev.add_argument("--start", type=_d, required=True)
    ev.add_argument("--end", type=_d, required=True)
    ev.add_argument("--grid", default="[{}]", help="JSON list of parameter sets")
    ev.add_argument("--train-days", type=int, default=500)
    ev.add_argument("--test-days", type=int, default=120)
    ev.add_argument("--anchored", action="store_true")
    fs = sub.add_parser("factor-study", help="PHASE 2: factor / score predictive-power study (before costs)")
    fs.add_argument("--start", type=_d, required=True)
    fs.add_argument("--end", type=_d, required=True)
    fs.add_argument("--horizon", type=int, default=20)
    fs.add_argument("--markets", default="TWSE,TPEX")
    fs.add_argument("--group", default="technical_v1")
    sub.add_parser("research-registry", help="PHASE 2: registered candidates and their review stage")
    so = sub.add_parser("sim-open", help="PHASE 3: open a SIMULATED account (never a real one)")
    so.add_argument("--name", required=True)
    so.add_argument("--capital", type=float, required=True)
    so.add_argument("--risk-level", default="BALANCED", choices=["CONSERVATIVE", "BALANCED", "AGGRESSIVE"])
    so.add_argument("--purpose", default="OFFICIAL", choices=["OFFICIAL", "MECHANISM_TEST"])
    so.add_argument("--strategy", default="ma_trend_momentum")
    so.add_argument("--strategy-version-id", type=int, default=None)
    so.add_argument("--start", type=_d, default=None, help="first simulated day (default: today)")
    sr = sub.add_parser("sim-run", help="PHASE 3: run pending simulated days of every RUNNING account")
    sr.add_argument("--date", type=_d, default=None)
    sc = sub.add_parser("scan", help="PHASE 4: market regime + technical scores for one day")
    sc.add_argument("--date", type=_d, default=None)
    sa = sub.add_parser("sim-audit", help="PHASE 7: read-only check of hash chains, cash and positions of simulated accounts")
    sa.add_argument("--account", type=int, default=None)
    ev = sub.add_parser("evolve", help="PHASE 6: test OPEN research proposals through every promotion gate")
    ev.add_argument("--end", type=_d, default=None)
    ev.add_argument("--limit", type=int, default=1)
    sub.add_parser("sim-status", help="PHASE 3: simulated accounts, cash, positions and latest equity")
    sub.add_parser("scheduler", help="run the background scheduler (blocking)")
    a = sub.add_parser("api")
    a.add_argument("--port", type=int, default=8000)
    args = p.parse_args(argv)
    _setup_logging(args.cmd)
    _sigterm_as_exit()

    if args.cmd == "init-db":
        if not args.apply_migrations:
            raise SystemExit("init-db refused: pass --apply-migrations (migrations never run implicitly)")
        from alembic import command
        from alembic.config import Config
        command.upgrade(Config("alembic.ini"), "head")
        return
    if args.cmd == "table-compare":
        from aqt.table_audit import main_compare
        out = main_compare(args.before, args.after)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        raise SystemExit(0 if out["identical"] else 1)
    if args.cmd == "reconcile-ledger-verify":
        from aqt.data.reconcile import ledger_verify
        out = ledger_verify(args.path)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        raise SystemExit(0 if out["ok"] else 5)
    if args.cmd == "reconcile-job" and not args.record:  # read-only: works on any schema
        import csv
        import hashlib

        from aqt.data.reconcile import ledger_append, verify_daily_job
        from aqt.db import get_engine
        from aqt.data.reconcile import NotReconcilable
        try:
            out = verify_daily_job(get_engine(), args.job_id)
        except NotReconcilable as e:
            raise SystemExit(f"reconcile-job refused: {e}") from None
        rows = out.pop("rows")
        if args.rows_out:
            with open(args.rows_out, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
        text_out = json.dumps(out, ensure_ascii=False, indent=1, default=str)
        if args.out:
            with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text_out)
        if args.ledger:
            sha = hashlib.sha256(text_out.encode()).hexdigest()
            e = ledger_append(args.ledger, out, sha, args.reason, args.by, os.environ.get("AQT_BUILD_COMMIT", "unknown"))
            print(json.dumps({"ledger_entry": e["entry_id"], "entry_sha256": e["entry_sha256"]}))
        print(json.dumps({k: out[k] for k in ("job_run_id", "data_date", "rows_compared", "rows_matching", "rows_sha256",
                                              "written_scope", "checks", "outcome")},
                         ensure_ascii=False, indent=2, default=str))
        return
    if args.cmd in ("schema-status", "rollback-check", "table-audit"):
        from aqt import schema_guard, table_audit
        from aqt.db import get_engine
        engine = get_engine()
        if args.cmd == "schema-status":
            out = schema_guard.schema_status(engine)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            raise SystemExit(0 if out["match"] else 3)
        if args.cmd == "rollback-check":
            out = schema_guard.rollback_check(engine)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            raise SystemExit(0 if out["downgrade_allowed"] else 4)
        ref = None
        if args.columns_from:
            with open(args.columns_from, encoding="utf-8") as fh:
                ref = json.load(fh)
        out = table_audit.audit_tables(engine, ref)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
        print(json.dumps({t: v["rows"] for t, v in out.items()}, indent=0))
        return
    _require_schema_unless_offline(args.cmd)
    if args.cmd == "scheduler":
        from aqt.jobs.scheduler import main as sched_main
        sched_main()
        return
    if args.cmd == "api":
        import uvicorn
        uvicorn.run("aqt.api.main:app", host="0.0.0.0", port=args.port)
        return
    if args.cmd == "health-check":
        from aqt.data.health import run_health_check
        out = run_health_check(args.out)
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return

    from aqt.data import pipeline
    from aqt.db import get_engine, session_scope
    engine = get_engine()
    if args.cmd == "update-daily":
        out = pipeline.run_daily_update(engine, args.date or datetime.now(TPE).date())
    elif args.cmd == "backfill":
        out = pipeline.backfill(engine, args.start, args.end, only_missing=args.only_missing)
    elif args.cmd == "sync-securities":
        out = pipeline.sync_securities(engine)
    elif args.cmd == "sync-calendar":
        out = pipeline.sync_calendar(engine, args.year)
    elif args.cmd == "sync-fundamentals":
        out = pipeline.sync_fundamentals(engine)
    elif args.cmd == "backfill-revenue":
        out = {m: pipeline.backfill_revenue(engine, m, args.year, args.month) for m in pipeline.MARKETS}
    elif args.cmd == "compute-indicators":
        from aqt.indicators.compute import compute_for_dates
        with session_scope(engine) as s:
            out = compute_for_dates(s, args.start, args.end)
    elif args.cmd == "check-sources":
        from aqt.data.smoke import check_sources
        out = check_sources()
    elif args.cmd == "backfill-full":
        from aqt.data.backfill import FullBackfill
        end = args.end or datetime.now(TPE).date() - timedelta(days=1)
        out = FullBackfill(engine, args.start, end, revenue=not args.no_revenue,
                           rerun_done=args.rerun_done, state_key=args.state_key).run(tuple(args.phases.split(",")))
    elif args.cmd == "backfill-status":
        from aqt.data.backfill import status
        out = status(engine, args.state_key)
    elif args.cmd == "review-quality":
        from aqt.data import quality_review as qr
        from aqt.data.http import Fetcher
        f = Fetcher(engine)
        try:
            out = {"classified": qr.classify_move_issues(engine, f), "known_checks": qr.classify_known_checks(engine)}
            out["sample_verification"] = qr.sample_verification(engine, f, args.sample) if args.sample else []
            out["summary"] = qr.summary(engine)
        finally:
            f.close()
        out_dir = args.out or (os.path.join(get_settings().report_dir, "quality") if get_settings().report_dir else None)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
            path = os.path.join(out_dir, f"quality_review_{datetime.now(TPE):%Y%m%dT%H%M%S}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
            out["saved_to"] = path
    elif args.cmd in ("backtest", "evaluate"):
        from aqt.research import DISCLAIMER
        from aqt.research.engine import BacktestConfig
        from aqt.research import evaluation as ev_mod
        from aqt.db import research_protection
        with session_scope(_open_research_engine()) as s:  # a separate login when AQT_RESEARCH_DATABASE_URL is set
            if args.cmd == "backtest":
                cfg = BacktestConfig(args.start, args.end, initial_cash=args.cash)
                rid, res = ev_mod.run_and_save(s, args.strategy, json.loads(args.params), cfg, "IN_SAMPLE",
                                               {"role": "manual"})
                out = {"run_id": rid, "results_hash": res.results_hash(), "metrics": res.metrics,
                       "rejections": len(res.rejections)}
            else:
                cfg = BacktestConfig(args.start, args.end)
                grid = json.loads(args.grid)
                out = (ev_mod.out_of_sample(s, args.strategy, grid, cfg) if args.mode == "oos" else
                       ev_mod.walk_forward(s, args.strategy, grid, cfg, args.train_days, args.test_days,
                                           anchored=args.anchored))
        out["disclaimer"] = DISCLAIMER
        out["protection"] = research_protection()  # application layer only / separate login, and always "C3 not established"
        rd = get_settings().report_dir
        if rd:
            os.makedirs(os.path.join(rd, "backtests"), exist_ok=True)
            path = os.path.join(rd, "backtests", f"{args.cmd}_{args.strategy}_{datetime.now(TPE):%Y%m%dT%H%M%S}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
            out["saved_to"] = path
    elif args.cmd == "factor-study":
        from aqt.research import DISCLAIMER
        from aqt.research import factors as fm
        from aqt.research.engine import check_readiness
        from aqt.research.records import code_fingerprint
        cfg = fm.StudyConfig(args.start, args.end, horizon=args.horizon, markets=tuple(args.markets.split(",")),
                             study_group=args.group)
        with session_scope(_open_research_engine()) as s:
            check_readiness(s)
            results = fm.run_study(s, cfg)
            ids = fm.save_studies(s, cfg, results, code_fingerprint()[:40])
        mt = fm.multiple_testing(results)
        out = {"study_ids": ids, "multiple_testing": mt, "disclaimer": DISCLAIMER, "factors": {
            f: {**{k: v for k, v in r.items() if k != "per_date"},
                "evidence_label": fm.evidence_label(r, mt["factors"].get(f, {}).get("holm_p"))}
            for f, r in results.items()}}
        rd = get_settings().report_dir
        if rd:
            os.makedirs(os.path.join(rd, "research"), exist_ok=True)
            path = os.path.join(rd, "research", f"factor_study_{args.group}_h{args.horizon}_{args.markets.replace(',', '-')}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
            out = {"saved_to": path, "multiple_testing": mt, "study_ids": ids}
    elif args.cmd == "sim-open":
        from datetime import datetime as _dt
        from datetime import time as _t
        from decimal import Decimal as _D
        from aqt.data.pit import TPE as _TPE
        from aqt.sim import daily as simd
        from aqt.sim import ledger as siml
        from aqt.sim.settings import resolve
        start = args.start or _dt.now(_TPE).date()
        with session_scope(engine) as s:
            aid = siml.open_account(s, args.name, _D(str(args.capital)), resolve(args.risk_level),
                                    _dt.combine(start, _t(9), tzinfo=_TPE))
            simd.set_plan(s, aid, simd.AccountPlan(args.purpose, args.strategy, {}, args.strategy_version_id))
        out = {"account_id": aid, "mode": "SIMULATION", "purpose": args.purpose, "strategy": args.strategy}
    elif args.cmd == "sim-run":
        from datetime import datetime as _dt
        from aqt.data.pit import TPE as _TPE
        from aqt.sim.jobs import run_pending
        out = run_pending(engine, args.date or _dt.now(_TPE).date())
    elif args.cmd == "scan":
        from datetime import datetime as _dt
        from aqt.data.pit import TPE as _TPE
        from aqt.scan.run import scan
        with session_scope(engine) as s:
            out = scan(s, args.date or _dt.now(_TPE).date())
    elif args.cmd == "sim-audit":
        from sqlalchemy import select
        from aqt.models import SimAccount
        from aqt.sim.audit import verify_account, verify_chains
        with session_scope(engine) as s:
            ids = [args.account] if args.account else list(s.scalars(select(SimAccount.id).order_by(SimAccount.id)))
            out = {"chains": verify_chains(s), "accounts": [verify_account(s, a) for a in ids]}
        out["ok"] = all(c["ok"] for c in out["chains"].values()) and all(a["ok"] for a in out["accounts"])
    elif args.cmd == "evolve":
        from datetime import datetime as _dt
        from aqt.data.pit import TPE as _TPE
        from aqt.review.evolve import evolve_pending
        with session_scope(_open_research_engine()) as s:  # research: the research login when configured
            out = evolve_pending(s, args.end or _dt.now(_TPE).date(), limit=args.limit)
    elif args.cmd == "sim-status":
        from aqt.sim.report import status
        with session_scope(engine) as s:
            out = status(s)
    elif args.cmd == "research-registry":
        from aqt.research.registry import registry_listing
        with session_scope(_open_research_engine()) as s:
            out = registry_listing(s)
    elif args.cmd == "reconcile-job":
        from aqt.data.reconcile import NotReconcilable, record
        try:
            out = record(engine, args.job_id, args.reason, args.by)
        except NotReconcilable as e:  # explicit refusal (already reconciled, not stuck, no reason ...): exit code 2, nothing written
            raise SystemExit(f"reconcile-job refused: {e}") from None
    elif args.cmd == "integrity-check":
        from aqt.data.integrity import run_integrity_check
        out = run_integrity_check(engine, args.start, args.end, args.out)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    if args.cmd == "sim-audit" and not out["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
