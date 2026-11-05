"""Read-only evidence for the institutional revision on 2026-11-02, plus a survey of every daily dataset."""
import csv
import gzip
import hashlib
import json
import sys
from dataclasses import asdict
from datetime import date

from sqlalchemy import text

from aqt.data.pipeline import DAILY
from aqt.db import get_engine

OUT = sys.argv[1]
d = date(2026, 11, 2)
out = {"data_date": str(d), "versions": []}
FIELDS = None
with get_engine().connect() as c:
    c.execute(text("SET TRANSACTION READ ONLY"))
    rows = []
    for m, tag in (("TWSE", "twse_institutional"), ("TPEX", "tpex_institutional")):
        raws = c.execute(text("SELECT id, url, params, fetched_at, http_status, parse_status, sha256, content_gz "
                              "FROM raw_payloads WHERE dataset=:t AND data_date=:d ORDER BY fetched_at"),
                         {"t": tag, "d": d}).mappings().all()
        parsed = []
        parse = DAILY[(m, "institutional")][2]
        for r in raws:
            body = gzip.decompress(r["content_gz"])
            payload = json.loads(body)
            recs = {x.code: asdict(x) for x in parse(payload, d).records}
            parsed.append(recs)
            out["versions"].append({
                "market": m, "raw_payload_id": r["id"], "url": r["url"], "params": r["params"],
                "fetched_at": str(r["fetched_at"]), "http_status": r["http_status"], "parse_status": r["parse_status"],
                "sha256": r["sha256"], "sha256_verified": hashlib.sha256(body).hexdigest() == r["sha256"],
                "source_date_in_payload": payload.get("date") or payload.get("reportDate"),
                "source_title": payload.get("title"), "records": len(recs)})
        a, b = parsed[0], parsed[-1]
        stored = {x["code"]: dict(x) for x in c.execute(text(
            "SELECT s.code, t.* FROM institutional_trades t JOIN securities s ON s.id=t.security_id "
            "WHERE t.trade_date=:d AND s.market=:m"), {"d": d, "m": m}).mappings()}
        for code in sorted(set(a) | set(b)):
            x, y = a.get(code), b.get(code)
            if x == y:
                continue
            keys = sorted(k for k in (x or y) if k not in ("code", "name", "market", "trade_date"))
            for k in keys:
                v1, v2 = (x or {}).get(k), (y or {}).get(k)
                if v1 != v2:
                    s = stored.get(code, {}).get(k)
                    rows.append({"market": m, "code": code, "change": "ADDED" if x is None else "CHANGED", "field": k,
                                 "first_17_45": v1, "second_22_15": v2, "stored_now": s,
                                 "stored_equals_second": str(s) == str(v2) or (s is not None and v2 is not None and float(s) == float(v2))})
    out["field_changes"] = len(rows)
    out["codes_changed"] = len({(r["market"], r["code"]) for r in rows})
    out["all_stored_equal_second_version"] = all(r["stored_equals_second"] for r in rows)
    out["stored_rows_point_to"] = [dict(x) for x in c.execute(text(
        "SELECT raw_payload_id, available_at::text AS available_at, count(*) n FROM institutional_trades "
        "WHERE trade_date=:d GROUP BY 1,2 ORDER BY 1"), {"d": d}).mappings()]
    survey = c.execute(text("""
      WITH r AS (SELECT dataset, data_date, count(*) n, count(DISTINCT sha256) v, min(fetched_at) f, max(fetched_at) l
                 FROM raw_payloads WHERE dataset ~ '^(twse|tpex)_(quotes|institutional|margin|valuation)$'
                 GROUP BY 1, 2)
      SELECT dataset, count(*) days, count(*) FILTER (WHERE n > 1) days_fetched_twice,
             count(*) FILTER (WHERE v > 1) days_with_differing_payloads,
             min(data_date)::text first_day, max(data_date)::text last_day,
             count(*) FILTER (WHERE f < data_date + 1) days_first_fetched_same_day
      FROM r GROUP BY 1 ORDER BY 1""")).mappings().all()
    out["survey"] = [dict(x) for x in survey]
    out["days_with_differing_payloads"] = [dict(x) for x in c.execute(text("""
      SELECT dataset, data_date::text d, count(*) n, count(DISTINCT sha256) v, min(fetched_at)::text f, max(fetched_at)::text l,
             string_agg(DISTINCT parse_status, ',') st
      FROM raw_payloads WHERE dataset ~ '^(twse|tpex)_(quotes|institutional|margin|valuation)$'
      GROUP BY 1, 2 HAVING count(DISTINCT sha256) > 1 ORDER BY 2 DESC, 1 LIMIT 80""")).mappings()]
with open(OUT + "/institutional_20261102_evidence.json", "w", encoding="utf-8", newline="\n") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
with open(OUT + "/institutional_20261102_field_changes.csv", "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(json.dumps({k: v for k, v in out.items() if k not in ("versions", "days_with_differing_payloads")}, ensure_ascii=False, default=str, indent=0))
print(len(out["days_with_differing_payloads"]))
for x in out["days_with_differing_payloads"][:24]:
    print(x)
