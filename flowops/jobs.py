"""Deploy the watcher, record the baseline and run Jobs from the CronJob."""

from __future__ import annotations

import json
import secrets
import sys
import time
from pathlib import Path

from .kube import Kubectl, OpsError, must

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
from flowwatch import drift  # noqa: E402

NAMESPACE = "flow-watch"
DEMO = "flow-demo"
IMAGE = "k8s-flow-watch:0.1.0"
BASELINE = "flow-watch-baseline"


def build() -> None:
    # Provenance adds a second manifest that some kind and Docker combinations fail to load.
    must(["docker", "build", "--provenance=false", "-t", IMAGE, str(ROOT / "app")], timeout=600)


def load(cluster: str) -> None:
    must(["kind", "load", "docker-image", IMAGE, "--name", cluster], timeout=300)


def apply(kubectl: Kubectl) -> None:
    kubectl.apply_folder(str(ROOT / "manifests"))
    kubectl.ok("rollout", "status", "deployment/flow-target", "-n", DEMO, "--timeout=90s", timeout=100)


def deploy(kubectl: Kubectl) -> str:
    apply(kubectl)
    if kubectl.ok("get", "configmap", BASELINE, "--ignore-not-found", "-o", "name").strip():
        return "the recorded baseline was kept"
    return record_baseline(kubectl)


def record_baseline(kubectl: Kubectl) -> str:
    """Save the Services as they are now. From here on, any difference is drift."""
    config = json.loads(kubectl.ok("get", "configmap", "flow-watch", "-o", "json"))["data"]["watch.json"]
    found = {}
    for namespace in json.loads(config).get("namespaces", []):
        found[namespace] = drift.snapshot(json.loads(kubectl.ok("get", "services", "-n", namespace, "-o", "json"))["items"])
    kubectl.ok("apply", "-f", "-", stdin=json.dumps({
        "apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": BASELINE, "namespace": NAMESPACE},
        "data": {"baseline.json": json.dumps({"namespaces": found}, indent=2, sort_keys=True)},
    }))
    total = sum(len(services) for services in found.values())
    return f"baseline recorded: {total} Service(s) in {len(found)} namespace(s)"


def teardown(kubectl: Kubectl) -> None:
    kubectl.ok("delete", "namespace", NAMESPACE, DEMO, "--ignore-not-found", "--timeout=120s", timeout=130)


def wait(kubectl: Kubectl, name: str, seconds: float = 130) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        status = json.loads(kubectl.ok("get", "job", name, "-o", "json")).get("status", {})
        if any(c["type"] in ("Complete", "Failed") and c["status"] == "True" for c in status.get("conditions", [])):
            return
        time.sleep(1)
    raise OpsError(f"job {name} did not finish within {seconds:g} seconds")


def exit_code(kubectl: Kubectl, name: str) -> int:
    """Return the container's exit code. A pod killed by the deadline has none."""
    pods = json.loads(kubectl.ok("get", "pods", "-l", f"job-name={name}", "-o", "json"))["items"]
    for pod in pods:
        for container in pod["status"].get("containerStatuses", []):
            ended = container["state"].get("terminated")
            if ended:
                return ended["exitCode"]
    raise OpsError(f"job {name} has no finished container")


def finish(kubectl: Kubectl, name: str) -> tuple[int, str]:
    wait(kubectl, name)
    return exit_code(kubectl, name), kubectl.ok("logs", f"job/{name}")


def run(kubectl: Kubectl) -> tuple[int, dict | None, str]:
    """Run one Job made from the CronJob's own template, then delete it."""
    name = f"flow-watch-once-{secrets.token_hex(3)}"
    kubectl.ok("create", "job", name, "--from=cronjob/flow-watch")
    try:
        code, output = finish(kubectl, name)
    finally:
        kubectl.ok("delete", "job", name, "--ignore-not-found")
    try:
        report = json.loads(output)
    except ValueError:
        report = None
    return code, report, output.strip()
