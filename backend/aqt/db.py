import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import aqt.capability  # noqa: F401  (installs the query guard on every engine)
from aqt.config import get_settings

_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None


def get_engine(url: str | None = None) -> Engine:
    global _engine, _SessionLocal
    if url is not None:
        return create_engine(url, pool_pre_ping=True, future=True)
    if _engine is None:
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True, future=True)
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


class ResearchLoginRequired(RuntimeError):
    pass


def research_protection() -> dict:
    """What protects a research command right now, stated the same way everywhere (CLI output, logs, review status).
    c3_established is ALWAYS False here: the application cannot see whether a database role without the five restricted or
    derived tables exists, and the role and the database-side interface are proposals, not applied."""
    s = get_settings()
    if getattr(s, "research_database_url", None):
        return {"mode": "separate_login_configured", "c3_established": False,
                "note": "a separate research login is configured, but C3 is NOT established: the role and the database-side "
                        "interface are proposals; this process cannot verify what the login may read"}
    return {"mode": "application_layer_only", "c3_established": False,
            "fail_closed_when_login_missing": bool(getattr(s, "research_require_login", False)),
            "note": "application layer only (ResearchSession); C3 NOT established; the research command uses the application login"}


def research_engine() -> Engine:
    """The engine for backtest, evaluate and factor-study. With AQT_RESEARCH_DATABASE_URL it is a different login.
    Without it: a development fallback to the application login (loud, application layer only, C3 not established), or, with
    AQT_RESEARCH_REQUIRE_LOGIN on, a refusal."""
    s = get_settings()
    url = s.research_database_url
    if not url:
        if getattr(s, "research_require_login", False):
            raise ResearchLoginRequired("AQT_RESEARCH_REQUIRE_LOGIN is on and AQT_RESEARCH_DATABASE_URL is not set: refusing to "
                                        "run research on the application login (fail closed)")
        logging.getLogger("aqt").warning("no separate research database role: the PIT guard is application-level only "
                                         "(C3 NOT established; the research command runs on the application login)")
        return get_engine()
    return get_engine(url)


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    if engine is not None:
        factory = sessionmaker(bind=engine, expire_on_commit=False)
    else:
        get_engine()
        factory = _SessionLocal
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
