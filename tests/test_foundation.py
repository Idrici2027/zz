"""Foundation checks requiring only the Python standard library."""

import ast
import configparser
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AndroidPackagingPolicyTests(unittest.TestCase):
    def test_android_81_minimum_api_and_sdl2_compile_api_are_explicit(self):
        config = configparser.ConfigParser()
        config.read(ROOT / "buildozer.spec", encoding="utf-8")
        self.assertEqual(config.get("app", "android.api"), "31")
        self.assertEqual(config.get("app", "android.minapi"), "27")

    def test_only_internet_permission_is_requested_for_future_mcp_connection(self):
        config = configparser.ConfigParser()
        config.read(ROOT / "buildozer.spec", encoding="utf-8")
        permissions = config.get("app", "android.permissions").split(",")
        self.assertEqual(permissions, ["INTERNET"])

    def test_runtime_requirements_are_pinned_and_limited_to_python_ui(self):
        config = configparser.ConfigParser()
        config.read(ROOT / "buildozer.spec", encoding="utf-8")
        self.assertEqual(
            config.get("app", "requirements"),
            "python3==3.12.3,hostpython3==3.12.3,kivy==2.3.1,pyjnius,android,openssl,certifi",
        )

    def test_all_authored_application_modules_parse_as_python(self):
        sources = [ROOT / "main.py", *sorted((ROOT / "agentz").glob("*.py"))]
        self.assertGreaterEqual(len(sources), 1)
        for source in sources:
            with self.subTest(source=source.relative_to(ROOT)):
                ast.parse(source.read_text(encoding="utf-8"), filename=str(source))

    def test_app_discloses_missing_agent_engine(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("IdriciServer", source)
        self.assertIn("BilingualCodeModel", source)
        self.assertIn("AgentController", source)
        self.assertIn("send.bind(on_press=self._submit)", source)
        self.assertIn("self.transcript", source)
        self.assertIn("_render_report", source)
        self.assertIn("clear.bind(on_press=self._clear_chat)", source)


if __name__ == "__main__":
    unittest.main()
