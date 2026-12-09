"""Outbound HTTP for connectors: allow-listed hosts, public IPs only, bounded redirects/size/time/rate."""
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx
from django.core.cache import cache

from prthub import launch


class FetchError(Exception):
    pass


def _check_host(url, allowed_hosts):
    u = urlparse(url)
    if u.scheme != "https":
        raise FetchError("Only https sources are allowed.")
    host = (u.hostname or "").lower()
    if host not in {h.lower() for h in allowed_hosts}:
        raise FetchError(f"Host {host} is not a configured source destination.")
    try:
        infos = socket.getaddrinfo(host, u.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise FetchError("DNS resolution failed.") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast:
            raise FetchError("Destination resolves to a non-public address.")
    return host


def _rate_limit(host, per_minute):
    key = f"fetch-rate:{host}"
    try:
        n = cache.incr(key)
    except ValueError:
        cache.set(key, 1, 60)
        n = 1
    if n > per_minute:
        raise FetchError("Source rate limit reached; try again in a minute.")


def fetch_json(url, allowed_hosts, per_minute=None):
    per_minute = per_minute or launch.IMPORT_RATE_PER_HOST_PER_MINUTE
    current = url
    for _ in range(launch.IMPORT_MAX_REDIRECTS + 1):
        host = _check_host(current, allowed_hosts)
        _rate_limit(host, per_minute)
        with httpx.Client(timeout=launch.IMPORT_TIMEOUT_SECONDS, follow_redirects=False,
                          headers={"User-Agent": "PRTHub-importer/1.0", "Accept": "application/json"}) as c:
            with c.stream("GET", current) as r:
                if r.is_redirect:
                    loc = r.headers.get("location")
                    if not loc:
                        raise FetchError("Redirect without location.")
                    current = urljoin(current, loc)
                    continue
                if r.status_code == 404:
                    raise FetchError("Item not found at source.")
                if r.status_code >= 400:
                    raise FetchError(f"Source returned HTTP {r.status_code}.")
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) > launch.IMPORT_MAX_BYTES:
                        raise FetchError("Source response too large.")
                try:
                    import json
                    return json.loads(buf.decode("utf-8"))
                except ValueError as e:
                    raise FetchError("Source did not return JSON.") from e
    raise FetchError("Too many redirects.")
