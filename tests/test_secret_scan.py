"""Tests for the limited secret-pattern scanner."""

import unittest

from tools.scan_secrets import scan_text


class SecretScannerTests(unittest.TestCase):
    def test_detects_credential_assignment_without_returning_value(self):
        secret = "not-a-real-secret-0001"
        sample = "pass" + 'word = "' + secret + '"'
        findings = scan_text(sample, "sample.cfg")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].rule, "credential-assignment")
        self.assertNotIn(secret, repr(findings))

    def test_detects_synthetic_cloud_token(self):
        token = "AK" + "IA" + "0" * 16
        findings = scan_text("key=" + token, "sample.txt")
        self.assertEqual([item.rule for item in findings], ["aws-access-key-id"])
        self.assertNotIn(token, repr(findings))

    def test_ignores_obvious_placeholder_assignment(self):
        findings = scan_text('API_KEY = "YOUR_API_KEY"', "example.py")
        self.assertEqual(findings, [])

    def test_reports_line_number_and_relative_path(self):
        header = "-----BEGIN " + "PRIVATE KEY-----"
        sample = "safe = True\n" + header
        finding = scan_text(sample, "config/sample.pem.txt")[0]
        self.assertEqual(
            (finding.path, finding.line, finding.rule),
            ("config/sample.pem.txt", 2, "private-key-header"),
        )


if __name__ == "__main__":
    unittest.main()
