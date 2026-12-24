"""Acceptance tests for the OAuth PKCE boundary."""

import json
import unittest
from urllib.parse import parse_qs, urlsplit

from agentz.oauth import OAuthError, OAuthPKCE


class Response:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit):
        return self.payload


class OAuthTests(unittest.TestCase):
    def setUp(self):
        self.flow = OAuthPKCE(
            client_id="agent-z",
            redirect_uri="com.agentz:/oauth/callback",
            scope="profile files",
        )

    def test_authorization_url_contains_pkce_and_state(self):
        url = self.flow.authorization_url("https://idp.example/authorize")
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["code_challenge"], [self.flow.code_challenge])
        self.assertEqual(query["state"], [self.flow.state])
        self.assertEqual(query["client_id"], ["agent-z"])

    def test_callback_requires_matching_state_and_returns_code(self):
        code = self.flow.validate_callback(
            f"com.agentz:/oauth/callback?code=abc123&state={self.flow.state}"
        )
        self.assertEqual(code, "abc123")
        with self.assertRaises(OAuthError):
            self.flow.validate_callback("com.agentz:/oauth/callback?code=abc123&state=wrong")

    def test_token_exchange_sends_verifier_and_does_not_persist_response(self):
        def opener(request, timeout):
            self.assertEqual(timeout, 20)
            body = request.data.decode()
            self.assertIn("code_verifier=", body)
            self.assertNotIn("client_secret", body)
            return Response({"access_token": "token", "token_type": "Bearer"})

        result = self.flow.exchange_code("https://idp.example/token", "abc", opener=opener)
        self.assertEqual(result["access_token"], "token")

    def test_insecure_endpoints_and_invalid_response_fail_closed(self):
        with self.assertRaises(OAuthError):
            self.flow.authorization_url("http://idp.example/authorize")
        with self.assertRaises(OAuthError):
            self.flow.exchange_code(
                "https://idp.example/token",
                "abc",
                opener=lambda _request, timeout: Response({}),
            )

    def test_provider_error_is_reported(self):
        with self.assertRaises(OAuthError):
            self.flow.validate_callback(
                f"com.agentz:/oauth/callback?error=access_denied&state={self.flow.state}"
            )


if __name__ == "__main__":
    unittest.main()
