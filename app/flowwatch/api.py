"""Two read-only calls to the Kubernetes API, using the pod's service account."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from pathlib import Path

ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
SERVER = "https://kubernetes.default.svc"


class ApiError(RuntimeError):
    """The API refused the request or did not answer."""


class Api:
    def __init__(self, server: str = SERVER, account: Path = ACCOUNT):
        self.server, self.account = server, account
        try:
            self.context = ssl.create_default_context(cafile=str(account / "ca.crt"))
        except OSError:
            raise ApiError("no service account is mounted in this pod") from None

    def items(self, path: str) -> list[dict]:
        token = (self.account / "token").read_text(encoding="utf-8").strip()
        request = urllib.request.Request(self.server + path, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request, timeout=10, context=self.context) as response:
                return json.load(response)["items"]
        except urllib.error.HTTPError as exc:
            raise ApiError(f"the API answered HTTP {exc.code}") from None
        except (OSError, ValueError, KeyError) as exc:
            raise ApiError(f"the API could not be read ({type(exc).__name__})") from None

    def services(self, namespace: str) -> list[dict]:
        return self.items(f"/api/v1/namespaces/{namespace}/services")

    def endpoint_slices(self, namespace: str) -> list[dict]:
        return self.items(f"/apis/discovery.k8s.io/v1/namespaces/{namespace}/endpointslices")
