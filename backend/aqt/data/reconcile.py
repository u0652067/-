"""Establish what a job that never reported an end state actually did (`python -m aqt.cli reconcile-job`).

A daily_update killed mid-run stays RUNNING. job_runs is history, so that row is never changed. Instead:
`verify_daily_job` rebuilds the facts from the job's own raw payloads and the stored rows, read-only, and
`record` appends the result to job_reconciliations with reason, evidence, time and executor.

Only a DATA_COMPLETE record in job_reconciliations for that exact job clears the day in integrity-check.

Until that table exists on production, `ledger_append` keeps an interim record in a hash-chained JSONL file. It is
evidence for reviewers. Nothing reads it for readiness: a ledger entry never makes a date usable.
"""
import gzip
import hashlib
import json
import uuid
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from aqt.data.pipeline import DAILY

STALE_AFTER = timedelta(hours=2)
SAME_RUN_WINDOW = timedelta(minutes=30)
TABLES = {"quotes": "daily_prices", "institutional": "institutional_trades", "margin": "margin_trades",
          "valuation": "valuations"}
NOT_COMPARED = {"code", "name", "market", "trade_date", "source", "note"}
METHOD_VERSION = "2026-11-05.2"
LEDGER_FORMAT = 2
LEDGER_STATUS = "INTERIM_FILE_EVIDENCE_NOT_A_DATABASE_RECONCILIATION"  # the only state a file entry can claim
METHOD = ("Read-only transaction. For each of the 8 daily datasets: take the payload this job stored, check its "
          "sha256, parse it with the production parser and compare every record field with the stored row. Report "
          "rows in the payload but not stored, stored but not in the payload, and duplicates on either side. List "
          "what the job wrote by raw_payload_id, then check indicators, quality issues and later runs. Reproduce: "
          "python -m aqt.cli reconcile-job --job-id <id> --out <file>")


class NotReconcilable(RuntimeError):
    pass


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (bool, str)) or isinstance(b, (bool, str)):
        return str(a) == str(b)
    return Decimal(str(a)) == Decimal(str(b))


def _norm(v) -> str | None:
    """Same text for the same value, whether it came from JSON or from a NUMERIC column."""
    if v is None or isinstance(v, (bool, str)):
        return None if v is None else str(v)
    return format(Decimal(str(v)).normalize(), "f")


def _row_sha(rec: dict | None, fields: list[str]) -> str | None:
    if rec is None:
        return None
    return hashlib.sha256(json.dumps([[k, _norm(rec.get(k))] for k in fields]).encode()).hexdigest()


