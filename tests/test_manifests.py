from pathlib import Path

import pytest
import yaml

from flowops import jobs
from flowwatch.config import load_watch

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted(p for p in (ROOT / "manifests").glob("*.yaml") if p.name != "kustomization.yaml")
OBJECTS = [doc for path in FILES for doc in yaml.safe_load_all(path.read_text(encoding="utf-8"))]


def get(kind, name, namespace=None):
    return next(o for o in OBJECTS if (o["kind"], o["metadata"]["name"]) == (kind, name)
                and namespace in (None, o["metadata"].get("namespace")))


CRON = get("CronJob", "flow-watch")["spec"]
JOB = CRON["jobTemplate"]["spec"]
PODS = {"watcher": JOB["template"]["spec"], "target": get("Deployment", "flow-target")["spec"]["template"]["spec"]}


def test_kustomization_lists_every_file():
    data = yaml.safe_load((ROOT / "manifests/kustomization.yaml").read_text(encoding="utf-8"))
    assert data["resources"] == [p.name for p in FILES]


def test_every_object_names_its_namespace():
    assert {o["metadata"]["namespace"] for o in OBJECTS if o["kind"] != "Namespace"} == {jobs.NAMESPACE, jobs.DEMO}


def test_shipped_watch_list_is_valid(tmp_path):
    path = tmp_path / "watch.json"
    path.write_text(get("ConfigMap", "flow-watch")["data"]["watch.json"], encoding="utf-8")
    watch = load_watch(path)
    assert watch["namespaces"] == [jobs.DEMO] and {e["expect"] for e in watch["egress"]} == {"open", "blocked"}


@pytest.mark.parametrize("name", PODS)
def test_pods_are_locked_down(name):
    spec, container = PODS[name], PODS[name]["containers"][0]
    assert spec["securityContext"]["runAsNonRoot"] is True
    assert spec["automountServiceAccountToken"] is (name == "watcher")
    assert container["securityContext"] == {
        "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}}
    assert container["image"] == jobs.IMAGE and {"requests", "limits"} <= container["resources"].keys()


def test_watcher_can_only_list_services():
    roles = [o for o in OBJECTS if o["kind"] in ("Role", "ClusterRole")]
    assert [r["kind"] for r in roles] == ["Role"]
    assert {(r, v) for rule in roles[0]["rules"] for r in rule["resources"] for v in rule["verbs"]} == {
        ("services", "list"), ("endpointslices", "list")}


def test_jobs_cannot_pile_up():
    assert CRON["concurrencyPolicy"] == "Forbid" and JOB["backoffLimit"] == 0
    assert JOB["activeDeadlineSeconds"] <= 300 and JOB["ttlSecondsAfterFinished"] > 0


def test_canary_is_open_at_the_target_and_closed_at_the_watcher():
    ports = [p["port"] for p in get("Service", "flow-target")["spec"]["ports"]]
    ingress = get("NetworkPolicy", "target-from-watcher")["spec"]["ingress"][0]["ports"]
    egress = [p["port"] for r in get("NetworkPolicy", "watcher-egress")["spec"]["egress"] for p in r["ports"]]
    assert ports == [p["port"] for p in ingress] == [8080, 9091] and 9091 not in egress
    for namespace in (jobs.NAMESPACE, jobs.DEMO):
        assert get("NetworkPolicy", "default-deny-all", namespace)["spec"] == {
            "podSelector": {}, "policyTypes": ["Ingress", "Egress"]}
