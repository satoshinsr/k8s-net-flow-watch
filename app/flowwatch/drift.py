"""Compare Services with a recorded baseline, and count their ready endpoints."""

from __future__ import annotations

from .report import result

FIELDS = ("type", "selector", "ports", "external_name", "external_ips")


def describe(service: dict) -> dict:
    """Keep the fields that decide where traffic goes. Cluster IPs are left out: they change on every rebuild."""
    spec = service["spec"]
    return {
        "type": spec.get("type", "ClusterIP"),
        "selector": spec.get("selector") or {},
        "ports": sorted(
            f"{p.get('protocol', 'TCP')}/{p['port']} to {p.get('targetPort', p['port'])}" for p in spec.get("ports") or []
        ),
        "external_name": spec.get("externalName", ""),
        "external_ips": sorted(spec.get("externalIPs") or []),
    }


def snapshot(services: list[dict]) -> dict:
    return {s["metadata"]["name"]: describe(s) for s in services}


def ready_endpoints(slices: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in slices:
        service = (item["metadata"].get("labels") or {}).get("kubernetes.io/service-name")
        if service:
            # The API defines a missing "ready" as ready.
            ready = sum((e.get("conditions") or {}).get("ready") is not False for e in item.get("endpoints") or [])
            counts[service] = counts.get(service, 0) + ready
    return counts


def text(value) -> str:
    if isinstance(value, dict):
        value = [f"{k}={v}" for k, v in sorted(value.items())]
    return (", ".join(value) if isinstance(value, list) else value) or "none"


def compare(namespace: str, recorded: dict | None, live: dict, ready: dict[str, int]) -> list[dict]:
    if recorded is None:
        return [result("drift", namespace, False, "this namespace is not in the baseline")]
    results = []
    for name in sorted(recorded.keys() | live.keys()):
        label = f"{namespace}/{name}"
        if name not in live:
            results.append(result("drift", label, False, "in the baseline but not in the cluster"))
            continue
        if name not in recorded:
            results.append(result("drift", label, False, f"new Service, type {live[name]['type']}, not in the baseline"))
        else:
            changes = [
                f"{field.replace('_', ' ')} was {text(recorded[name].get(field))}, now {text(live[name][field])}"
                for field in FIELDS if recorded[name].get(field) != live[name][field]
            ]
            results.append(result("drift", label, not changes, "; ".join(changes) or "matches the baseline"))
        # An ExternalName Service never has endpoints, even if somebody gave it a selector.
        if live[name]["selector"] and live[name]["type"] != "ExternalName":
            count = ready.get(name, 0)
            results.append(result("endpoints", label, count > 0, f"{count} ready"))
    return results
