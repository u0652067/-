"""Every command-line entry is classified, and each class has a rule. Written for the PIT branch and kept valid on the
temporary integration (PR #8, PR #9), where more commands exist: a command that appears later is checked by the same rules
the moment it appears, and an unclassified command fails the build.

  research  (backtest, evaluate, factor-study, research-registry): opens its session with research_engine() (a separate
            login when AQT_RESEARCH_DATABASE_URL is set), never with the application engine, and never uses the `engine`
            variable of main()
  audit     (integrity-check, review-quality, reconcile-job): audit services; they must not open a research session
  other     operations (ingest, schedule, API, health ...)

Commands that this branch does not have (they live in PR #8 and PR #9) are pinned as ABSENT while their modules are absent.
Their future wiring must satisfy the rules above and must bring the direct entry tests (see
tests/test_integration_cli_entries.py on the integration).
"""
import ast
import os

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(BACKEND, "aqt", "cli.py")
RESEARCH = {"backtest", "evaluate", "factor-study", "research-registry", "evolve"}
AUDIT = {"integrity-check", "review-quality", "reconcile-job", "reconcile-ledger-verify", "rollback-check", "schema-status",
         "table-audit", "table-compare", "sim-audit"}
OTHER = {"init-db", "update-daily", "backfill", "sync-securities", "sync-calendar", "sync-fundamentals", "backfill-revenue",
         "compute-indicators", "check-sources", "health-check", "backfill-full", "backfill-status", "scheduler", "api",
         # PHASE 3/4 production jobs: they write simulation / scan records; market reads inside go through DataView (guarded)
         "scan", "sim-open", "sim-run", "sim-status"}
# command -> the module that implements what it runs; while the module is absent the command must be absent too
NOT_IN_THIS_BRANCH = {"factor-study": "aqt/research/factors.py", "research-registry": "aqt/research/registry.py",
                      "reconcile-job": "aqt/data/reconcile.py"}


def _tree():
    return ast.parse(open(CLI, encoding="utf-8").read())


def _commands():
    out = set()
    for node in ast.walk(_tree()):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_parser":
            if node.args and isinstance(node.args[0], ast.Constant):
                out.add(node.args[0].value)
    return out


def _handlers():
    """{command: source of its dispatch branch} from the `if/elif args.cmd == ...` chain."""
    src = open(CLI, encoding="utf-8").read()
    out = {}
    for node in ast.walk(_tree()):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
            continue
        t = node.test
        if not (isinstance(t.left, ast.Attribute) and t.left.attr == "cmd"):
            continue
        names = []
        for c in t.comparators:
            if isinstance(c, ast.Constant):
                names.append(c.value)
            elif isinstance(c, (ast.Tuple, ast.List)):
                names += [e.value for e in c.elts if isinstance(e, ast.Constant)]
        body = "\n".join(ast.get_source_segment(src, s) or "" for s in node.body)
        body_names = {n.id for s in node.body for n in ast.walk(s) if isinstance(n, ast.Name)}
        for n in names:
            out.setdefault(n, (body, body_names))  # the outermost branch (ast.walk is breadth first)
    return out


def test_every_command_is_classified():
    unknown = _commands() - RESEARCH - AUDIT - OTHER
    assert not unknown, f"classify the new command(s) {sorted(unknown)} as research, audit or other, and add the entry tests"
    assert RESEARCH.isdisjoint(AUDIT) and RESEARCH.isdisjoint(OTHER) and AUDIT.isdisjoint(OTHER)


@pytest.mark.parametrize("cmd", sorted(NOT_IN_THIS_BRANCH))
def test_commands_of_other_pull_requests_are_pinned_absent_until_their_module_exists(cmd):
    exists = os.path.exists(os.path.join(BACKEND, NOT_IN_THIS_BRANCH[cmd]))
    if exists:
        assert cmd in _commands(), f"{NOT_IN_THIS_BRANCH[cmd]} exists, so {cmd} is wired and the entry rules below apply"
    else:
        assert cmd not in _commands(), (f"{cmd} appeared before {NOT_IN_THIS_BRANCH[cmd]}: wire it through research_engine() "
                                        "(or as an audit service) and add its direct entry tests")


def test_every_research_command_that_exists_has_a_dispatch_branch_and_every_branch_is_known():
    handlers = _handlers()
    for cmd in _commands():
        assert cmd in handlers, f"{cmd} is declared but never dispatched"
    assert set(handlers) <= RESEARCH | AUDIT | OTHER


def test_research_commands_open_their_session_with_the_research_engine_only():
    handlers = _handlers()
    seen = [c for c in RESEARCH if c in handlers]
    assert {"backtest", "evaluate"} <= set(seen)  # the rule must have something to bite on in every branch
    for cmd in seen:
        body, names = handlers[cmd]
        assert "research_engine(" in body, cmd
        assert "get_engine(" not in body, cmd
        assert "engine" not in names, f"{cmd} uses main()'s application engine"


def test_audit_commands_never_open_a_research_session():
    handlers = _handlers()
    for cmd in AUDIT:
        if cmd in handlers:
            assert "research_engine" not in handlers[cmd][0], cmd
            assert "as_research_session" not in handlers[cmd][0], cmd
