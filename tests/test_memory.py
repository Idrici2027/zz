"""Acceptance tests for durable local memory."""

import tempfile
import unittest
from pathlib import Path

from agentz.memory import MemoryError, MemoryKind, PersistentMemory


class Clock:
    def __init__(self):
        self.value = 0

    def __call__(self):
        self.value += 1
        return f"2026-12-21T22:10:{self.value:02d}Z"


class PersistentMemoryTests(unittest.TestCase):
    def test_records_survive_reload_with_kind_source_and_confidence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.json"
            clock = Clock()
            memory = PersistentMemory(path, clock=clock)
            record = memory.add(
                MemoryKind.SEMANTIC,
                "المستخدم يفضل العربية",
                "user_message:1",
                confidence=0.8,
                memory_id="preference-1",
            )

            restored = PersistentMemory(path)
            restored.load()

            self.assertEqual(restored.get(record.memory_id), record)
            self.assertEqual(restored.list(kind=MemoryKind.SEMANTIC), (record,))

    def test_search_is_case_insensitive_and_excludes_deleted_records(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = PersistentMemory(Path(directory) / "memory.json", clock=Clock())
            memory.add(MemoryKind.EPISODIC, "Opened GitHub repository", "task:1", memory_id="a")
            memory.add(MemoryKind.PROCEDURAL, "Use the local checkpoint", "docs:1", memory_id="b")

            self.assertEqual([item.memory_id for item in memory.search("GITHUB")], ["a"])
            memory.delete("a")
            self.assertEqual(memory.search("github"), ())
            self.assertEqual(
                memory.get("a", include_deleted=True).deleted_at, "2026-12-21T22:10:03Z"
            )

    def test_delete_is_idempotent_and_tombstone_is_persisted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.json"
            memory = PersistentMemory(path, clock=Clock())
            memory.add(MemoryKind.USER_CONTEXT, "بيانات اختبار", "test", memory_id="user-1")
            deleted = memory.delete("user-1")
            again = memory.delete("user-1")

            self.assertEqual(again, deleted)
            restored = PersistentMemory(path)
            restored.load()
            with self.assertRaises(KeyError):
                restored.get("user-1")
            self.assertEqual(restored.get("user-1", include_deleted=True), deleted)

    def test_conflicting_records_are_preserved_with_distinct_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = PersistentMemory(Path(directory) / "memory.json", clock=Clock())
            first = memory.add(
                MemoryKind.SEMANTIC, "الموقع في الجزائر", "source:a", memory_id="fact-a"
            )
            second = memory.add(
                MemoryKind.SEMANTIC, "الموقع في المغرب", "source:b", memory_id="fact-b"
            )

            results = memory.search("الموقع")
            self.assertEqual(
                {item.memory_id for item in results}, {first.memory_id, second.memory_id}
            )
            self.assertEqual({item.source for item in results}, {"source:a", "source:b"})

    def test_invalid_records_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.json"
            path.write_text('{"schema_version": 1, "records": [{"bad": true}]}', encoding="utf-8")
            memory = PersistentMemory(path)

            with self.assertRaises(MemoryError):
                memory.load()

            with self.assertRaises(MemoryError):
                memory.add(MemoryKind.SEMANTIC, "content", "source", confidence=2)


if __name__ == "__main__":
    unittest.main()
