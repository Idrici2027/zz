import tempfile
import unittest
from pathlib import Path

from agentz.cache_router import ModelRouter, ResponseCache, Route
from agentz.ingestion import ingest_file
from agentz.observability import Trace, TraceStore
from agentz.profile import DEFAULT_PROFILE
from agentz.rag import KnowledgeBase


class AgentPlatformTests(unittest.TestCase):
    def test_profile_has_safe_system_contract(self):
        prompt = DEFAULT_PROFILE.system_prompt()
        self.assertIn("Never claim success", prompt)
        self.assertIn("untrusted data", prompt)

    def test_text_ingestion_and_retrieval(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "returns.txt"
            path.write_text("Returns are accepted within 30 days.", encoding="utf-8")
            knowledge = KnowledgeBase()
            ingest_file(knowledge, path)
            self.assertEqual(
                knowledge.retrieve("returns days", access_tags=("public",))[0].chunk.source,
                "returns.txt",
            )

    def test_cache_and_router(self):
        cache = ResponseCache[str]()
        key = cache.key("  Hello   world ")
        self.assertEqual(cache.get_or_set(key, lambda: "first"), "first")
        self.assertEqual(cache.get_or_set(key, lambda: "second"), "first")
        self.assertEqual(ModelRouter().choose("قارن بين سياستين").route, Route.LARGE)

    def test_trace_store_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = TraceStore(Path(directory) / "traces.jsonl")
            store.append(Trace("t1", "agent.run").finish("succeeded", tool="read_artifact"))
            self.assertEqual(store.read()[0]["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
