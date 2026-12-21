"""SSRF protection for the scraper.

The scraper fetches user-supplied URLs from the server, so it must never reach
loopback, private, link-local (cloud metadata), CGNAT/Tailscale, or other
non-public addresses. Every hostname is resolved and every resulting address
must be globally routable. Callers check each redirect hop, not just the first URL.
"""

import ipaddress
import socket
from urllib.parse import urlsplit


class BlockedURLError(ValueError):
    """The URL is not an http(s) URL that resolves only to public addresses."""


def _is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])  # drop IPv6 zone id
    if addr.version == 6 and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


def check_url(url: str) -> None:
    """Raise BlockedURLError unless `url` is safe for the server to fetch."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as e:
        raise BlockedURLError(f"Invalid URL: {e}") from None

    if parts.scheme not in ("http", "https"):
        raise BlockedURLError("Only http and https URLs are allowed")
    host = parts.hostname
    if not host:
        raise BlockedURLError("URL has no host")

    try:
        infos = socket.getaddrinfo(host, port or (443 if parts.scheme == "https" else 80),
                                   proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        raise BlockedURLError(f"Could not resolve {host}") from None

    addresses = {info[4][0] for info in infos}
    if not addresses or not all(_is_public(ip) for ip in addresses):
        raise BlockedURLError(f"{host} resolves to a non-public address")
