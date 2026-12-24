import json
import unittest

from agentz.llm_model import OpenAICompatibleModel
from agentz.mcp_bridge import MCPBridgeError, MCPToolBridge, MCPToolRouter
from agentz.runtime import AgentRuntime, AgentRuntimeError, ModelDecision, ToolObservation
from agentz.tools import ToolCall, ToolRegistry, ToolRetryPolicy, ToolRisk, ToolSpec


class FakeMCPClient:
    def __init__(self, tools=None, result=None):
        self.tools = tools or [
            {
                "name": "create_record",
                "description": "Create a remote record",
                "inputSchema": {
                    "type": "object",
                    "properties": {"title": {"type": "string"}},
                    "required": ["title"],
                },
            }
        ]
        self.result = result or {"isError": False, "content": [{"text": "created"}]}
        self.calls = []
        self.list_calls = 0
        self.network_flags = []

    def list_tools(self, *, allow_network=False):
        self.list_calls += 1
        self.network_flags.append(allow_network)
        return tuple(self.tools)

    def call_tool(self, name, arguments, *, approved=False, allow_network=False):
        self.network_flags.append(allow_network)
        self.calls.append((name, arguments, approved))
        return self.result


class FakeProviderResponse:
    def __init__(self, decision):
        self.payload = json.dumps(
            {"choices": [{"message": {"content": json.dumps(decision)}}]}
        ).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit):
        return self.payload


class ScriptedModel:
    is_local = True

    def __init__(self, decisions):
        self.decisions = iter(decisions)

    def decide(self, *, goal, history, available_tools):
        del goal, history
        self.available_tools = available_tools
        return next(self.decisions)


