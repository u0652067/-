"""Point-in-time guard for datasets whose `available_at` is a fixed rule, not an observation.

Institutional trades are revised after the fixed 16:30 (2026-11-02: 41 securities changed between the 17:45 and
22:15 fetches). The tables keep only the last version with the same rule time, so reading them can show a value
that did not exist yet. aqt.capability refuses these tables by default.

`institutional_as_observed` is the only permitted path: it rebuilds what this system had actually received at the
decision time from append-only raw_payloads, using `fetched_at`. No observation means no data: history fetched years
later is therefore empty for past decisions, which is the intended fail-closed result.
"""
import gzip
import json
from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from aqt.capability import RESTRICTED_TABLES, DatasetNotAllowed, guarded, refusal, research_guard  # noqa: F401
from aqt.data.sources import tpex, twse
from aqt.models import RawPayload, Security

_TAGS = {"TWSE": "twse_institutional", "TPEX": "tpex_institutional"}
_PARSERS = {"TWSE": twse.parse_institutional, "TPEX": tpex.parse_institutional}  # pure parsers, no pipeline
COLUMNS = ["sid", "d", "foreign_net", "trust_net", "dealer_net", "total_net", "observed_at", "raw_payload_id"]


def institutional_as_observed(session: Session, security_ids: list[int], as_of: date, decision_at: datetime,
                              lookback_days: int = 20) -> pd.DataFrame:
    """Newest version of each trading day's response that had been fetched by `decision_at`."""
    if decision_at.tzinfo is None:
        raise ValueError("decision_at must be timezone-aware")
    if not security_ids:
        return pd.DataFrame(columns=COLUMNS)
    since = as_of - timedelta(days=lookback_days * 2 + 10)
    rows = []
    for market, tag in _TAGS.items():
        codes = {c: sid for sid, c in session.execute(select(Security.id, Security.code).where(
            Security.market == market, Security.id.in_(security_ids)))}
        if not codes:
            continue
        raws = session.execute(
            select(RawPayload.id, RawPayload.data_date, RawPayload.fetched_at, RawPayload.content_gz)
            .where(RawPayload.dataset == tag, RawPayload.data_date > since, RawPayload.data_date <= as_of,
                   RawPayload.fetched_at <= decision_at, RawPayload.http_status == 200, RawPayload.parse_status == "OK")
            .ext(distinct_on(RawPayload.data_date))
            .order_by(RawPayload.data_date, RawPayload.fetched_at.desc(), RawPayload.id.desc())).all()
        parse = _PARSERS[market]
        for raw in raws:
            for r in parse(json.loads(gzip.decompress(raw.content_gz)), raw.data_date).records:
                if r.code in codes:
                    rows.append((codes[r.code], raw.data_date, r.foreign_net, r.trust_net, r.dealer_net, r.total_net,
                                 raw.fetched_at, raw.id))
    df = pd.DataFrame(rows, columns=COLUMNS)
    if df.empty:
        return df
    days = sorted(df.d.unique())[-lookback_days:]
    return df[df.d.isin(days)].sort_values(["sid", "d"]).reset_index(drop=True)
