"""Replace addresses and outside host names before a report leaves the pod."""

from __future__ import annotations

import ipaddress
import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
HOME = re.compile(r"(?i)(?:[a-z]:\\users\\|/home/|/users/)[^\s\\/:]+")
ADDRESS = re.compile(r"(?<![\w.:])[0-9A-Fa-f:.]*[:.][0-9A-Fa-f:.]*[0-9A-Fa-f:](?![\w])")
HOST = re.compile(r"(?i)(?<![\w.-])(?:[a-z0-9_](?:[a-z0-9_-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9](?![\w-])")
DOCUMENTATION = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")]
PUBLIC_SUFFIXES = (".svc", ".svc.cluster.local", ".example", ".example.com", ".example.org", ".example.net", ".invalid", ".test")


class Sanitiser:
    """The same value always gets the same placeholder within one report."""

    def __init__(self):
        self.seen: dict[tuple[str, str], str] = {}

    def placeholder(self, kind: str, value: str) -> str:
        key = (kind, value.lower())
        if key not in self.seen:
            number = sum(k == kind for k, _ in self.seen) + 1
            self.seen[key] = f"<{kind}-{number}>"
        return self.seen[key]

    def address(self, match: re.Match) -> str:
        text = match.group()
        host, _, port = text.rpartition(":")
        for candidate, suffix in ((text, ""), (host, f":{port}")):
            try:
                ip = ipaddress.ip_address(candidate)
            except ValueError:
                continue
            if ip.is_loopback or any(ip in network for network in DOCUMENTATION):
                return text
            return self.placeholder("ip", candidate) + suffix
        return text

    def host(self, match: re.Match) -> str:
        text = match.group()
        return text if text.lower().endswith(PUBLIC_SUFFIXES) else self.placeholder("host", text)

    def text(self, value: str) -> str:
        value = EMAIL.sub("<email>", value)
        value = HOME.sub("<home>", value)
        value = ADDRESS.sub(self.address, value)
        return HOST.sub(self.host, value)

    def result(self, result: dict) -> dict:
        return {k: self.text(v) if k in ("name", "target", "detail") else v for k, v in result.items()}
