"""Run docker, kind and kubectl. Every kubectl call names its context."""

from __future__ import annotations

import subprocess


class OpsError(RuntimeError):
    """A command is missing, timed out or failed."""


def run(command: list[str], stdin: str | None = None, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command, input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=timeout, check=False
        )
    except FileNotFoundError:
        raise OpsError(f"{command[0]} is not installed or not on PATH") from None
    except subprocess.TimeoutExpired:
        raise OpsError(f"{command[0]} did not finish within {timeout} seconds") from None


def must(command: list[str], stdin: str | None = None, timeout: int = 60) -> str:
    result = run(command, stdin, timeout)
    if result.returncode:
        lines = result.stderr.strip().splitlines()
        raise OpsError(f"{' '.join(command[:2])} failed: {lines[-1] if lines else 'no message'}")
    return result.stdout


class Kubectl:
    def __init__(self, context: str, namespace: str):
        self.prefix = ["kubectl", "--context", context, "--namespace", namespace]

    def apply_folder(self, folder: str) -> str:
        """Apply manifests that name their own namespaces. kubectl refuses those next to --namespace."""
        return self.checked("apply", run([*self.prefix[:3], "apply", "-k", folder]))

    @staticmethod
    def checked(verb: str, result: subprocess.CompletedProcess) -> str:
        if result.returncode:
            lines = result.stderr.strip().splitlines()
            raise OpsError(f"kubectl {verb} failed: {lines[-1] if lines else 'no message'}")
        return result.stdout

    def ok(self, *args: str, stdin: str | None = None, timeout: int = 60) -> str:
        return self.checked(args[0], run([*self.prefix, *args], stdin, timeout))
