"""Configuration, probes, drift and the report. Probes use real local sockets."""

import copy
import json
import socket
from datetime import datetime, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from flowwatch import __main__ as entry
from flowwatch import drift, probes, report
from flowwatch.api import Api, ApiError
from flowwatch.config import ConfigError, load_baseline, load_watch

SCHEMA = json.loads((Path(__file__).resolve().parent.parent / "schema/report.schema.json").read_text(encoding="utf-8"))
SERVICE = {"metadata": {"name": "web"}, "spec": {
    "type": "ClusterIP", "clusterIP": "10.96.1.2", "selector": {"app": "web"}, "ports": [{"port": 80, "targetPort": 8080}]}}


def slices(*ready):
    return [{"metadata": {"labels": {"kubernetes.io/service-name": "web"}},
             "endpoints": [{"conditions": {} if r is None else {"ready": r}} for r in ready]}]


@pytest.fixture
def listener():
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield server.getsockname()[1]


@pytest.fixture
def closed_port():
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
    return port


def save(path, data):
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


# Configuration

@pytest.mark.parametrize("data, message", [
    ("{oops", "not valid JSON"), ([], "JSON object"), ({}, "nothing to watch"), ({"extra": []}, "unknown section"),
    ({"endpoints": {}}, "must be a list"), ({"endpoints": ["x"]}, "endpoints 1: must be an object"),
    ({"endpoints": [{"name": "a"}]}, "host is required"), ({"endpoints": [{"name": "a", "host": "h", "prot": 1}]}, "unknown field prot"),
    ({"endpoints": [{"name": "a", "host": "h", "port": 0}]}, "port must be"),
    ({"endpoints": [{"name": "a", "host": "h", "port": True}]}, "port must be"),
    ({"endpoints": [{"name": "a", "host": "h", "timeout": 31}]}, "timeout"),
    ({"egress": [{"name": "a", "host": "h", "expect": "open"}]}, "port is required"),
    ({"egress": [{"name": "a", "host": "h", "port": 1}]}, "expect must be"), ({"namespaces": "x"}, "list of names"),
])
def test_bad_watch_lists(tmp_path, data, message):
    with pytest.raises(ConfigError, match=message):
        load_watch(save(tmp_path / "watch.json", data))


def test_watch_defaults(tmp_path):
    watch = load_watch(save(tmp_path / "w.json", {"endpoints": [{"name": "a", "host": "h"}]}))
    assert watch["endpoints"] == [{"name": "a", "host": "h", "port": None, "timeout": 3}]


@pytest.mark.parametrize("data", [{}, {"namespaces": []}, {"namespaces": {"a": []}}])
def test_bad_baselines(tmp_path, data):
    with pytest.raises(ConfigError, match="no namespaces"):
        load_baseline(save(tmp_path / "b.json", data))


def test_missing_baseline(tmp_path):
    with pytest.raises(ConfigError, match="cannot read baseline.json"):
        load_baseline(tmp_path / "baseline.json")


# Probes

def item(port, expect="open", host="127.0.0.1"):
    return {"name": "x", "host": host, "port": port, "timeout": 0.5, "expect": expect}


def test_connect_states(listener, closed_port, monkeypatch):
    assert probes.connect("127.0.0.1", listener, 1) == "open"
    # Windows retries a refused connection for about two seconds before giving up.
    assert probes.connect("127.0.0.1", closed_port, 5) == "refused"
    monkeypatch.setattr(probes.socket, "create_connection", lambda *a: (_ for _ in ()).throw(TimeoutError()))
    assert probes.connect("127.0.0.1", 1, 1) == "silent"


@pytest.mark.parametrize("state, expect, status", [
    ("open", "open", "ok"), ("silent", "open", "anomaly"), ("refused", "open", "anomaly"), ("silent", "blocked", "ok"),
    ("open", "blocked", "anomaly"), ("refused", "blocked", "anomaly"),
    ("unresolved", "blocked", "anomaly"), ("unresolved", "open", "anomaly"),
])
def test_egress_rules(monkeypatch, state, expect, status):
    monkeypatch.setattr(probes, "connect", lambda *a: state)
    assert probes.check_egress(item(80, expect))["status"] == status


def test_endpoint(listener, monkeypatch):
    assert probes.check_endpoint(item(listener))["status"] == "ok"
    assert probes.check_endpoint(item(None))["area"] == "dns"
    monkeypatch.setattr(probes, "connect", lambda *a: "silent")
    assert "did not answer" in probes.check_endpoint(item(listener))["detail"]
    monkeypatch.setattr(probes.socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(socket.gaierror()))
    assert probes.check_endpoint(item(80))["detail"] == "127.0.0.1 did not resolve"


# Drift

