# Build log

Initial release, December 2026.

## Test environment

Windows 11 with Docker Desktop (engine 29.10.2), kind v0.33.0, kubectl v1.36.1 and Python 3.14.6. The cluster was one kind node running Kubernetes v1.37.0. The image uses Python 3.12 on Alpine.

## What was run

Offline:

- `python -m pytest`: 70 passed, 0 skipped, 0 failed. This includes checks of the report against its JSON schema. The connection tests use real local sockets.

Against the live cluster:

- `kubectl apply` as a strict server-side dry run accepted all 13 objects.
- `build`, `load`, `deploy`, `run` and `teardown` ran as documented.
- `smoke --cron`: 9 passed, 0 failed, each on the first attempt. After a clean start, these were caught one at a time: an egress policy that was too wide, a new ExternalName Service, a changed Service port, a Service with no pods, and a deleted Service. A missing baseline gave exit code 2, the restored cluster was clean again, and the CronJob fired.
- [examples/healthy](../examples/healthy/report.md) and [examples/anomalies](../examples/anomalies/report.md) are two live reports, unedited. The second was taken after adding an ExternalName Service and changing a port.

Two faults turned up in earlier live runs and were fixed:

- An ExternalName Service made with `kubectl create` has a selector, so it was wrongly reported as having no ready endpoints. `drift.py` now exempts the type.
- `kubectl apply` merges Service ports by number and couldn't undo the port test. The smoke test now patches the port back.

## What was not run

- The CronJob over a long period.
- Hosts outside the cluster, IPv6, and clusters other than kind.
- Network plugins that refuse blocked connections instead of dropping them.
- Linux and macOS hosts, and Python versions other than 3.14 outside the image.

## Decisions

- Egress is tested by trying it. Reading other pods' connections would need a privileged DaemonSet on every node, which is a lot of access for a monitoring tool.
- The image uses only Python's standard library, so the API client is one small file.
- Deploying again keeps the baseline. Replacing it silently would hide the drift it is there to show.
