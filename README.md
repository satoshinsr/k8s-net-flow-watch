# k8s-net-flow-watch

A CronJob that watches a Kubernetes network from the inside. Every 10 minutes it checks that names resolve and Services answer, compares Services with a recorded baseline, and tries connections that the egress policy should allow or block. The report comes out as JSON and Markdown, with addresses removed.

[Healthy report](examples/healthy/report.md) · [Report with two anomalies](examples/anomalies/report.md) · [Field guide](docs/FIELD_GUIDE.md) · [How it works](docs/HOW_IT_WORKS.md) · [Build log](docs/BUILD_LOG.md) · [Licence](LICENSE)

It tests the rules from its own pod. It doesn't capture packets or see other pods' traffic.

## Requirements

- Docker, kind and `kubectl`
- Python 3.10 or later. There are no packages to install

## Quickstart

Run these from the repository root. The scripts expect a kind cluster called `portfolio-lab`; pass `--cluster NAME` before the command for another one.

```bash
kind create cluster --name portfolio-lab
python -m flowops build
python -m flowops load
python -m flowops deploy
python -m flowops run --out reports
```

`run` starts one Job, prints the report, saves it to `reports/` and deletes the Job. To remove everything:

```bash
python -m flowops teardown
```

## Commands

| Command | What it does |
| --- | --- |
| `build` | Builds the image `k8s-flow-watch:0.1.0` |
| `load` | Copies it into the kind node |
| `deploy` | Applies `manifests/`, and records a baseline if there isn't one |
| `baseline` | Records the Services as they are now. Run it after a change you meant to make |
| `run` | Runs one pass. `--out DIR` saves `report.json` and `report.md` |
| `smoke` | Breaks things on the cluster one at a time and checks that each is noticed. `--cron` also waits for the schedule |
| `teardown` | Deletes the `flow-watch` and `flow-demo` namespaces |

`run` returns the Job's own result: 0 for nothing unusual and 1 for at least one anomaly. It returns 2 if the Job couldn't run, or if its configuration or baseline was unusable.

## What to watch

The list is in the ConfigMap in `manifests/10-watch.yaml`:

```json
{
  "endpoints": [{"name": "Orders API", "host": "orders.shop.svc.cluster.local", "port": 8080}],
  "namespaces": ["shop"],
  "egress": [{"name": "No direct database access", "host": "db.shop.svc.cluster.local", "port": 5432, "expect": "blocked"}]
}
```

| Section | Checks |
| --- | --- |
| `endpoints` | The name resolves and, if there is a `port`, a connection opens |
| `namespaces` | Services match the baseline, and those with a selector have a ready pod |
| `egress` | A connection is `open` or `blocked`, as you `expect` |

Endpoints and egress entries can have a `timeout` in seconds (default 3). A new namespace also needs a Role and RoleBinding like those in `manifests/30-rbac.yaml`.

## Limits

- An egress result describes the watcher's own pod. Other pods can have different policies.
- A blocked connection and a silent host look the same. Point `blocked` entries at something that is known to be listening.
- An anomaly doesn't alert anybody. The CronJob leaves a failed Job behind, and something else has to notice.
- Addresses and outside host names are hidden, but Service names and your own check names aren't. Read a report before sharing it.

## Tests

```bash
python -m pip install -r tests/requirements.txt
python -m pytest
```

These need no cluster. The [build log](docs/BUILD_LOG.md) says what was run live.