def _dataset(c: Connection, market: str, dataset: str, d: date, job_start: datetime) -> dict:
    tag = f"{market.lower()}_{dataset}"
    out = {"dataset": tag, "ok": False}
    raw = c.execute(text(
        "SELECT id, source, url, params, sha256, content_gz, http_status, parse_status, fetched_at FROM raw_payloads "
        "WHERE dataset=:t AND data_date=:d AND fetched_at>=:a AND fetched_at<:b ORDER BY fetched_at DESC LIMIT 1"),
        {"t": tag, "d": d, "a": job_start, "b": job_start + SAME_RUN_WINDOW}).mappings().first()
    if raw is None:
        out["problem"] = "the job stored no payload for this dataset"
        return out
    body = gzip.decompress(raw["content_gz"])
    sha_ok = hashlib.sha256(body).hexdigest() == raw["sha256"]
    previous = c.execute(text("SELECT sha256 FROM raw_payloads WHERE dataset=:t AND data_date=:d AND fetched_at<:a "
                              "ORDER BY fetched_at DESC LIMIT 1"), {"t": tag, "d": d, "a": raw["fetched_at"]}).scalar()
    parsed = DAILY[(market, dataset)][2](json.loads(body), d).records
    recs = {r.code: asdict(r) for r in parsed}
    table = TABLES[dataset]
    stored = c.execute(text(f"SELECT s.code, t.* FROM {table} t JOIN securities s ON s.id=t.security_id "
                            "WHERE t.trade_date=:d AND s.market=:m"), {"d": d, "m": market}).mappings().all()
    rows = {r["code"]: dict(r) for r in stored}
    missing, extra = sorted(set(recs) - set(rows)), sorted(set(rows) - set(recs))
    from_payload = sum(1 for r in rows.values() if r["raw_payload_id"] == raw["id"])
    mismatched, detail = [], []
    any_rec = next(iter(recs.values()), {})
    fields = sorted(k for k in any_rec if k not in NOT_COMPARED and (not rows or k in next(iter(rows.values()))))
    for code in sorted(set(recs) | set(rows)):
        rec, row = recs.get(code), rows.get(code)
        same = rec is not None and row is not None and all(_same(rec[k], row[k]) for k in fields)
        if rec is not None and row is None:
            mismatched.append(f"{code}: not stored")
        elif rec is not None and not same:
            mismatched.append(code)
        detail.append({"dataset": tag, "code": code, "raw_payload_id": raw["id"],
                       "stored_raw_payload_id": row["raw_payload_id"] if row else None, "fields": len(fields),
                       "payload_sha256": _row_sha(rec, fields), "stored_sha256": _row_sha(row, fields),
                       "match": same and row["raw_payload_id"] == raw["id"]})
    out.update(raw_payload_id=raw["id"], source=raw["source"], url=raw["url"], request_params=raw["params"],
               gz_bytes=len(raw["content_gz"]), fields_compared=fields, rows=detail,
               fetched_at=str(raw["fetched_at"]), http_status=raw["http_status"],
               parse_status=raw["parse_status"], sha256=raw["sha256"], sha256_verified=sha_ok,
               same_as_previous_payload=previous == raw["sha256"], payload_records=len(recs), stored_rows=len(rows),
               stored_rows_from_this_payload=from_payload, value_mismatches=len(mismatched),
               mismatch_sample=mismatched[:10], payload_duplicate_records=len(parsed) - len(recs),
               stored_duplicate_rows=len(stored) - len(rows), in_payload_not_stored=missing[:10],
               stored_not_in_payload=extra[:10])
    out["ok"] = bool(recs) and sha_ok and raw["http_status"] == 200 and raw["parse_status"] == "OK" \
        and from_payload == len(recs) == len(rows) and not mismatched and not missing and not extra \
        and len(parsed) == len(recs) and len(stored) == len(rows)
    return out


def _written_scope(c: Connection, start: datetime, last_fetch: datetime) -> dict:
    """Rows in any table that point at a payload this job fetched."""
    ids = [r[0] for r in c.execute(text("SELECT id FROM raw_payloads WHERE fetched_at BETWEEN :a AND :b"),
                                   {"a": start, "b": last_fetch})]
    tables = [r[0] for r in c.execute(text("SELECT table_name FROM information_schema.columns WHERE "
                                           "table_schema='public' AND column_name='raw_payload_id' ORDER BY 1"))]
    return {"payload_ids": ids, "rows_by_table": {t: c.execute(text(
        f"SELECT count(*) FROM {t} WHERE raw_payload_id = ANY(:i)"), {"i": ids}).scalar() for t in tables}}


