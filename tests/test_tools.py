"""Acceptance tests for tool registration and authorization gates."""

import unittest

from agentz.tools import ToolError, ToolRegistry, ToolRisk, ToolSpec


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()
        self.registry.register(
            ToolSpec.create(
                "read_file",
                "1.0",
                "Read a file inside the approved workspace",
                required_arguments=("path",),
                allowed_arguments=("path",),
            )
        )
        self.registry.register(
            ToolSpec.create(
                "send_message",
                "1.0",
                "Send an external message",
                required_arguments=("recipient", "body"),
                allowed_arguments=("recipient", "body"),
                risk=ToolRisk.EXTERNAL_SIDE_EFFECT,
            )
        )

    def test_registered_tools_are_versioned_and_listed(self):
        self.assertEqual(self.registry.names(), ("read_file", "send_message"))
        self.assertEqual(self.registry.get("read_file").version, "1.0")

    def test_safe_call_validates_and_returns_intent_without_execution(self):
        call = self.registry.validate_call("read_file", {"path": "notes.txt"})
        self.assertEqual(call.tool_name, "read_file")
        self.assertEqual(call.arguments, {"path": "notes.txt"})
        self.assertFalse(call.requires_approval)

    def test_network_tool_is_hidden_and_denied_until_explicitly_enabled(self):
        self.registry.register(
            ToolSpec.create(
                "read_url",
                "1.0",
                "Read a public page",
                required_arguments=("url",),
                allowed_arguments=("url",),
                network_access=True,
            )
        )

        self.assertNotIn("read_url", self.registry.available_names())
        self.assertIn("read_url", self.registry.available_names(allow_network=True))
        with self.assertRaisesRegex(ToolError, "network access is disabled"):
            self.registry.validate_call("read_url", {"url": "https://example.org"})

        call = self.registry.validate_call(
            "read_url", {"url": "https://example.org"}, allow_network=True
        )
        self.assertTrue(call.network_access)

    def test_network_access_declaration_must_be_boolean(self):
        with self.assertRaisesRegex(ToolError, "must be a boolean"):
            ToolSpec.create("network", "1", "Network tool", network_access="yes")

    def test_sensitive_call_requires_explicit_approval(self):
        with self.assertRaisesRegex(ToolError, "approval required"):
            self.registry.validate_call("send_message", {"recipient": "user", "body": "hello"})
        call = self.registry.validate_call(
            "send_message", {"recipient": "user", "body": "hello"}, approved=True
        )
        self.assertTrue(call.requires_approval)

    def test_arguments_are_closed_over_declared_schema(self):
        with self.assertRaisesRegex(ToolError, "required argument"):
            self.registry.validate_call("send_message", {"recipient": "user"}, approved=True)
        with self.assertRaisesRegex(ToolError, "unknown argument"):
            self.registry.validate_call("read_file", {"path": "x", "mode": "r"})

    def test_registry_rejects_duplicates_and_unknown_tools(self):
        with self.assertRaisesRegex(ToolError, "already registered"):
            self.registry.register(ToolSpec.create("read_file", "2.0", "Another declaration"))
        with self.assertRaisesRegex(ToolError, "unknown tool"):
            self.registry.validate_call("missing", {})

    def test_argument_types_validate_integer_and_boolean_without_python_subtype_leak(self):
        self.registry.register(
            ToolSpec.create(
                "typed",
                "1.0",
                "Validate JSON primitive types",
                required_arguments=("count", "enabled"),
                allowed_arguments=("count", "enabled"),
                argument_types={"count": "integer", "enabled": "boolean"},
            )
        )

        call = self.registry.validate_call("typed", {"count": 3, "enabled": False})
        self.assertEqual(call.arguments, {"count": 3, "enabled": False})
        with self.assertRaisesRegex(ToolError, "wrong type: count"):
            self.registry.validate_call("typed", {"count": True, "enabled": False})
        with self.assertRaisesRegex(ToolError, "wrong type: enabled"):
            self.registry.validate_call("typed", {"count": 3, "enabled": 0})

    def test_argument_types_must_describe_declared_arguments(self):
        with self.assertRaisesRegex(ToolError, "type declaration"):
            ToolSpec.create(
                "typed",
                "1.0",
                "Validate a declaration",
                allowed_arguments=("value",),
                argument_types={"missing": "string"},
            )

    def test_specs_reject_invalid_contracts(self):
        with self.assertRaises(ToolError):
            ToolSpec.create("tool", "1", "desc", required_arguments=("x",), allowed_arguments=())
        with self.assertRaises(ToolError):
            ToolSpec.create("tool", "1", "desc", allowed_arguments=("x", "x"))


if __name__ == "__main__":
    unittest.main()
