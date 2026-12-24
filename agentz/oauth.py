"""Dependency-free OAuth 2.0 Authorization Code + PKCE primitives.

This module creates authorization requests and exchanges a one-time code. It
never persists client secrets or access tokens; callers must hand token storage
to a platform vault such as Android Keystore-backed storage.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, urlopen


class OAuthError(RuntimeError):
    """Raised when an OAuth request or response violates the contract."""


class OAuthPKCE:
    """Create and validate one authorization-code flow without persistence."""

    def __init__(self, *, client_id: str, redirect_uri: str, scope: str) -> None:
        if not client_id.strip() or not scope.strip():
            raise ValueError("client_id and scope are required")
        parsed = urlsplit(redirect_uri)
        custom_scheme = parsed.scheme.startswith(("com.", "org.", "app.")) and bool(parsed.path)
        https_uri = parsed.scheme == "https" and bool(parsed.netloc)
        if not (custom_scheme or https_uri):
            raise OAuthError("redirect_uri must use HTTPS or an app URI with a host")
        self.client_id = client_id.strip()
        self.redirect_uri = redirect_uri
        self.scope = scope.strip()
        self.state = secrets.token_urlsafe(32)
        self.code_verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(self.code_verifier.encode("ascii")).digest()
        self.code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

    def authorization_url(self, authorization_endpoint: str) -> str:
        _validate_https_endpoint(authorization_endpoint)
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "scope": self.scope,
                "state": self.state,
                "code_challenge": self.code_challenge,
                "code_challenge_method": "S256",
            }
        )
        separator = "&" if "?" in authorization_endpoint else "?"
        return f"{authorization_endpoint}{separator}{query}"

    def validate_callback(self, callback_url: str) -> str:
        parsed = urlsplit(callback_url)
        values = parse_qs(parsed.query, keep_blank_values=True)
        returned_state = values.get("state", [""])[0]
        if not secrets.compare_digest(returned_state, self.state):
            raise OAuthError("OAuth state validation failed")
        if values.get("error", [""])[0]:
            detail = values.get("error_description", values["error"])[0]
            raise OAuthError(f"OAuth authorization failed: {detail}")
        code = values.get("code", [""])[0]
        if not code:
            raise OAuthError("OAuth callback did not contain an authorization code")
        return code

    def exchange_code(self, token_endpoint: str, code: str, *, opener=urlopen) -> dict[str, object]:
        _validate_https_endpoint(token_endpoint)
        if not code.strip():
            raise ValueError("authorization code must not be empty")
        body = urlencode(
            {
                "grant_type": "authorization_code",
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "code": code,
                "code_verifier": self.code_verifier,
            }
        ).encode("ascii")
        request = Request(
            token_endpoint,
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with opener(request, timeout=20) as response:
                raw = response.read(256_000)
        except HTTPError as error:
            raise OAuthError(f"OAuth token exchange failed with HTTP {error.code}") from error
        except (URLError, OSError, TimeoutError) as error:
            raise OAuthError(f"OAuth token exchange failed: {error}") from error
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise OAuthError("OAuth token endpoint returned invalid JSON") from error
        if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str):
            raise OAuthError("OAuth token response has no access_token")
        return payload


def _validate_https_endpoint(endpoint: str) -> None:
    parsed = urlsplit(endpoint.strip())
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise OAuthError("OAuth endpoints must be HTTPS URLs without embedded credentials")


__all__ = ["OAuthError", "OAuthPKCE"]
