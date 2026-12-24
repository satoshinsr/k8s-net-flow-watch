"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import jobs, smoke
from .kube import Kubectl, OpsError

from flowwatch.report import markdown  # noqa: E402  (jobs puts app/ on the path)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def run_once(kubectl: Kubectl, out: Path | None) -> int:
    code, report, output = jobs.run(kubectl)
    if code not in (0, 1):
        raise OpsError(f"the job exited with code {code}: {output}")
    if report is None:
        raise OpsError("the job did not print a JSON report")
    print(markdown(report), end="")
    if out:
        write(out / "report.json", json.dumps(report, indent=2) + "\n")
        write(out / "report.md", markdown(report))
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="flowops", description=__doc__)
    parser.add_argument("--cluster", default="portfolio-lab", help="kind cluster name")
    parser.add_argument("--context", help="kubeconfig context. Default: kind-<cluster>")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="build the image")
    commands.add_parser("load", help="copy the image into the kind node")
    commands.add_parser("deploy", help="apply the manifests, and record a baseline if there is none")
    commands.add_parser("baseline", help="record the Services as they are now")
    run = commands.add_parser("run", help="run one pass and print the report")
    run.add_argument("--out", type=Path, help="folder for report.json and report.md")
    check = commands.add_parser("smoke", help="break things on the cluster and check they are noticed")
    check.add_argument("--cron", action="store_true", help="also wait for the CronJob to fire, up to 90 seconds")
    commands.add_parser("teardown", help="delete the flow-watch and flow-demo namespaces")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    kubectl = Kubectl(args.context or f"kind-{args.cluster}", jobs.NAMESPACE)
    try:
        if args.command == "run":
            return run_once(kubectl, args.out)
        if args.command == "smoke":
            total = failed = 0
            for name, ok, detail in smoke.run_all(kubectl, args.cron):
                total, failed = total + 1, failed + (not ok)
                print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}", flush=True)
            print(f"{total - failed} passed, {failed} failed")
            return 1 if failed else 0
        message = "done"
        if args.command == "build":
            jobs.build()
        elif args.command == "load":
            jobs.load(args.cluster)
        elif args.command == "deploy":
            message = jobs.deploy(kubectl)
        elif args.command == "baseline":
            message = jobs.record_baseline(kubectl)
        else:
            jobs.teardown(kubectl)
        print(f"{args.command}: {message}")
        return 0
    except (OpsError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
