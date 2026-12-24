import json
import unittest
from unittest.mock import patch

from agentz.mcp_client import MCPClient, MCPClientError, PROTOCOL_VERSION


PUBLIC_DNS = [(None, None, None, None, ("93.184.216.34", 443))]


class FakeResponse:
    def __init__(self, body, content_type="application/json"):
        self.body = body
        self.headers = {"Content-Type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        return self.body[:size]


class FakeOpener:
    def __init__(self, bodies):
        self.bodies = list(bodies)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        body, content_type = self.bodies.pop(0)
        return FakeResponse(body, content_type)


def rpc_result(request_id, result):
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}).encode()


class MCPClientTests(unittest.TestCase):
    def make_client(self, bodies, **client_options):
        opener = FakeOpener(bodies)
        with patch("agentz.mcp_client.socket.getaddrinfo", return_value=PUBLIC_DNS):
            with patch("agentz.mcp_client.build_opener", return_value=opener):
                client = MCPClient("https://mcp.example.org/mcp", **client_options)
        return client, opener

    def test_rejects_plain_http_and_credentials_before_network_use(self):
        with self.assertRaises(MCPClientError):
            MCPClient("http://mcp.example.org/mcp")
        with self.assertRaises(MCPClientError):
            MCPClient("https://user:pass@mcp.example.org/mcp")

    def test_constructor_and_disabled_operations_do_not_resolve_dns_or_open_http(self):
        opener = FakeOpener([])
        with patch("agentz.mcp_client.socket.getaddrinfo") as resolver:
            with patch("agentz.mcp_client.build_opener", return_value=opener):
                client = MCPClient("https://mcp.example.org/mcp")
            with self.assertRaisesRegex(MCPClientError, "network access is disabled"):
                client.list_tools()
            with self.assertRaisesRegex(MCPClientError, "network access is disabled"):
                client.call_tool("status", {}, approved=True)
        resolver.assert_not_called()
        self.assertEqual(opener.requests, [])

    def test_private_dns_is_rejected_only_after_network_is_enabled(self):
        with patch(
            "agentz.mcp_client.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("192.168.1.5", 443))],
        ):
            client = MCPClient("https://mcp.example.org/mcp")
            with self.assertRaises(MCPClientError):
                client.list_tools(allow_network=True)

    def test_listing_tools_uses_required_http_headers_and_metadata(self):
        client, opener = self.make_client(
            [
                (
                    rpc_result(
                        1, {"tools": [{"name": "search", "inputSchema": {"type": "object"}}]}
                    ),
                    "application/json",
                )
            ]
        )

        tools = client.list_tools(allow_network=True)

        self.assertEqual(tools[0]["name"], "search")
        request, timeout = opener.requests[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Accept"), "application/json, text/event-stream")
        self.assertEqual(request.get_header("Mcp-method"), "tools/list")
        self.assertEqual(request.get_header("Mcp-protocol-version"), PROTOCOL_VERSION)
        payload = json.loads(request.data)
        self.assertEqual(
            payload["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"], PROTOCOL_VERSION
        )
        self.assertEqual(timeout, 15.0)

    def test_tool_calls_require_approval_before_any_network_request(self):
        client, opener = self.make_client([])

        with self.assertRaisesRegex(MCPClientError, "approval"):
            client.call_tool("send_message", {"text": "hello"}, allow_network=True)
        self.assertEqual(opener.requests, [])

    def test_approved_tool_call_sends_arguments_and_name_header(self):
        client, opener = self.make_client(
            [
                (
                    rpc_result(1, {"resultType": "complete", "content": [], "isError": False}),
                    "application/json",
                )
            ]
        )

        result = client.call_tool(
            "send_message", {"text": "hello"}, approved=True, allow_network=True
        )

        self.assertFalse(result["isError"])
        request = opener.requests[0][0]
        self.assertEqual(request.get_header("Mcp-name"), "send_message")
        self.assertEqual(json.loads(request.data)["params"]["arguments"], {"text": "hello"})

    def test_runtime_auth_header_is_forwarded_to_the_remote_server(self):
        client, opener = self.make_client(
            [
                (
                    rpc_result(1, {"resultType": "complete", "content": [], "isError": False}),
                    "application/json",
                )
            ],
            headers={"Authorization": "Bearer runtime-secret"},
        )

        client.call_tool("status", {}, approved=True, allow_network=True)

        self.assertEqual(opener.requests[0][0].get_header("Authorization"), "Bearer runtime-secret")

    def test_custom_headers_cannot_override_protocol_or_inject_newlines(self):
        invalid_headers = (
            {"MCP-Protocol-Version": "old"},
            {"Content-Type": "text/plain"},
            {"Authorization": "Bearer good\r\nHost: internal"},
            [],
        )
        for headers in invalid_headers:
            with self.subTest(headers=headers):
                with patch("agentz.mcp_client.socket.getaddrinfo", return_value=PUBLIC_DNS):
                    with self.assertRaises(MCPClientError):
                        MCPClient("https://mcp.example.org/mcp", headers=headers)

    def test_tool_list_follows_cursor_and_rejects_duplicate_tool_names(self):
        pages = [
            {"tools": [{"name": "a", "inputSchema": {"type": "object"}}], "nextCursor": "next"},
            {"tools": [{"name": "b", "inputSchema": {"type": "object"}}]},
        ]
        client, opener = self.make_client(
            [(rpc_result(index, page), "application/json") for index, page in enumerate(pages, 1)]
        )

        self.assertEqual(
            [tool["name"] for tool in client.list_tools(allow_network=True)], ["a", "b"]
        )
        self.assertEqual(json.loads(opener.requests[1][0].data)["params"]["cursor"], "next")

        duplicate, _ = self.make_client(
            [
                (
                    rpc_result(
                        1,
                        {
                            "tools": [
                                {"name": "a", "inputSchema": {}},
                                {"name": "a", "inputSchema": {}},
                            ]
                        },
                    ),
                    "application/json",
                )
            ]
        )
        with self.assertRaises(MCPClientError):
            duplicate.list_tools(allow_network=True)

    def test_streamable_http_sse_response_is_supported(self):
        event = rpc_result(1, {"tools": []}).decode()
        sse_body = f"event: message\ndata: {event}\n\n".encode()
        client, _ = self.make_client([(sse_body, "text/event-stream; charset=utf-8")])

        self.assertEqual(client.list_tools(allow_network=True), ())

    def test_response_size_limit_is_enforced(self):
        client, _ = self.make_client([(b"x" * 20, "application/json")])
        client.max_response_bytes = 10

        with self.assertRaises(MCPClientError):
            client.list_tools(allow_network=True)


if __name__ == "__main__":
    unittest.main()