def verify_daily_job(engine: Engine, job_id: int, now: datetime | None = None) -> dict:
    """Read-only: facts about a stale daily_update, and the outcome they support."""
    now = now or datetime.now(timezone.utc)
    with engine.connect() as c:
        c.execute(text("SET TRANSACTION READ ONLY"))
        job = c.execute(text("SELECT id, job_name, status, started_at, finished_at, params, result "
                             "FROM job_runs WHERE id=:i"), {"i": job_id}).mappings().first()
        if job is None:
            raise NotReconcilable(f"job {job_id} does not exist")
        if job["job_name"] != "daily_update" or job["status"] != "RUNNING":
            raise NotReconcilable(f"job {job_id} is {job['job_name']}/{job['status']}: only a stuck daily_update")
        if now - job["started_at"] < STALE_AFTER:
            raise NotReconcilable(f"job {job_id} started less than {STALE_AFTER} ago: it may still be running")
        d = date.fromisoformat(job["params"]["date"])
        datasets = [_dataset(c, m, ds, d, job["started_at"]) for (m, ds) in DAILY]
        same_day = [dict(r) | {"started_at": str(r["started_at"]), "finished_at": str(r["finished_at"])} for r in
                    c.execute(text("SELECT id, status, started_at, finished_at FROM job_runs "
                                   "WHERE job_name='daily_update' AND params->>'date'=:d ORDER BY started_at"),
                              {"d": str(d)}).mappings()]
        earlier_success = [r["id"] for r in same_day if r["status"] == "SUCCESS" and r["id"] != job_id]
        n = lambda q: c.execute(text(q), {"d": d}).scalar()  # noqa: E731
        priced = n("SELECT count(*) FROM daily_prices WHERE trade_date=:d AND close IS NOT NULL")
        fetched = [x["fetched_at"] for x in datasets if "fetched_at" in x]
        scope = _written_scope(c, job["started_at"], max(fetched)) if fetched else {}
        steps = {
            "priced_rows": priced,
            "indicator_rows": n("SELECT count(*) FROM technical_indicators WHERE trade_date=:d"),
            "indicators_computed_at": str(n("SELECT max(computed_at) FROM technical_indicators WHERE trade_date=:d")),
            "quality_issues": n("SELECT count(*) FROM data_quality_issues WHERE trade_date=:d"),
            "quality_issues_unclassified": n("SELECT count(*) FROM data_quality_issues WHERE trade_date=:d "
                                             "AND classification IS NULL"),
            "quality_issue_duplicates": n("SELECT count(*) - count(DISTINCT (check_name, security_id)) "
                                          "FROM data_quality_issues WHERE trade_date=:d"),
            "next_trading_day_success": n("SELECT count(*) FROM job_runs WHERE job_name='daily_update' "
                                          "AND status='SUCCESS' AND (params->>'date')::date > :d"),
        }
    quotes = [x for x in datasets if x["dataset"].endswith("_quotes")]
    prices_unchanged = all(x.get("same_as_previous_payload") for x in quotes)
    checks = {"every_dataset_matches_its_payload": all(x["ok"] for x in datasets),
              "earlier_success_on_the_same_day": bool(earlier_success),
              "prices_unchanged_since_that_success": prices_unchanged,
              "indicators_exist": steps["indicator_rows"] > 0,
              "quality_issues_classified": steps["quality_issues_unclassified"] == 0}
    rows = [r for x in datasets for r in x.pop("rows", [])]
    return {"rows": rows, "rows_compared": len(rows), "rows_matching": sum(r["match"] for r in rows),
            "rows_sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
            "method": METHOD, "method_version": METHOD_VERSION, "written_scope": scope, "job_run_id": job_id,
            "job_status_in_job_runs": job["status"], "job_result_in_job_runs": job["result"],
            "data_date": str(d), "started_at": str(job["started_at"]), "verified_at": str(now),
            "same_day_jobs": same_day, "datasets": datasets, "downstream": steps, "checks": checks,
            "outcome": "DATA_COMPLETE" if all(checks.values()) else "DATA_INCOMPLETE"}


def _prior(c: Connection, job_id: int):
    return c.execute(text("SELECT id, outcome, executed_by, reconciled_at, evidence_sha256 FROM job_reconciliations "
                          "WHERE job_run_id=:j ORDER BY id LIMIT 1"), {"j": job_id}).mappings().first()


def _already(job_id: int, prior) -> NotReconcilable:
    return NotReconcilable(f"job {job_id} was already reconciled by reconciliation #{prior['id']} ({prior['outcome']}, "
                           f"by {prior['executed_by']} at {prior['reconciled_at']}, evidence {prior['evidence_sha256'][:12]}): a job "
                           "is reconciled ONCE. A second record is refused and nothing was written; read-only verification "
                           "(without --record) can still be repeated")


