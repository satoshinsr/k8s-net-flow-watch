"""Live tests: break one thing at a time, and check that the watcher says so.

Everything changed here is put back by applying the manifests again.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator

from . import jobs
from .kube import Kubectl

HOLE = "smoke-open-canary"
CANARY = 9091
ATTEMPTS = 12
PAUSE = 3
Result = tuple[str, bool, str]


def anomalies(report: dict | None) -> list[str]:
    return sorted(f"{r['area']}: {r['name']}" for r in (report or {}).get("results", []) if r["status"] == "anomaly")


def expect(kubectl: Kubectl, label: str, code: int, wanted: list[str]) -> Result:
    """DNS caches and policy changes take a few seconds to settle, so a mismatch is tried again."""
    for attempt in range(1, ATTEMPTS + 1):
        got, report, _ = jobs.run(kubectl)
        found = anomalies(report)
        if got == code and found == sorted(wanted):
            break
        if attempt < ATTEMPTS:
            time.sleep(PAUSE)
    detail = f"exit code {got}, anomalies: {'; '.join(found) or 'none'} (run {attempt})"
    return label, got == code and found == sorted(wanted), detail


def open_canary() -> str:
    return json.dumps({
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": HOLE, "namespace": jobs.NAMESPACE},
        "spec": {"podSelector": {}, "policyTypes": ["Egress"],
                 "egress": [{"ports": [{"protocol": "TCP", "port": CANARY}]}]},
    })


def set_port(kubectl: Kubectl, port: int) -> None:
    """kubectl apply merges ports by number, so it can't undo this. Restoring has to patch it back."""
    patch = [{"op": "replace", "path": "/spec/ports/1/port", "value": port}]
    kubectl.ok("patch", "-n", jobs.DEMO, "service", "flow-target", "--type=json", "-p", json.dumps(patch))


def check_schedule(kubectl: Kubectl, seconds: float = 90) -> Result:
    """Run the CronJob every minute until it fires once. `restore` puts the schedule back."""
    def owned() -> set[str]:
        items = json.loads(kubectl.ok("get", "jobs", "-o", "json"))["items"]
        # `kubectl create job --from` also sets an owner, plus this annotation.
        return {j["metadata"]["name"] for j in items if j["metadata"].get("ownerReferences")
                and "cronjob.kubernetes.io/instantiate" not in j["metadata"].get("annotations", {})}
    label = "the CronJob fires on schedule"
    before = owned()
    kubectl.ok("patch", "cronjob", "flow-watch", "--type=merge", "-p", '{"spec": {"schedule": "* * * * *"}}')
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        fresh = owned() - before
        if fresh:
            code, _ = jobs.finish(kubectl, min(fresh))
            return label, code == 0, f"exit code {code}"
        time.sleep(2)
    return label, False, f"nothing started in {seconds:g} seconds"


def restore(kubectl: Kubectl) -> None:
    kubectl.ok("delete", "networkpolicy", HOLE, "--ignore-not-found")
    kubectl.ok("delete", "-n", jobs.DEMO, "service", "smoke-extra", "--ignore-not-found")
    service = kubectl.ok("get", "service", "flow-target", "-n", jobs.DEMO, "--ignore-not-found", "-o", "json")
    if service.strip() and json.loads(service)["spec"]["ports"][1]["port"] != CANARY:
        set_port(kubectl, CANARY)
    jobs.deploy(kubectl)


def run_all(kubectl: Kubectl, cron: bool) -> Iterator[Result]:
    demo = "flow-demo/flow-target"
    reach, allowed, canary = "endpoint: Demo service is reachable", "egress: Allowed port", "egress: Port the policy does not allow"
    yield expect(kubectl, "a healthy cluster is clean", 0, [])
    try:
        kubectl.ok("apply", "-f", "-", stdin=open_canary())
        yield expect(kubectl, "an over-wide egress policy is caught", 1, [canary])
        restore(kubectl)

        kubectl.ok("create", "-n", jobs.DEMO, "service", "externalname", "smoke-extra", "--external-name=outside.example.com")
        yield expect(kubectl, "a new ExternalName Service is caught", 1, ["drift: flow-demo/smoke-extra"])
        restore(kubectl)

        set_port(kubectl, 9092)
        yield expect(kubectl, "a changed Service port is caught", 1, [f"drift: {demo}"])
        restore(kubectl)

        kubectl.ok("scale", "-n", jobs.DEMO, "deployment/flow-target", "--replicas=0")
        yield expect(kubectl, "a Service with no pods is caught", 1, [f"endpoints: {demo}", reach, allowed])
        restore(kubectl)

        kubectl.ok("delete", "-n", jobs.DEMO, "service", "flow-target")
        yield expect(kubectl, "a deleted Service is caught", 1,
                     [f"drift: {demo}", "dns: Demo service is reachable", allowed, canary])
        restore(kubectl)

        kubectl.ok("delete", "configmap", jobs.BASELINE)
        yield expect(kubectl, "a missing baseline is a configuration error", 2, [])
        restore(kubectl)

        yield expect(kubectl, "the restored cluster is clean again", 0, [])
        if cron:
            yield check_schedule(kubectl)
    finally:
        restore(kubectl)
