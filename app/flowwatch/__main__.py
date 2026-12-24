"""Run one pass and print a sanitised JSON report.

Exit codes: 0 nothing unusual, 1 at least one anomaly, 2 the configuration or baseline is unusable.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import drift, probes, report
from .api import Api, ApiError
from .config import ConfigError, load_baseline, load_watch


def service_results(api, namespaces: list[str], baseline: dict) -> list[dict]:
    results = []
    for namespace in namespaces:
        try:
            live = drift.snapshot(api.services(namespace))
            ready = drift.ready_endpoints(api.endpoint_slices(namespace))
        except ApiError as exc:
            # Not being able to look is reported as an anomaly, never as a clean result.
            results.append(report.result("services", namespace, False, str(exc)))
            continue
        results += drift.compare(namespace, baseline.get(namespace), live, ready)
    return results


def main(argv: list[str] | None = None, api=None) -> int:
    parser = argparse.ArgumentParser(prog="flowwatch", description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args(argv)
    try:
        watch = load_watch(args.config)
        baseline = load_baseline(args.baseline) if watch["namespaces"] else {}
        api = api or (Api() if watch["namespaces"] else None)
    except (ConfigError, ApiError) as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    results = [probes.check_endpoint(e) for e in watch["endpoints"]]
    results += service_results(api, watch["namespaces"], baseline)
    results += [probes.check_egress(e) for e in watch["egress"]]
    built = report.build(results)
    print(json.dumps(built))
    return 1 if built["summary"]["anomaly"] else 0


if __name__ == "__main__":
    sys.exit(main())
