# Field guide

For someone acting on a report, or changing the watcher. The [README](../README.md) has the commands and [HOW_IT_WORKS.md](HOW_IT_WORKS.md) has the rules.

## What it is for

A network policy that is too tight gets noticed quickly, because something stops working. One that is too loose doesn't. The same goes for a Service that somebody repointed, or an ExternalName that wasn't there last week. This checks for the quiet kind of change as well as the loud one.

For one-off fault finding, including HTTP and certificates, a diagnostic Job is a better tool. This one is about noticing change.

## The pieces

| Path | Responsibility |
| --- | --- |
| `app/flowwatch/config.py` | Validating the watch list and the baseline |
| `app/flowwatch/probes.py` | DNS, connection and egress checks |
| `app/flowwatch/api.py` | Listing Services and EndpointSlices with the pod's token |
| `app/flowwatch/drift.py` | Comparing Services with the baseline |
| `app/flowwatch/sanitise.py` | Removing addresses and names |
| `app/flowwatch/target.py` | The demo server, with one allowed port and one forbidden port |
| `flowops/jobs.py` | Deploying, recording the baseline and running Jobs |
| `flowops/smoke.py` | The live tests |

## Reading a report

| Anomaly | Likely meaning |
| --- | --- |
| `dns` | The name is wrong, the Service is gone or CoreDNS is in trouble. If `Cluster DNS answers` fails too, start there |
| `endpoint` refused | The Service exists, but nothing listens on the target port |
| `endpoint` did not answer | A network policy, or a Service with no ready pods. An `endpoints` anomaly beside it settles which |
| `drift` | Somebody changed a Service. The detail shows the old and new values |
| `egress` expected blocked | The policy lets out more than you meant. Look for a second policy: they add up, and one wide rule is enough |
| `egress` expected open | A policy got tighter, or the target is down |
| `services` | The watcher couldn't read the API. HTTP 403 means a missing Role or RoleBinding |

If a drift finding is a change you wanted, run `python -m flowops baseline`. Look at the report first, because recording a baseline accepts everything in it.

## When it goes wrong

| What you see | Cause | What to do |
| --- | --- | --- |
| `cannot read baseline.json` | No baseline was recorded | `python -m flowops baseline` |
| `did not finish within 130 seconds` | Often `ErrImageNeverPull` | `python -m flowops load` |
| `configuration error: egress 2: ...` | A bad entry in the watch list | Fix `10-watch.yaml` and run `deploy` |
| `Duplicate value` from `kubectl apply` | A Service port was changed by hand, and `apply` merges ports by number | Patch the port back, or delete the Service and run `deploy` |
| New code has no effect on the demo server | The image tag didn't change | `teardown`, then `load` and `deploy` |

## Changing it

**Watch your own namespace.** Add it to `namespaces`, copy the Role and RoleBinding for it, add an egress rule if you probe its Services, then run `deploy` and `baseline`.

**Compare another field of a Service.** Add it to `describe` and `FIELDS` in `drift.py`, then record the baseline again. An old baseline doesn't have the field, so every Service would show drift.

**Change the schedule.** Edit `schedule` in `50-cronjob.yaml`. `smoke --cron` sets it to every minute for a short time and puts it back. If you kill `smoke` in the middle, run `teardown` and `deploy`.
