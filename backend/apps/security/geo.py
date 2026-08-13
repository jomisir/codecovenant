"""
IP to country resolution.

Deliberately pluggable and deliberately honest about its accuracy. The default
StaticRangeGeoResolver carries the large national allocations for Ethiopia and a
handful of neighbours so the "is this session coming from inside Ethiopia?"
question is answerable offline, with no third-party lookup and therefore no
personal data leaving the deployment.

It is approximate. For production accuracy, point GEO_RESOLVER at a MaxMind or
IP2Location-backed implementation of the same two-method interface. Nothing in
the codebase depends on the resolver being exact — country is recorded on audit
entries as context and is never itself an access-control decision.
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache

from django.conf import settings
from django.utils.module_loading import import_string

# Major allocations, approximate. Country code -> CIDR list.
NATIONAL_RANGES: dict[str, tuple[str, ...]] = {
    "ET": (
        "196.188.0.0/16",   # Ethio Telecom
        "196.189.0.0/16",
        "197.156.64.0/18",
        "213.55.64.0/18",
        "5.42.196.0/22",
        "102.218.48.0/22",
        "154.68.0.0/16",
        "160.19.152.0/22",
        "196.196.216.0/22",
    ),
    "KE": ("41.90.0.0/16", "197.232.0.0/14", "105.160.0.0/12"),
    "DJ": ("41.189.128.0/18", "197.241.0.0/16"),
    "SO": ("41.78.72.0/22", "154.72.0.0/16"),
    "ER": ("196.200.96.0/20",),
    "SD": ("41.95.0.0/16", "197.253.0.0/16"),
}

PRIVATE_COUNTRY = "ZZ"  # loopback / RFC1918 / link-local


class BaseGeoResolver:
    def country(self, ip: str | None) -> str:
        raise NotImplementedError

    def is_domestic(self, ip: str | None) -> bool:
        return self.country(ip) == "ET"


class NullGeoResolver(BaseGeoResolver):
    """Resolves nothing. Use when country context must not be recorded at all."""

    def country(self, ip: str | None) -> str:
        return ""


class StaticRangeGeoResolver(BaseGeoResolver):
    """Matches against the national allocations above. No network calls."""

    def __init__(self) -> None:
        self._networks: list[tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, str]] = []
        for code, cidrs in NATIONAL_RANGES.items():
            for cidr in cidrs:
                self._networks.append((ipaddress.ip_network(cidr), code))

    def country(self, ip: str | None) -> str:
        if not ip:
            return ""
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return ""
        if addr.is_private or addr.is_loopback or addr.is_link_local:
            return PRIVATE_COUNTRY
        for network, code in self._networks:
            if addr.version == network.version and addr in network:
                return code
        return ""


@lru_cache(maxsize=1)
def get_resolver() -> BaseGeoResolver:
    path = getattr(settings, "GEO_RESOLVER", "apps.security.geo.StaticRangeGeoResolver")
    try:
        return import_string(path)()
    except ImportError:
        return StaticRangeGeoResolver()


def country_for(ip: str | None) -> str:
    return get_resolver().country(ip)
