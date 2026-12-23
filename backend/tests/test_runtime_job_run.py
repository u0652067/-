"""Offline tests for aqt.jobs.runtime.job_run termination handling. All sessions are SYNTHETIC fakes (no database).

No database / network / scheduler:   python -m unittest tests.test_runtime_job_run      (from backend/)
"""
import unittest
from contextlib import contextmanager
from unittest import mock

from aqt.jobs import runtime
from aqt.models import JobRun


class FakeDB:
    """Stands in for session_scope: keeps JobRun objects in memory, counts scopes, can fail on chosen scope numbers."""

    def __init__(self, fail_on=()):
        self.rows: dict[int, JobRun] = {}
        self.scopes = 0
        self.fail_on = set(fail_on)

    @contextmanager
    def scope(self, engine):
        self.scopes += 1
        if self.scopes in self.fail_on:
            raise RuntimeError(f"SYNTHETIC write failure in scope {self.scopes}")
        yield _FakeSession(self)


class _FakeSession:
    def __init__(self, db):
        self.db = db

    def add(self, obj):
        self._pending = obj

    def flush(self):
        obj = self._pending
        obj.id = len(self.db.rows) + 1
        obj.status = obj.status or "RUNNING"
        self.db.rows[obj.id] = obj

    def get(self, model, key):
        assert model is JobRun
        return self.db.rows.get(key)


class JobRunTerminationTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeDB()
        self.engine = object()
        patches = [mock.patch.object(runtime, "session_scope", self.db.scope),
                   mock.patch.object(runtime, "log_event"),
                   mock.patch.object(runtime, "notify")]
        self.log_event, self.notify = patches[1].start(), patches[2].start()
        patches[0].start()
        for p in patches:
            self.addCleanup(p.stop)

    def _row(self):
        self.assertEqual(len(self.db.rows), 1)
        return self.db.rows[1]

    # --- unchanged paths -------------------------------------------------------------------------------------------
    def test_success_records_ctx_status_and_result(self):
        with runtime.job_run(self.engine, "daily_update", {"d": "2026-11-13"}) as ctx:
            ctx.result["rows"] = 5
        jr = self._row()
        self.assertEqual(jr.status, "SUCCESS")
        self.assertIsNotNone(jr.finished_at)
        self.assertEqual(jr.result, {"rows": 5})
        self.assertIsNone(jr.error)
        self.log_event.assert_not_called()
        self.notify.assert_not_called()

    def test_partial_is_still_recorded_as_partial_on_normal_exit(self):
        with runtime.job_run(self.engine, "daily_update") as ctx:
            ctx.partial("SYNTHETIC gap")
        self.assertEqual(self._row().status, "PARTIAL")

    def test_ordinary_exception_unchanged(self):
        with self.assertRaises(ValueError):
            with runtime.job_run(self.engine, "daily_update") as ctx:
                ctx.result["k"] = 1
                raise ValueError("SYNTHETIC boom")
        jr = self._row()
        self.assertEqual(jr.status, "FAILED")
        self.assertIsNotNone(jr.finished_at)
        self.assertEqual(jr.result, {"k": 1})
        self.assertIn("SYNTHETIC boom", jr.error)
        self.assertNotIn("INTERRUPTED", jr.error)
        self.log_event.assert_called_once()
        self.notify.assert_called_once()

    # --- new: termination -------------------------------------------------------------------------------------------
    def _assert_interrupted(self, jr, kind):
        self.assertEqual(jr.status, "FAILED")              # never SUCCESS / PARTIAL / RUNNING, no invented status
        self.assertIn(jr.status, {"RUNNING", "SUCCESS", "PARTIAL", "FAILED", "SKIPPED"})
        self.assertIsNotNone(jr.finished_at)
        self.assertTrue(jr.error.startswith(f"INTERRUPTED: {kind}"))
        self.assertLessEqual(len(jr.error), 8000)
        self.assertEqual(jr.result.get("interrupted"), kind)

    def test_system_exit_recorded_and_reraised_unchanged(self):
        original = SystemExit(143)
        with self.assertRaises(SystemExit) as cm:
            with runtime.job_run(self.engine, "daily_update") as ctx:
                ctx.result["done"] = 3
                raise original
        self.assertIs(cm.exception, original)
        self.assertEqual(cm.exception.code, 143)
        jr = self._row()
        self._assert_interrupted(jr, "SystemExit")
        self.assertIn("code=143", jr.error)
        self.assertEqual(jr.result["done"], 3)
        self.log_event.assert_not_called()                 # interrupt path writes only job_runs
        self.notify.assert_not_called()

    def test_keyboard_interrupt_recorded_and_reraised_unchanged(self):
        original = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt) as cm:
            with runtime.job_run(self.engine, "daily_update"):
                raise original
        self.assertIs(cm.exception, original)
        self._assert_interrupted(self._row(), "KeyboardInterrupt")

    def test_partial_ctx_is_not_reported_as_partial_when_interrupted(self):
        with self.assertRaises(SystemExit):
            with runtime.job_run(self.engine, "daily_update") as ctx:
                ctx.partial("SYNTHETIC gap")
                raise SystemExit(1)
        self.assertEqual(self._row().status, "FAILED")

    def test_finalize_write_failure_keeps_original_interrupt_as_primary(self):
        self.db.fail_on = {2}                             # scope 1 creates the row, scope 2 (finalize) fails
        original = SystemExit(143)
        with self.assertLogs("aqt", level="ERROR") as logs:
            with self.assertRaises(SystemExit) as cm:
                with runtime.job_run(self.engine, "daily_update"):
                    raise original
        self.assertIs(cm.exception, original)
        jr = self._row()
        self.assertEqual(jr.status, "RUNNING")             # nothing written; certainly no fake SUCCESS / PARTIAL
        self.assertIsNone(jr.finished_at)
        self.assertTrue(any("could not record job_runs 1" in m for m in logs.output))

    def test_finalize_missing_row_keeps_original_interrupt(self):
        with self.assertRaises(KeyboardInterrupt):
            with runtime.job_run(self.engine, "daily_update"):
                self.db.rows.clear()                       # row vanished -> s.get returns None
                raise KeyboardInterrupt()

    def test_cannot_create_job_run_propagates_and_body_never_runs(self):
        self.db.fail_on = {1}
        ran = []
        with self.assertRaises(RuntimeError):
            with runtime.job_run(self.engine, "daily_update"):
                ran.append(1)
        self.assertEqual(ran, [])
        self.assertEqual(self.db.rows, {})


if __name__ == "__main__":
    unittest.main()
