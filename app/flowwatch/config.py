"""Validate the watch list and the Service baseline before anything runs."""

from __future__ import annotations

import json
from pathlib import Path


class ConfigError(ValueError):
    """The watch list or the baseline cannot be used."""


FIELDS = {
    "endpoints": {"name", "host", "port", "timeout"},
    "egress": {"name", "host", "port", "timeout", "expect"},
}


def read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"cannot read {path.name}: {exc.strerror}") from None
    except ValueError:
        raise ConfigError(f"{path.name} is not valid JSON") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} must hold a JSON object")
    return data


def entry(section: str, number: int, raw) -> dict:
    where = f"{section} {number}"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be an object")
    unknown = raw.keys() - FIELDS[section]
    if unknown:
        raise ConfigError(f"{where}: unknown field {sorted(unknown)[0]}")
    for field in ("name", "host"):
        if not isinstance(raw.get(field), str) or not raw[field].strip():
            raise ConfigError(f"{where}: {field} is required")
    item = {"port": None, "timeout": 3, **raw}
    port, timeout = item["port"], item["timeout"]
    if port is None and section == "egress":
        raise ConfigError(f"{where}: port is required")
    if port is not None and (type(port) is not int or not 1 <= port <= 65535):
        raise ConfigError(f"{where}: port must be a number from 1 to 65535")
    if type(timeout) not in (int, float) or not 0 < timeout <= 30:
        raise ConfigError(f"{where}: timeout must be above 0 and at most 30")
    if section == "egress" and item.get("expect") not in ("open", "blocked"):
        raise ConfigError(f"{where}: expect must be open or blocked")
    return item


def load_watch(path: Path) -> dict:
    data = read(path)
    unknown = data.keys() - {"endpoints", "egress", "namespaces"}
    if unknown:
        raise ConfigError(f"unknown section {sorted(unknown)[0]}")
    watch = {}
    for section in FIELDS:
        raw = data.get(section, [])
        if not isinstance(raw, list):
            raise ConfigError(f"{section} must be a list")
        watch[section] = [entry(section, n, item) for n, item in enumerate(raw, 1)]
    namespaces = data.get("namespaces", [])
    if not isinstance(namespaces, list) or not all(isinstance(n, str) and n for n in namespaces):
        raise ConfigError("namespaces must be a list of names")
    watch["namespaces"] = namespaces
    if not any(watch.values()):
        raise ConfigError("there is nothing to watch")
    return watch


def load_baseline(path: Path) -> dict:
    namespaces = read(path).get("namespaces")
    if not isinstance(namespaces, dict) or not all(isinstance(v, dict) for v in namespaces.values()):
        raise ConfigError(f"{path.name} has no namespaces object")
    return namespaces
