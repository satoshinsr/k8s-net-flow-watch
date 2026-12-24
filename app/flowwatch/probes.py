"""DNS, reachability and egress probes. They open a connection and send nothing."""

from __future__ import annotations

import socket

from .report import result


def connect(host: str, port: int, timeout: float) -> str:
    """Return open, refused, silent or unresolved."""
    try:
        with socket.create_connection((host, port), timeout):
            return "open"
    except socket.gaierror:
        return "unresolved"
    except ConnectionRefusedError:
        return "refused"
    except OSError:  # timeouts and unreachable networks
        return "silent"


def check_endpoint(item: dict) -> dict:
    host, port = item["host"], item["port"]
    try:
        # getaddrinfo has no timeout of its own. The Job's activeDeadlineSeconds is the backstop.
        answers = sorted({a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
    except socket.gaierror:
        return result("dns", item["name"], False, f"{host} did not resolve")
    detail = f"{host} resolved to {', '.join(answers)}"
    if port is None:
        return result("dns", item["name"], True, detail)
    state = connect(host, port, item["timeout"])
    words = {"open": "accepted a connection", "refused": "refused the connection", "silent": "did not answer",
             "unresolved": "stopped resolving"}
    return result("endpoint", item["name"], state == "open", f"{detail}; port {port} {words[state]}")


def check_egress(item: dict) -> dict:
    """Compare what the network lets out with what the policy is meant to let out."""
    state = connect(item["host"], item["port"], item["timeout"])
    where = f"{item['host']} port {item['port']}"
    if state == "unresolved":
        return result("egress", item["name"], False, f"{where}: the name did not resolve, so the rule was not tested")
    if item["expect"] == "open":
        return result("egress", item["name"], state == "open", f"{where}: expected open, was {state}")
    # A refusal is an answer, so the traffic did get out.
    got_out = state in ("open", "refused")
    return result("egress", item["name"], not got_out,
                  f"{where}: expected blocked, " + (f"but traffic got out ({state})" if got_out else "no answer"))
