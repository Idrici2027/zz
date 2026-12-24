import unittest

from agentz.bilingual_model import BilingualCodeModel


class BilingualCodeModelTests(unittest.TestCase):
    def setUp(self):
        self.model = BilingualCodeModel()

    def test_only_named_tool_call_is_executable_by_the_mobile_app(self):
        from agentz.runtime import ModelDecision

        self.assertTrue(
            self.model.has_executable_tool_decision(
                ModelDecision("tool_call", tool_name="write_artifact")
            )
        )
        self.assertFalse(
            self.model.has_executable_tool_decision(
                ModelDecision("fail", rationale="no matching safe tool")
            )
        )

    def test_arabic_programming_prompt_is_local_and_programming(self):
        prompt = self.model.analyze("اكتب ملفًا Python اسمه result.py")

        self.assertEqual(prompt.language, "mixed")
        self.assertEqual(prompt.domain, "programming")
        self.assertEqual(prompt.understood.intent.value, "create")

    def test_english_code_block_is_extracted_without_network(self):
        prompt = self.model.analyze("Create a Python file:\n```python\nprint('ok')\n```")

        self.assertEqual(prompt.language, "en")
        self.assertEqual(prompt.domain, "programming")
        self.assertEqual(prompt.code_blocks, ("print('ok')",))

    def test_mixed_prompt_returns_typed_write_decision(self):
        decision = self.model.decide(
            goal="اكتب result.py ثم create the file",
            history=(),
            available_tools=("list_workspace", "write_artifact"),
        )

        self.assertEqual(decision.kind, "tool_call")
        self.assertEqual(decision.tool_name, "write_artifact")
        self.assertEqual(decision.arguments["path"], "result.py")

    def test_unknown_request_fails_closed_with_language_evidence(self):
        decision = self.model.decide(
            goal="ساعدني",
            history=(),
            available_tools=("write_artifact",),
        )

        self.assertEqual(decision.kind, "fail")
        self.assertTrue(any(item.startswith("language=") for item in decision.evidence))

    def test_arabic_file_read_returns_bounded_tool_call(self):
        decision = self.model.decide(
            goal="اقرأ notes.txt",
            history=(),
            available_tools=("read_artifact", "list_workspace"),
        )

        self.assertEqual(decision.kind, "tool_call")
        self.assertEqual(decision.tool_name, "read_artifact")
        self.assertEqual(decision.arguments, {"path": "notes.txt"})

    def test_arabic_web_request_selects_generic_public_url_tool(self):
        url = "https://platform.example.org/article"
        decision = self.model.decide(
            goal=f"افتح {url}",
            history=(),
            available_tools=("read_url", "read_artifact"),
        )

        self.assertEqual(decision.kind, "tool_call")
        self.assertEqual(decision.tool_name, "read_url")
        self.assertEqual(decision.arguments, {"url": url})


if __name__ == "__main__":
    unittest.main()
