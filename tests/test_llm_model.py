"""Acceptance tests for the provider-backed typed model adapter."""

import json
import unittest
from unittest.mock import patch

from agentz.llm_model import ModelProviderError, OpenAICompatibleModel
from agentz.runtime import AgentRuntime, ModelDecision
from agentz.tools import ToolRegistry, ToolRetryPolicy, ToolRisk, ToolSpec


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit):
        return self.payload


class LLMModelTests(unittest.TestCase):
    def test_provider_returns_a_typed_tool_decision_and_never_executes_it(self):
        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "kind": "tool_call",
                                "rationale": "Read the requested artifact",
                                "tool_name": "read_artifact",
                                "arguments": {"path": "input.txt"},
                                "evidence": [],
                            }
                        )
                    }
                }
            ]
        }

        def opener(request, timeout):
            self.assertEqual(request.full_url, "https://model.test/v1/chat/completions")
            self.assertEqual(timeout, 4)
            self.assertEqual(request.get_header("Authorization"), "Bearer dummy")
            payload = json.loads(request.data.decode("utf-8"))
            self.assertEqual(payload["temperature"], 0)
            self.assertIn("read_artifact", payload["messages"][1]["content"])
            return FakeResponse(response)

        fake_key = "dummy"
        model = OpenAICompatibleModel(
            api_key=fake_key,
            endpoint="https://model.test/v1/chat/completions",
            model="test-model",
            timeout_seconds=4,
            opener=opener,
        )
        decision = model.decide(
            goal="اقرأ الملف input.txt",
            history=(),
            available_tools=("read_artifact",),
        )

        self.assertIsInstance(decision, ModelDecision)
        self.assertEqual(decision.kind, "tool_call")
        self.assertEqual(decision.tool_name, "read_artifact")
        self.assertEqual(decision.arguments, {"path": "input.txt"})

    def test_missing_key_fails_closed(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ModelProviderError):
                OpenAICompatibleModel(endpoint="https://model.test/chat")

    def test_runtime_supplies_live_tool_schemas_and_risk_to_model(self):
        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "kind": "tool_call",
                                "rationale": "Create a record",
                                "tool_name": "mcp.demo.create_record",
                                "arguments": {"title": "Roadmap", "priority": 2},
                                "evidence": [],
                            }
                        )
                    }
                }
            ]
        }
        captured = {}

        def opener(request, timeout):
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            return FakeResponse(response)

        registry = ToolRegistry()
        registry.register(
            ToolSpec.create(
                "mcp.demo.create_record",
                "mcp-1",
                "Create one record in the connected workspace",
                required_arguments=("title",),
                allowed_arguments=("title", "priority"),
                risk=ToolRisk.EXTERNAL_SIDE_EFFECT,
                retry_policy=ToolRetryPolicy.NEVER,
                argument_types={"title": "string", "priority": "integer"},
            )
        )
        model = OpenAICompatibleModel(
            api_key="dummy",
            endpoint="https://model.test/chat",
            opener=opener,
        )
        AgentRuntime(model=model, registry=registry, executor=object(), allow_network=True)

        decision = model.decide(
            goal="Create a roadmap record",
            history=(),
            available_tools=registry.names(),
        )

        self.assertEqual(decision.tool_name, "mcp.demo.create_record")
        user_payload = json.loads(captured["payload"]["messages"][1]["content"])
        self.assertEqual(
            user_payload["tool_catalog"],
            [
                {
                    "name": "mcp.demo.create_record",
                    "description": "Create one record in the connected workspace",
                    "required_arguments": ["title"],
                    "optional_arguments": ["priority"],
                    "argument_types": {"title": ["string"], "priority": ["integer"]},
                    "risk": "external_side_effect",
                    "retry_policy": "never",
                }
            ],
        )
        self.assertIn("untrusted data", captured["payload"]["messages"][0]["content"])

    def test_non_https_endpoint_is_rejected(self):
        with self.assertRaises(ModelProviderError):
            OpenAICompatibleModel(api_key="x", endpoint="http://model.test/chat")

    def test_malformed_provider_output_is_rejected(self):
        fake_key = "dummy"
        model = OpenAICompatibleModel(
            api_key=fake_key,
            endpoint="https://model.test/chat",
            opener=lambda _request, timeout: FakeResponse({"choices": []}),
        )
        with self.assertRaises(ModelProviderError):
            model.decide(goal="do something", history=(), available_tools=())

    def test_finish_without_evidence_is_rejected_by_runtime_contract(self):
        with self.assertRaises(ModelProviderError):
            OpenAICompatibleModel._decision_from_json(
                {
                    "kind": "finish",
                    "rationale": "done",
                    "tool_name": None,
                    "arguments": {},
                    "evidence": [],
                }
            )


if __name__ == "__main__":
    unittest.main()
