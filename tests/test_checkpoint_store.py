"""Acceptance tests for local checkpoint persistence."""

import tempfile
import unittest
from pathlib import Path

from agentz.checkpoint_store import (
    CheckpointStore,
    CheckpointStoreError,
    ExecutionCheckpoint,
    ExecutionCheckpointStore,
)
from agentz.state_engine import AgentState, StateEngine


class CheckpointStoreTests(unittest.TestCase):
    def test_round_trip_preserves_task_and_audit_history(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CheckpointStore(Path(directory) / "state" / "checkpoint.json")
            engine = StateEngine()
            engine.create_task("احفظ الحالة", task_id="checkpoint-task")
            engine.transition("checkpoint-task", AgentState.READY, reason="test_ready")
            engine.transition("checkpoint-task", AgentState.PLANNING, reason="test_planning")

            store.save(engine)
            restored = store.load()

            self.assertEqual(restored.get_task("checkpoint-task").state, AgentState.PLANNING)
            self.assertEqual(restored.checkpoint(), engine.checkpoint())

    def test_corrupt_checkpoint_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint.json"
            path.write_text('{"schema_version": 999}', encoding="utf-8")

            with self.assertRaises(CheckpointStoreError):
                CheckpointStore(path).load()

    def test_save_replaces_previous_checkpoint_without_temp_files_left_behind(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            path = directory_path / "checkpoint.json"
            store = CheckpointStore(path)
            engine = StateEngine()
            engine.create_task("نسخة أولى", task_id="atomic-task")
            store.save(engine)
            first_contents = path.read_text(encoding="utf-8")

            engine.transition("atomic-task", AgentState.READY, reason="advance")
            store.save(engine)

            self.assertNotEqual(path.read_text(encoding="utf-8"), first_contents)
            self.assertEqual(list(directory_path.glob(".*.tmp")), [])

    def test_execution_checkpoint_round_trip_and_corruption_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "execution.json"
            store = ExecutionCheckpointStore(path)
            checkpoint = ExecutionCheckpoint(
                "request-1",
                "plan-1",
                ("step-001",),
                status="failed",
                request_fingerprint="fingerprint-1",
            )
            store.save(checkpoint)
            self.assertEqual(store.load(), checkpoint)

            path.write_text('{"schema_version": 999}', encoding="utf-8")
            with self.assertRaises(CheckpointStoreError):
                store.load()

    def test_execution_checkpoint_schema_one_loads_without_attempts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "execution.json"
            path.write_text(
                '{"schema_version": 1, "request_id": "request-1", '
                '"plan_id": "plan-1", "completed_steps": ["step-001"], '
                '"status": "failed"}',
                encoding="utf-8",
            )

            checkpoint = ExecutionCheckpointStore(path).load()

            self.assertEqual(checkpoint.completed_steps, ("step-001",))
            self.assertEqual(checkpoint.attempts, ())


if __name__ == "__main__":
    unittest.main()