def record(engine: Engine, job_id: int, reason: str, executed_by: str) -> dict:
    """Append the reconciliation. job_runs is not touched. One record per job: the evidence carries the verification time, so a
    second run would never be 'the same' evidence and would append a second, possibly contradicting, row (the latest row wins in
    integrity-check). It is refused instead: explicit, no write. (The unique key on job + evidence hash stays as a backstop.)"""
    if not reason.strip() or not executed_by.strip():
        raise NotReconcilable("reason and executor are required")
    with engine.connect() as c:
        prior = _prior(c, job_id)
    if prior:
        raise _already(job_id, prior)
    evidence = verify_daily_job(engine, job_id)
    evidence.pop("rows")  # rows_sha256 stays; the row list itself is a reviewer file
    body = json.dumps(evidence, ensure_ascii=False, sort_keys=True, default=str)
    sha = hashlib.sha256(body.encode()).hexdigest()
    with engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 7_200_000_000 + job_id})  # two concurrent records of one job queue here
        prior = _prior(c, job_id)
        if prior:
            raise _already(job_id, prior)
        rid = c.execute(text(
            "INSERT INTO job_reconciliations (job_run_id, outcome, reason, method, method_version, verified_at, "
            "evidence, evidence_sha256, executed_by) VALUES (:j, :o, :r, :m, :v, :t, CAST(:e AS jsonb), :s, :b) "
            "RETURNING id"),
            {"j": job_id, "o": evidence["outcome"], "r": reason, "m": METHOD, "v": METHOD_VERSION,
             "t": evidence["verified_at"], "e": body, "s": sha, "b": executed_by}).scalar()
    return {"id": rid, "outcome": evidence["outcome"], "evidence_sha256": sha}


def _entry_sha(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "entry_sha256"}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def ledger_verify(path: str) -> dict:
    """Detects an edited, removed, inserted or reordered entry. Cutting entries off the end leaves a shorter valid
    chain, so the head hash has to be compared with the one kept elsewhere (git history)."""
    problems, prev, n, head, ids, seen_v2 = [], None, 0, None, set(), False
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            e = json.loads(line)
            head = _entry_sha(e)
            if e.get("seq") != n:
                problems.append(f"line {n}: seq is {e.get('seq')}")
            if e.get("prev_entry_sha256") != prev:
                problems.append(f"line {n}: does not chain to the previous entry")
            if "entry_sha256" in e and e["entry_sha256"] != head:
                problems.append(f"line {n}: content does not match entry_sha256")
            if e.get("format") == LEDGER_FORMAT:
                seen_v2 = True
                if e.get("entry_id") in ids or not e.get("entry_id"):
                    problems.append(f"line {n}: duplicate or missing entry_id")
                ids.add(e.get("entry_id"))
                if e.get("status") != LEDGER_STATUS:  # a file can never claim to be a database reconciliation
                    problems.append(f"line {n}: illegal status {e.get('status')!r}")
                if "entry_sha256" not in e:
                    problems.append(f"line {n}: entry_sha256 missing")
            elif seen_v2 or n > 1:
                problems.append(f"line {n}: legacy entry after the first line")
            if e.get("outcome") not in ("DATA_COMPLETE", "DATA_INCOMPLETE"):
                problems.append(f"line {n}: illegal outcome {e.get('outcome')!r}")
            prev = head
    return {"entries": n, "head_sha256": head, "ok": not problems, "problems": problems}


def ledger_append(path: str, evidence: dict, evidence_sha256: str, reason: str, operator: str, tool_commit: str,
                  recorded_at: datetime | None = None) -> dict:
    """Interim record outside the database. Refuses to extend a chain that does not verify."""
    if not reason.strip() or not operator.strip():
        raise NotReconcilable("reason and operator are required")
    try:
        state = ledger_verify(path)
    except FileNotFoundError:
        state = {"entries": 0, "head_sha256": None, "ok": True, "problems": []}
    if not state["ok"]:
        raise NotReconcilable(f"ledger does not verify: {state['problems']}")
    entry = {
        "format": LEDGER_FORMAT, "entry_id": str(uuid.uuid4()), "seq": state["entries"] + 1,
        "prev_entry_sha256": state["head_sha256"], "status": LEDGER_STATUS,
        "job_run_id": evidence["job_run_id"], "data_date": evidence["data_date"], "outcome": evidence["outcome"],
        "reason": reason, "method": evidence["method"], "method_version": evidence["method_version"],
        "verified_at": evidence["verified_at"], "recorded_at": str(recorded_at or datetime.now(timezone.utc)),
        "operator": operator, "tool_commit": tool_commit, "rows_compared": evidence["rows_compared"],
        "rows_matching": evidence["rows_matching"], "rows_sha256": evidence["rows_sha256"],
        "evidence_sha256": evidence_sha256,
    }
    entry["entry_sha256"] = _entry_sha(entry)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
    return entry
