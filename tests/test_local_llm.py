import unittest

from agentz.local_llm import LocalOpenAICompatibleModel
from agentz.model_catalog import QWEN25_CODER_15B_Q4_K_M


class LocalLLMTests(unittest.TestCase):
    def test_catalog_has_license_url_and_safe_model_size(self):
        self.assertEqual(QWEN25_CODER_15B_Q4_K_M.license, "Apache-2.0")
        self.assertTrue(QWEN25_CODER_15B_Q4_K_M.source_url.startswith("https://huggingface.co/"))
        self.assertGreater(QWEN25_CODER_15B_Q4_K_M.expected_size_bytes, 1_000_000_000)

    def test_local_adapter_accepts_loopback_http(self):
        model = LocalOpenAICompatibleModel()
        self.assertTrue(model.is_local)
        self.assertTrue(model.endpoint.startswith("http://127.0.0.1"))


if __name__ == "__main__":
    unittest.main()
