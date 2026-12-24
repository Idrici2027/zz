"""Safety policy for bounded browser and HTTP adapters.

This module does not bypass CAPTCHAs, authentication, robots rules, or site
controls. It only validates manually supplied destinations before a trusted
adapter performs a request.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class BrowserPolicyError(ValueError):
    """Raised when a navigation target violates the network safety policy."""


class BrowserPolicy:
    """Validate public HTTPS navigation with an optional host allowlist."""

    def __init__(self, *, allowed_hosts: tuple[str, ...] = ()) -> None:
        normalized = tuple(host.strip().lower().rstrip(".") for host in allowed_hosts)
        if any(not host or ":" in host or "/" in host for host in normalized):
            raise ValueError("allowed_hosts must contain hostnames only")
        self.allowed_hosts = normalized

    def validate(self, url: str) -> str:
        parsed = urlsplit(url.strip())
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):
            raise BrowserPolicyError(
                "browser navigation requires HTTPS without credentials or fragments"
            )
        host = parsed.hostname.rstrip(".").lower()
        if self.allowed_hosts and not any(
            host == allowed or host.endswith("." + allowed) for allowed in self.allowed_hosts
        ):
            raise BrowserPolicyError("browser host is not in the configured allowlist")
        try:
            addresses = {
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            }
        except (OSError, ValueError) as error:
            raise BrowserPolicyError("browser host did not resolve") from error
        if not addresses or any(not address.is_global for address in addresses):
            raise BrowserPolicyError("browser host must resolve only to public IP addresses")
        return url.strip()


__all__ = ["BrowserPolicy", "BrowserPolicyError"]
