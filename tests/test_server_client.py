import io
import json
import unittest
from urllib.error import HTTPError

from agentz.server_client import IdriciServer, ServerError


class ServerClientTests(unittest.TestCase):
    def test_request_matches_the_backend_contract(self):
        seen = []

        def opener(request, **_options):
            seen.append(request)
            return io.BytesIO(json.dumps({"reply": "أهلاً"}).encode("utf-8"))

        server = IdriciServer("https://example.test/chat", "k", opener)
        self.assertEqual(server.send("مرحبا"), "أهلاً")
        server.send("ثانية")
        self.assertEqual(seen[0].get_method(), "POST")
        self.assertEqual(seen[0].get_header("X-api-key"), "k")
        self.assertEqual(len(json.loads(seen[1].data)["history"]), 2)

    def test_rejected_key_has_a_clear_message(self):
        def opener(request, **_options):
            raise HTTPError(request.full_url, 401, "Unauthorized", {}, None)

        with self.assertRaisesRegex(ServerError, "401"):
            IdriciServer("https://example.test/chat", "", opener).send("x")
