"""Job handling and the live tests, run against a stand-in for kubectl."""

import json
import subprocess

import pytest

from flowops import cli, jobs, kube, smoke
from flowops.kube import OpsError

REPORT = {"generated": "2026-01-01T00:00:00Z", "summary": {"ok": 1, "anomaly": 0}, "results": []}


class FakeCluster:
    def __init__(self, code=0, output=json.dumps(REPORT), finished=True, baseline=""):
        self.code, self.output, self.finished, self.baseline = code, output, finished, baseline
        self.calls, self.applied = [], []

    def apply_folder(self, folder):
        self.calls.append(("apply", "-k", folder))

    def ok(self, *args, stdin=None, timeout=60):
        self.calls.append(args)
        if stdin:
            self.applied.append(json.loads(stdin))
        if args[:2] == ("get", "job"):
            return json.dumps({"status": {"conditions": [{"type": "Complete", "status": str(self.finished)}]}})
        if args[:2] == ("get", "pods"):
            state = {"waiting": {}} if self.code is None else {"terminated": {"exitCode": self.code}}
            return json.dumps({"items": [{"status": {"containerStatuses": [{"state": state}]}}]})
        if args[:3] == ("get", "configmap", "flow-watch"):
            return json.dumps({"data": {"watch.json": '{"namespaces": ["demo"]}'}})
        if args[:3] == ("get", "configmap", jobs.BASELINE):
            return self.baseline
        if "services" in args:
            return json.dumps({"items": [{"metadata": {"name": "web"}, "spec": {"ports": [{"port": 80}]}}]})
        return self.output if args[0] == "logs" else ""


@pytest.fixture(autouse=True)
def fast_clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(jobs.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(jobs.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))


@pytest.mark.parametrize("code", [0, 1])
def test_run_returns_the_exit_code_and_cleans_up(tmp_path, capsys, code):
    cluster = FakeCluster(code)
    assert cli.run_once(cluster, tmp_path / "r") == code
    assert json.loads((tmp_path / "r/report.json").read_text(encoding="utf-8")) == REPORT
    assert (tmp_path / "r/report.md").read_text(encoding="utf-8") == capsys.readouterr().out
    assert cluster.calls[-1][:2] == ("delete", "job")


@pytest.mark.parametrize("cluster, message", [
    (FakeCluster(2, "configuration error"), "code 2"), (FakeCluster(0, "not json"), "JSON report"),
    (FakeCluster(None), "no finished container"), (FakeCluster(finished=False), "did not finish"),
])
def test_run_problems(cluster, message):
    with pytest.raises(OpsError, match=message):
        cli.run_once(cluster, None)
    assert cluster.calls[-1][:2] == ("delete", "job")


def test_deploy_records_a_baseline_only_once():
    fresh = FakeCluster()
    assert "1 Service(s) in 1 namespace(s)" in jobs.deploy(fresh)
    assert json.loads(fresh.applied[0]["data"]["baseline.json"])["namespaces"]["demo"]["web"]["ports"] == ["TCP/80 to 80"]
    kept = FakeCluster(baseline="configmap/x")
    assert "kept" in jobs.deploy(kept) and not kept.applied


def test_expect_retries_then_reports(monkeypatch):
    runs = iter([(0, REPORT, "")] * 2 + [(1, {"results": [{"area": "egress", "name": "a", "status": "anomaly"}]}, "")])
    monkeypatch.setattr(jobs, "run", lambda k: next(runs))
    assert smoke.expect(None, "x", 1, ["egress: a"]) == ("x", True, "exit code 1, anomalies: egress: a (run 3)")
    monkeypatch.setattr(jobs, "run", lambda k: (0, REPORT, ""))
    assert smoke.expect(None, "x", 1, ["egress: a"])[1] is False


def test_smoke_restores_the_cluster_after_an_error(monkeypatch):
    cluster, before = FakeCluster(), []

    def expect(kubectl, label, *rest):
        if "over-wide" in label:
            before.extend(cluster.calls)
            raise OpsError("stopped")
        return label, True, ""

    monkeypatch.setattr(smoke, "expect", expect)
    with pytest.raises(OpsError):
        list(smoke.run_all(cluster, False))
    after = cluster.calls[len(before):]
    assert ("delete", "networkpolicy", smoke.HOLE, "--ignore-not-found") in after
    assert any(call[:2] == ("apply", "-k") for call in after)


def test_context_is_always_passed(monkeypatch):
    seen = []
    monkeypatch.setattr(kube.subprocess, "run", lambda c, **k: seen.append(c) or subprocess.CompletedProcess(c, 0, "", ""))
    assert cli.main(["--cluster", "demo", "teardown"]) == 0
    assert seen[0][:5] == ["kubectl", "--context", "kind-demo", "--namespace", "flow-watch"]


def test_folder_apply_does_not_force_a_namespace(monkeypatch):
    seen = []
    monkeypatch.setattr(kube.subprocess, "run", lambda c, **k: seen.append(c) or subprocess.CompletedProcess(c, 0, "", ""))
    kube.Kubectl("kind-demo", "flow-watch").apply_folder("manifests")
    assert seen == [["kubectl", "--context", "kind-demo", "apply", "-k", "manifests"]]


def test_errors_exit_with_2(monkeypatch, capsys):
    monkeypatch.setattr(kube.subprocess, "run", lambda c, **k: subprocess.CompletedProcess(c, 1, "", "refused"))
    assert cli.main(["deploy"]) == 2
    assert "refused" in capsys.readouterr().err
