"""Literal host allowlist for outbound provider and video URLs.

Entries are matched against the host written in the URL. Nothing is resolved,
so the check is DNS-free and unaffected by fake-ip or a TUN resolver. A missing
[network] section blocks every outbound URL on purpose.
"""

import ipaddress
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .config import load_config
from .logging_config import get_logger

log = get_logger("netguard")


class AllowlistError(ValueError):
    pass


def _split_entry(entry, key: str) -> tuple[str, int | None]:
    if not isinstance(entry, str):
        raise AllowlistError(f"{key} entries must be strings")
    value = entry.strip().lower()
    if not value:
        raise AllowlistError(f"{key} contains an empty entry")
    if any(mark in value for mark in ("/", "?", "#", "@", "*", " ")) or "://" in value:
        raise AllowlistError(f"{key} entry {entry!r} must be a bare host or ip:port")
    try:
        parsed = urlsplit("//" + value)
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise AllowlistError(f"{key} entry {entry!r} is invalid: {exc}") from exc
    if not host:
        raise AllowlistError(f"{key} entry {entry!r} has no host")
    if "%" in host:
        raise AllowlistError(f"{key} entry {entry!r} must not contain a zone id")
    host = host.rstrip(".")
    if not host:
        raise AllowlistError(f"{key} entry {entry!r} has no host")
    return host, port


@dataclass(frozen=True)
class HostSet:
    """Precomputed allowlist. Small by design; matching is a short linear scan."""

    names: frozenset[str]
    suffixes: tuple[str, ...]
    domain_ports: tuple[tuple[str, int], ...]
    ip_ports: frozenset[tuple[str, int]]

    @classmethod
    def empty(cls) -> "HostSet":
        return cls(frozenset(), (), (), frozenset())

    @classmethod
    def from_entries(cls, entries, key: str) -> "HostSet":
        if entries is None:
            return cls.empty()
        if not isinstance(entries, list):
            raise AllowlistError(f"{key} must be a list")
        names: set[str] = set()
        domain_ports: list[tuple[str, int]] = []
        ip_ports: set[tuple[str, int]] = set()
        for entry in entries:
            host, port = _split_entry(entry, key)
            try:
                ip = ipaddress.ip_address(host)
            except ValueError:
                if port is None:
                    names.add(host)
                else:
                    domain_ports.append((host, port))
            else:
                if port is None:
                    raise AllowlistError(f"{key} entry {entry!r} must include a port for an IP address")
                ip_ports.add((ip.compressed, port))
        return cls(frozenset(names), tuple(names), tuple(domain_ports), frozenset(ip_ports))

    def allows(self, host: str, port: int) -> bool:
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            return (ip.compressed, port) in self.ip_ports
        if host in self.names:
            return True
        for name in self.suffixes:
            if host.endswith("." + name):
                return True
        for name, entry_port in self.domain_ports:
            if entry_port == port and (host == name or host.endswith("." + name)):
                return True
        return False


def _target(url: str) -> tuple[str, int]:
    if not isinstance(url, str):
        raise AllowlistError("URL must be a string")
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise AllowlistError("only http(s) URLs are allowed")
    if parsed.username is not None or parsed.password is not None:
        raise AllowlistError("URLs with credentials are not allowed")
    host = parsed.hostname
    if not host:
        raise AllowlistError("URL has no host")
    if "%" in host:
        raise AllowlistError("invalid host")
    host = host.lower().rstrip(".")
    try:
        port = parsed.port
    except ValueError as exc:
        raise AllowlistError("invalid port") from exc
    if port is None:
        port = 443 if scheme == "https" else 80
    return host, port


def _host(url: str) -> str | None:
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class Policy:
    provider: HostSet
    video: HostSet

    @classmethod
    def empty(cls) -> "Policy":
        return cls(HostSet.empty(), HostSet.empty())

    def allows_provider(self, url: str) -> bool:
        try:
            host, port = _target(url)
        except AllowlistError:
            return False
        return self.provider.allows(host, port)

    def allows_video(self, url: str) -> bool:
        try:
            host, port = _target(url)
        except AllowlistError:
            return False
        return self.video.allows(host, port)

    def require_provider(self, url: str) -> None:
        if not self.allows_provider(url):
            raise AllowlistError(f"provider host is not allowed: {_host(url) or url}")

    def require_provider_write(self, url: str, *, allow_private: bool) -> None:
        host, port = _target(url)
        if _is_ip(host) and not allow_private:
            raise AllowlistError("IP endpoints require an admin account")
        if not self.provider.allows(host, port):
            raise AllowlistError(f"provider host is not allowed: {host}")

    def require_video(self, url: str) -> None:
        if not self.allows_video(url):
            raise AllowlistError(f"video host is not allowed: {_host(url) or url}")


def policy_from_config(config: dict) -> Policy:
    section = config.get("network")
    if section is None:
        log.warning("config has no [network] section; blocking all provider and video URLs")
        return Policy.empty()
    if not isinstance(section, dict):
        raise AllowlistError("config [network] must be a table")
    return Policy(
        provider=HostSet.from_entries(section.get("provider_hosts"), "network.provider_hosts"),
        video=HostSet.from_entries(section.get("video_hosts"), "network.video_hosts"),
    )


def load_policy(root: str | Path) -> Policy:
    path = Path(root) / "config" / "config.toml"
    return policy_from_config(load_config(path) if path.exists() else {})


def policy_for(provider=(), video=()) -> Policy:
    """Build a policy directly, for tests and callers without a config file."""
    return Policy(
        provider=HostSet.from_entries(list(provider), "provider_hosts"),
        video=HostSet.from_entries(list(video), "video_hosts"),
    )
