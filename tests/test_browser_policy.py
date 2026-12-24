"""Acceptance tests for the browser destination policy."""

import socket
import unittest
from unittest.mock import patch

from agentz.browser_policy import BrowserPolicy, BrowserPolicyError


class BrowserPolicyTests(unittest.TestCase):
    @patch("agentz.browser_policy.socket.getaddrinfo")
    def test_accepts_public_https_host_in_allowlist(self, resolver):
        resolver.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        policy = BrowserPolicy(allowed_hosts=("example.com",))
        self.assertEqual(
            policy.validate("https://www.example.com/page"),
            "https://www.example.com/page",
        )

    @patch("agentz.browser_policy.socket.getaddrinfo")
    def test_accepts_any_public_https_host_without_a_fixed_allowlist(self, resolver):
        resolver.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]

        url = "https://platform-not-hardcoded.example/resource"
        self.assertEqual(BrowserPolicy().validate(url), url)

    @patch("agentz.browser_policy.socket.getaddrinfo")
    def test_rejects_private_resolution(self, resolver):
        resolver.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with self.assertRaises(BrowserPolicyError):
            BrowserPolicy().validate("https://example.com")

    def test_rejects_insecure_credentials_fragments_and_unapproved_host(self):
        policy = BrowserPolicy(allowed_hosts=("example.com",))
        for url in (
            "http://example.com",
            "https://user:pass@example.com",
            "https://example.com/#secret",
            "https://evil.example.net",
        ):
            with self.subTest(url=url), self.assertRaises(BrowserPolicyError):
                policy.validate(url)

    def test_rejects_malformed_allowlist(self):
        with self.assertRaises(ValueError):
            BrowserPolicy(allowed_hosts=("https://example.com",))


if __name__ == "__main__":
    unittest.main()
