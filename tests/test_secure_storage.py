import tempfile
import unittest
from pathlib import Path

from agentz.checkpoint_store import CheckpointStore, ExecutionCheckpoint, ExecutionCheckpointStore
from agentz.memory import MemoryKind, MemoryError, PersistentMemory
from agentz.secure_storage import EncryptedJSONStore, SecureStorageError, load_or_create_file_key
from agentz.state_engine import AgentState, StateEngine


class SecureStorageTests(unittest.TestCase):
    def test_encrypted_json_round_trip_hides_plaintext_and_detects_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "secret.json"
            key = b"k" * 32
            EncryptedJSONStore(path, key).save({"content": "رسالة سرية"})
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn("رسالة سرية", raw)
            self.assertEqual(EncryptedJSONStore(path, key).load(), {"content": "رسالة سرية"})

            path.write_text(raw[:-2] + "x}", encoding="utf-8")
            with self.assertRaises(SecureStorageError):
                EncryptedJSONStore(path, key).load()

    def test_wrong_key_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "secret.json"
            EncryptedJSONStore(path, b"a" * 32).save({"value": 1})
            with self.assertRaises(SecureStorageError):
                EncryptedJSONStore(path, b"b" * 32).load()

    def test_file_key_is_reused_and_private(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "storage.key"
            first = load_or_create_file_key(path)
            second = load_or_create_file_key(path)
            self.assertEqual(first, second)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_memory_store_is_encrypted_and_restores(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.json"
            key = b"m" * 32
            memory = PersistentMemory(path, encryption_key=key)
            memory.add(MemoryKind.SEMANTIC, "لا يظهر كنص", "test")
            self.assertNotIn("لا يظهر كنص", path.read_text(encoding="utf-8"))
            restored = PersistentMemory(path, encryption_key=key)
            restored.load()
            self.assertEqual(len(restored.list(kind=MemoryKind.SEMANTIC)), 1)
            with self.assertRaises(MemoryError):
                PersistentMemory(path, encryption_key=b"x" * 32).load()

    def test_checkpoint_stores_are_encrypted_and_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            key = b"c" * 32
            execution_path = Path(directory) / "execution.json"
            execution = ExecutionCheckpointStore(execution_path, encryption_key=key)
            checkpoint = ExecutionCheckpoint("r", "p", ("step-001",), status="failed")
            execution.save(checkpoint)
            self.assertNotIn('"request_id"', execution_path.read_text(encoding="utf-8"))
            self.assertEqual(execution.load(), checkpoint)

            state_path = Path(directory) / "state.json"
            engine = StateEngine()
            engine.create_task("احفظ", task_id="task")
            engine.transition("task", AgentState.READY, reason="test")
            state = CheckpointStore(state_path, encryption_key=key)
            state.save(engine)
            restored = state.load()
            self.assertEqual(restored.get_task("task").state, AgentState.READY)


if __name__ == "__main__":
    unittest.main()