class MCPBridgeTests(unittest.TestCase):
    def test_registers_namespaced_tools_as_external_never_retry(self):
        client = FakeMCPClient()
        registry = ToolRegistry()
        bridge = MCPToolBridge(client, namespace="workspace-1")

        names = bridge.register_tools(registry, allow_network=True)
        spec = registry.get("mcp.workspace-1.create_record")

        self.assertEqual(names, ("mcp.workspace-1.create_record",))
        self.assertEqual(spec.risk, ToolRisk.EXTERNAL_SIDE_EFFECT)
        self.assertEqual(spec.retry_policy, ToolRetryPolicy.NEVER)
        self.assertEqual(spec.required_arguments, ("title",))
        self.assertEqual(spec.argument_types, (("title", ("string",)),))
        self.assertIsNone(spec.verification_contract)
        self.assertTrue(spec.network_access)

    def test_mcp_discovery_does_not_touch_client_when_network_is_disabled(self):
        client = FakeMCPClient()
        bridge = MCPToolBridge(client, namespace="closed")

        with self.assertRaisesRegex(MCPBridgeError, "network access is disabled"):
            bridge.register_tools(ToolRegistry())

        self.assertEqual(client.list_calls, 0)

    def test_remote_call_without_approved_tool_call_never_reaches_client(self):
        client = FakeMCPClient()
        bridge = MCPToolBridge(client, namespace="demo")
        registry = ToolRegistry()
        bridge.register_tools(registry, allow_network=True)
        call = ToolCall(
            "mcp.demo.create_record",
            "mcp-1",
            {"title": "record"},
            True,
            ToolRetryPolicy.NEVER,
        )

        observation = bridge.execute(call, allow_network=True)
        forged_approved_call = ToolCall(
            "mcp.demo.create_record",
            "mcp-1",
            {"title": "forged"},
            True,
            ToolRetryPolicy.NEVER,
            approved=True,
            network_access=True,
        )
        closed_observation = bridge.execute(forged_approved_call)

        self.assertFalse(observation.ok)
        self.assertFalse(closed_observation.ok)
        self.assertIn("network access is disabled", closed_observation.summary)
        self.assertEqual(client.calls, [])

    def test_schema_arguments_are_checked_before_dispatch(self):
        client = FakeMCPClient()
        bridge = MCPToolBridge(client, namespace="demo")
        registry = ToolRegistry()
        bridge.register_tools(registry, allow_network=True)
        approved = registry.validate_call(
            "mcp.demo.create_record",
            {"title": "record"},
            approved=True,
            allow_network=True,
        )
        wrong_type = ToolCall(
            approved.tool_name,
            approved.tool_version,
            {"title": 42},
            approved.requires_approval,
            approved.retry_policy,
            approved=True,
            network_access=True,
        )

        with self.assertRaises(MCPBridgeError):
            bridge.execute(wrong_type, allow_network=True)
        self.assertEqual(client.calls, [])

    def test_runtime_approval_dispatches_namespaced_tool_and_returns_observed_evidence(self):
        client = FakeMCPClient()
        registry = ToolRegistry()
        bridge = MCPToolBridge(client, namespace="remote")
        bridge.register_tools(registry, allow_network=True)
        decisions = [
            ModelDecision(
                "tool_call",
                tool_name="mcp.remote.create_record",
                arguments={"title": "approved"},
            ),
            ModelDecision("finish", evidence=("mcp:remote:create_record:response",)),
        ]
        model = ScriptedModel(decisions)
        approvals = []
        runtime = AgentRuntime(
            model=model,
            registry=registry,
            executor=bridge,
            approval=lambda call: approvals.append(call.tool_name) or True,
            allow_network=True,
        )

        report = runtime.run("Create the approved record", task_id="mcp-bridge-e2e")

        self.assertEqual(report["status"], "succeeded")
        self.assertEqual(approvals, ["mcp.remote.create_record"])
        self.assertEqual(client.calls, [("create_record", {"title": "approved"}, True)])
        self.assertIn(True, client.network_flags)
        self.assertIn("mcp.remote.create_record", model.available_tools)
        self.assertTrue(report["history"][1]["observation"]["ok"])
        self.assertEqual(report["evidence"], ["mcp:remote:create_record:response"])

    def test_network_enablement_does_not_bypass_mcp_side_effect_approval(self):
        client = FakeMCPClient()
        registry = ToolRegistry()
        bridge = MCPToolBridge(client, namespace="approval")
        bridge.register_tools(registry, allow_network=True)
        model = ScriptedModel(
            [
                ModelDecision(
                    "tool_call",
                    tool_name="mcp.approval.create_record",
                    arguments={"title": "not yet approved"},
                )
            ]
        )

        report = AgentRuntime(
            model=model,
            registry=registry,
            executor=bridge,
            allow_network=True,
        ).run("Create the record", task_id="mcp-network-approval")

        self.assertEqual(report["status"], "waiting_approval")
        self.assertIn("mcp.approval.create_record", model.available_tools)
        self.assertEqual(client.calls, [])

    def test_model_to_mcp_tool_to_model_cycle_uses_schema_approval_and_observation(self):
        client = FakeMCPClient()
        registry = ToolRegistry()
        bridge = MCPToolBridge(client, namespace="remote")
        bridge.register_tools(registry, allow_network=True)
        model_outputs = [
            {
                "kind": "tool_call",
                "rationale": "Create the requested remote record",
                "tool_name": "mcp.remote.create_record",
                "arguments": {"title": "approved by user"},
                "evidence": [],
            },
            {
                "kind": "finish",
                "rationale": "The MCP server returned a response",
                "tool_name": None,
                "arguments": {},
                "evidence": ["mcp:remote:create_record:response"],
            },
        ]
        prompts = []

        def opener(request, timeout):
            self.assertEqual(timeout, 30.0)
            prompts.append(json.loads(request.data.decode("utf-8")))
            return FakeProviderResponse(model_outputs.pop(0))

        model = OpenAICompatibleModel(
            api_key="dummy",
            endpoint="https://model.test/chat",
            opener=opener,
        )
        approvals = []
        runtime = AgentRuntime(
            model=model,
            registry=registry,
            executor=bridge,
            approval=lambda call: approvals.append(call.tool_name) or True,
            allow_network=True,
        )

        report = runtime.run("Create the record", task_id="mcp-llm-e2e")

        self.assertEqual(report["status"], "succeeded")
        self.assertEqual(approvals, ["mcp.remote.create_record"])
        self.assertEqual(client.calls, [("create_record", {"title": "approved by user"}, True)])
        first_request = json.loads(prompts[0]["messages"][1]["content"])
        self.assertEqual(first_request["tool_catalog"][0]["required_arguments"], ["title"])
        second_request = json.loads(prompts[1]["messages"][1]["content"])
        self.assertTrue(second_request["history"][-1]["observation"]["ok"])
        self.assertEqual(
            second_request["history"][-1]["observation"]["evidence"],
            ["mcp:remote:create_record:response"],
        )

    def test_nonlocal_model_is_rejected_without_network_opt_in(self):
        requests = []
        model = OpenAICompatibleModel(
            api_key="dummy",
            endpoint="https://model.test/chat",
            opener=lambda request, timeout: requests.append((request, timeout)),
        )

        with self.assertRaisesRegex(AgentRuntimeError, "allow_network=True"):
            AgentRuntime(model=model, registry=ToolRegistry(), executor=object())

        self.assertEqual(requests, [])

    def test_rejects_namespace_collisions_before_registering_any_tools(self):
        client = FakeMCPClient(
            tools=[
                {"name": "first", "inputSchema": {"type": "object"}},
                {"name": "occupied", "inputSchema": {"type": "object"}},
            ]
        )
        registry = ToolRegistry()
        registry.register(ToolSpec.create("mcp.demo.occupied", "1", "Existing tool"))
        bridge = MCPToolBridge(client, namespace="demo")

        with self.assertRaises(MCPBridgeError):
            bridge.register_tools(registry, allow_network=True)
        self.assertEqual(registry.names(), ("mcp.demo.occupied",))

    def test_non_mcp_calls_can_be_delegated_to_local_executor(self):
        class LocalExecutor:
            def execute(self, call):
                return ToolObservation(True, call.tool_name, {}, ("local-result",))

        registry = ToolRegistry()
        registry.register(ToolSpec.create("local_read", "1", "Read a local item"))
        bridge = MCPToolBridge(FakeMCPClient(), namespace="demo", fallback=LocalExecutor())
        bridge.register_tools(registry, allow_network=True)
        call = ToolCall("local_read", "1", {}, False)

        observation = bridge.execute(call)

        self.assertTrue(observation.ok)
        self.assertEqual(observation.evidence, ("local-result",))

    def test_fallback_network_gate_uses_registry_not_toolcall_field(self):
        class NetworkFallback:
            def __init__(self):
                self.flags = []

            def execute(self, call, *, allow_network=False):
                self.flags.append(allow_network)
                return ToolObservation(True, call.tool_name, {}, ("network-result",))

        registry = ToolRegistry()
        registry.register(
            ToolSpec.create("local_network", "1", "Network adapter", network_access=True)
        )
        fallback = NetworkFallback()
        bridge = MCPToolBridge(FakeMCPClient(), namespace="fallback", fallback=fallback)
        bridge.register_tools(registry, allow_network=True)
        forged_call = ToolCall("local_network", "1", {}, False, network_access=False)

        closed = bridge.execute(forged_call)
        opened = bridge.execute(forged_call, allow_network=True)

        self.assertFalse(closed.ok)
        self.assertIn("network access is disabled", closed.summary)
        self.assertTrue(opened.ok)
        self.assertEqual(fallback.flags, [True])

    def test_router_connects_multiple_servers_without_tool_name_collisions(self):
        first_client = FakeMCPClient()
        second_client = FakeMCPClient(
            result={"isError": False, "content": [{"text": "second workspace"}]}
        )
        registry = ToolRegistry()
        router = MCPToolRouter(registry)

        first_names = router.register_server(
            first_client, namespace="workspace-a", allow_network=True
        )
        second_names = router.register_server(
            second_client, namespace="workspace-b", allow_network=True
        )
        first_call = registry.validate_call(
            first_names[0], {"title": "alpha"}, approved=True, allow_network=True
        )
        second_call = registry.validate_call(
            second_names[0], {"title": "beta"}, approved=True, allow_network=True
        )
        closed_result = router.execute(first_call)
        self.assertFalse(closed_result.ok)
        self.assertEqual(first_client.calls, [])
        first_result = router.execute(first_call, allow_network=True)
        second_result = router.execute(second_call, allow_network=True)

        self.assertEqual(first_names, ("mcp.workspace-a.create_record",))
        self.assertEqual(second_names, ("mcp.workspace-b.create_record",))
        self.assertEqual(first_client.calls, [("create_record", {"title": "alpha"}, True)])
        self.assertEqual(second_client.calls, [("create_record", {"title": "beta"}, True)])
        self.assertEqual(first_result.evidence, ("mcp:workspace-a:create_record:response",))
        self.assertEqual(second_result.evidence, ("mcp:workspace-b:create_record:response",))

    def test_router_rejects_reusing_server_namespace(self):
        router = MCPToolRouter(ToolRegistry())
        router.register_server(FakeMCPClient(), namespace="workspace", allow_network=True)

        with self.assertRaisesRegex(MCPBridgeError, "namespace already registered"):
            router.register_server(FakeMCPClient(), namespace="workspace", allow_network=True)


if __name__ == "__main__":
    unittest.main()