def run_compare(change=None, ready=(True,), recorded=None):
    live = copy.deepcopy(SERVICE)
    live["spec"].update(change or {})
    recorded = drift.snapshot([SERVICE]) if recorded is None else recorded
    return drift.compare("demo", recorded, drift.snapshot([live]), drift.ready_endpoints(slices(*ready)))


def test_no_drift_even_with_a_new_cluster_ip():
    assert [r["status"] for r in run_compare({"clusterIP": "10.96.9.9"})] == ["ok", "ok"]


@pytest.mark.parametrize("change, words", [
    ({"ports": [{"port": 81, "targetPort": 8080}]}, "ports was TCP/80 to 8080, now TCP/81 to 8080"),
    ({"selector": {"app": "other"}}, "selector was app=web, now app=other"), ({"type": "NodePort"}, "type was ClusterIP, now NodePort"),
    ({"externalIPs": ["192.0.2.7"]}, "external ips was none, now 192.0.2.7"),
    ({"type": "ExternalName", "externalName": "out.example.com"}, "external name was none, now out.example.com"),
])
def test_drift_is_described(change, words):
    first = run_compare(change)[0]
    assert first["status"] == "anomaly" and words in first["detail"]


def test_added_removed_and_unknown_namespace():
    assert "not in the baseline" in run_compare(recorded={})[0]["detail"]
    gone = drift.compare("demo", drift.snapshot([SERVICE]), {}, {})
    assert [r["detail"] for r in gone] == ["in the baseline but not in the cluster"]
    assert drift.compare("demo", None, {}, {})[0]["status"] == "anomaly"


@pytest.mark.parametrize("ready, count", [((), 0), ((False,), 0), ((True, False), 1), ((None,), 1)])
def test_ready_endpoints(ready, count):
    last = run_compare(ready=ready)[-1]
    assert (last["detail"], last["status"]) == (f"{count} ready", "ok" if count else "anomaly")


@pytest.mark.parametrize("spec", [
    {"type": "ExternalName", "externalName": "out.example.com"}, {"ports": [{"port": 80}]},
    {"type": "ExternalName", "externalName": "out.example.com", "selector": {"app": "out"}}])
def test_services_that_need_no_endpoint_check(spec):
    service = {"metadata": {"name": "out"}, "spec": spec}
    found = drift.snapshot([service])
    assert [r["area"] for r in drift.compare("demo", found, found, {})] == ["drift"]


# Report

def test_report_is_sanitised_and_matches_the_schema():
    rows = [report.result("dns", "a|b", True, "db.corp.internal resolved to 10.1.2.3, 10.1.2.4"),
            report.result("drift", "demo/web", False, "external ips was none, now 10.1.2.3")]
    built = report.build(rows, datetime(2026, 1, 1, tzinfo=timezone.utc))
    Draft202012Validator(SCHEMA).validate(built)
    assert built["results"][0]["detail"] == "<host-1> resolved to <ip-1>, <ip-2>"
    assert built["results"][1]["detail"].endswith("<ip-1>")
    text = report.markdown(built)
    assert "1 ok, 1 anomaly." in text and "a\\|b" in text and "10.1.2" not in text


def test_schema_rejects_an_unknown_status():
    built = report.build([report.result("dns", "a", True, "b")])
    built["results"][0]["status"] = "maybe"
    assert not Draft202012Validator(SCHEMA).is_valid(built)


# The whole pass

class FakeApi:
    def __init__(self, error=None):
        self.error = error

    def services(self, namespace):
        if self.error:
            raise ApiError(self.error)
        return [SERVICE]

    def endpoint_slices(self, namespace):
        return slices(True)


@pytest.mark.parametrize("api, recorded, code", [
    (FakeApi(), [SERVICE], 0), (FakeApi(), [], 1), (FakeApi("the API answered HTTP 403"), [SERVICE], 1)])
def test_exit_codes(tmp_path, capsys, api, recorded, code):
    watch = save(tmp_path / "w.json", {"namespaces": ["demo"]})
    baseline = save(tmp_path / "b.json", {"namespaces": {"demo": drift.snapshot(recorded)}})
    assert entry.main([str(watch), str(baseline)], api) == code
    Draft202012Validator(SCHEMA).validate(json.loads(capsys.readouterr().out))


def test_unusable_input_exits_with_2(tmp_path, capsys):
    watch = save(tmp_path / "w.json", {"namespaces": ["demo"]})
    assert entry.main([str(watch), str(tmp_path / "none.json")], FakeApi()) == 2
    good = save(tmp_path / "b.json", {"namespaces": {}})
    assert entry.main([str(watch), str(good)]) == 2  # no service account outside a pod
    captured = capsys.readouterr()
    assert captured.out == "" and "no service account" in captured.err


def test_api_needs_a_mounted_account(tmp_path):
    with pytest.raises(ApiError):
        Api(account=tmp_path)
