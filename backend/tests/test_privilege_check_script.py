"""Static guard rails on backend/ops/privilege_check.py, the script that checks the PROPOSED research role in a PostgreSQL created and
destroyed by the script itself (it needs the docker CLI on the host, so it cannot run inside the test image; its evidence is the
output file kept in the review package and re-checked by the review verifier).

These tests only make sure the script keeps its promises: no Alembic, no existing test database, no shared compose project, project
scoped teardown, and the sentence that it does not establish C3.
"""
import ast
import os
import re

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(BACKEND, "ops", "privilege_check.py"), encoding="utf-8").read()


def _code_without_docstrings_and_comments():
    tree = ast.parse(SRC)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node, clean=False) is not None:
            node.body[0].value.value = ""  # drop the docstring text
    return ast.unparse(tree)


def test_the_script_never_uses_alembic_or_any_existing_database():
    code = _code_without_docstrings_and_comments()
    assert "alembic.command" not in code and "command.upgrade" not in code and "alembic upgrade" not in code
    assert "aqt-testdb" not in code and SRC.count("aqt-db-1") == 1  # the only mention is the tuple of containers it merely inspects
    assert "AQT_DATABASE_URL" not in code and "AQT_TEST_DATABASE_URL" not in code and "get_settings" not in code


def test_the_script_creates_its_own_project_and_removes_only_that_project():
    assert 'f"aqtiso-priv-' in SRC or "aqtiso-priv-" in SRC
    assert '"down", "-v", "--remove-orphans"' in SRC
    assert re.search(r'base = \["docker", "compose", "-p", project, "-f", cf\]', SRC)  # every compose call names the new project and its own file
    assert not re.search(r'"-p", "aqt"[,\]]', SRC)  # never the production project name
    assert "name: {project}" in SRC  # and the temporary compose file names that project too


def test_the_script_reads_the_production_containers_only_with_docker_inspect():
    assert SRC.count('"docker", "inspect"') == 1
    for verb in ('"stop"', '"rm"', '"restart"', '"kill"', '"pause"'):
        assert verb not in SRC  # no verb that could touch another container


def test_the_script_says_what_it_does_not_prove():
    assert "does NOT establish C3" in SRC and SRC.count("does NOT establish C3") >= 3
