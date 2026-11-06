"""Static checks on the PROPOSED research role (backend/ops/research_role.sql): it fails closed for all five restricted or
derived tables, stays in step with the application allowlist, and cannot be loosened by adding a name to the allowlist.

Nothing here connects to a database or applies the role. C3 of SOURCE_OF_TRUTH.md is not established by these tests: the
role is a proposal, and the DB-side narrow interface it would need (0005c_research_api.py) is a proposal too.
"""
import os
import re

import pytest

from aqt import capability as cap

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIVE = frozenset({"institutional_trades", "margin_trades", "valuations", "raw_payloads", "data_quality_issues"})


def _sql(path):
    text = open(os.path.join(BACKEND, *path), encoding="utf-8").read()
    return re.sub(r"--[^\n]*", "", text)  # comments say what is NOT granted; only statements count


def _statements(sql):
    return [s.strip() for s in sql.split(";") if s.strip()]


def _grants(sql, privilege):
    """{table} granted `privilege` (or ALL) to aqt_research, by explicit name; ALL TABLES / PUBLIC are returned as markers."""
    tables = set()
    for st in _statements(sql):
        m = re.match(r"GRANT\s+(.+?)\s+ON\s+(.+?)\s+TO\s+(.+)$", st, re.I | re.S)
        if not m:
            continue
        privs = {p.strip().upper() for p in m.group(1).split(",")}
        if not ({privilege, "ALL", "ALL PRIVILEGES"} & privs):
            continue
        target = re.sub(r"\s+", " ", m.group(2).strip())
        if re.search(r"\bALL TABLES\b", target, re.I):
            tables.add("<ALL TABLES>")
        elif re.match(r"(SEQUENCE|SCHEMA|FUNCTION|DATABASE)\b", target, re.I) or "ALL SEQUENCES" in target.upper():
            continue
        else:
            tables |= {t.strip().lower().replace("public.", "") for t in target.replace("TABLE ", "").split(",") if t.strip()}
    return tables


def test_the_role_has_no_select_on_any_of_the_five_tables():
    sql = _sql(("ops", "research_role.sql"))
    selected = _grants(sql, "SELECT")
    assert selected, "the parser found no grants: the test would pass for the wrong reason"
    assert not (selected & FIVE), sorted(selected & FIVE)
    assert "<ALL TABLES>" not in selected  # a blanket grant would reopen all five
    assert not re.search(r"\bTO\s+PUBLIC\b", sql, re.I)
    assert not re.search(r"ALTER\s+DEFAULT\s+PRIVILEGES", sql, re.I)  # default grants would reach tables created later


def test_the_role_grants_no_write_to_the_five_tables_either():
    sql = _sql(("ops", "research_role.sql"))
    for priv in ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
        assert not (_grants(sql, priv) & FIVE), priv


def test_the_role_starts_from_nothing_and_every_grant_comes_after_the_revoke():
    sql = _sql(("ops", "research_role.sql"))
    sts = _statements(sql)
    rev = next(i for i, s in enumerate(sts) if re.match(r"REVOKE\s+ALL\s+ON\s+ALL\s+TABLES", s, re.I))
    first_grant = next(i for i, s in enumerate(sts) if re.match(r"GRANT\s+(SELECT|INSERT)", s, re.I))
    assert rev < first_grant
    assert re.search(r"NOSUPERUSER", sql) and re.search(r"NOCREATEROLE", sql)


def test_the_role_reads_exactly_the_application_allowlist_and_writes_exactly_its_records():
    sql = _sql(("ops", "research_role.sql"))
    assert _grants(sql, "SELECT") == set(cap.RESEARCH_READ_TABLES)
    assert _grants(sql, "INSERT") == set(cap.RESEARCH_WRITE_TABLES)


@pytest.mark.parametrize("table", sorted(FIVE))
def test_a_table_added_to_the_research_allowlist_fails_the_build(table):
    """The five names must stay out of the allowlist, and the forbidden set must keep covering them. A change that adds one
    of them to RESEARCH_READ_TABLES (even together with the role) fails here and in the ResearchSession tests."""
    assert table not in cap.RESEARCH_READ_TABLES
    assert table in cap.RESEARCH_FORBIDDEN_TABLES
    assert table not in cap.RESEARCH_WRITE_TABLES


def test_the_five_are_the_restricted_three_plus_the_two_derived_ones():
    assert FIVE == frozenset(cap.RESTRICTED_TABLES) | {"raw_payloads", "data_quality_issues"}
    assert FIVE <= cap.RESEARCH_FORBIDDEN_TABLES


def test_the_db_side_interface_is_a_proposal_outside_the_version_chain_and_grants_only_execute():
    prop = os.path.join(BACKEND, "alembic", "proposed", "0005c_research_api.py")
    assert os.path.exists(prop)
    assert not os.path.exists(os.path.join(BACKEND, "alembic", "versions", "0005c_research_api.py"))
    for f in os.listdir(os.path.join(BACKEND, "alembic", "versions")):
        if f.endswith(".py"):
            assert "research_api" not in open(os.path.join(BACKEND, "alembic", "versions", f), encoding="utf-8").read(), f
    src = open(prop, encoding="utf-8").read()
    assert not re.search(r"GRANT\s+(SELECT|ALL|INSERT|UPDATE|DELETE)\b[^;\"]*\bTO\b", src, re.I)  # no table privilege, only EXECUTE/USAGE
    assert "SECURITY DEFINER" in src and "SET search_path" in src
    assert 'REVOKE ALL ON FUNCTION research_api.{f} FROM PUBLIC' in src


def test_the_proposed_functions_keep_the_same_whitelists_as_the_application():
    src = open(os.path.join(BACKEND, "alembic", "proposed", "0005c_research_api.py"), encoding="utf-8").read()
    for dataset, source in cap.OBSERVED_DATASETS.items():
        assert f"p_dataset = '{dataset}' AND r.source = '{source}'" in src
    m = re.search(r"q\.dataset IN \(([^)]*)\)", src)
    assert {x.strip().strip("'") for x in m.group(1).split(",")} == set(cap.RESEARCH_QUALITY_DATASETS)
    assert "r.fetched_at <= p_decision_at" in src and "r.http_status = 200" in src and "r.parse_status = 'OK'" in src
    # every function refuses a missing cutoff instead of returning everything (behaviour is executed in tests/test_pit_cutoffs.py)
    assert src.count("IS NULL THEN") == 3 and "q.known_at <= p_known_at AND q.effective_at <= p_known_at" in src
    assert "p_known_at IS NULL OR" not in src
