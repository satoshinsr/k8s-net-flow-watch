# How it works

A reference to the rules. The [field guide](FIELD_GUIDE.md) covers running and changing them.

## One pass

1. The Job mounts the watch list and the baseline from two ConfigMaps. If either is missing or malformed it stops with exit code 2.
2. Endpoint checks run in the order given.
3. Services and EndpointSlices are listed for each watched namespace and compared with the baseline.
4. Egress checks run last.
5. The report is sanitised and printed as one line of JSON. `flowops run` reads that line from the pod's log and renders the Markdown.

The Job has `backoffLimit: 0`, because repeating a pass would hide a fault that comes and goes. `flowops run` creates its Job from the CronJob, so there is only one pod template.

## Egress

| `expect` | Connection opens | Refused | No answer | Name doesn't resolve |
| --- | --- | --- | --- | --- |
| `open` | ok | anomaly | anomaly | anomaly |
| `blocked` | anomaly | anomaly | ok | anomaly |

A refusal counts as traffic getting out, because something had to receive the packet to refuse it. Some network plugins refuse blocked connections instead of dropping them, and `blocked` entries would always be anomalies there. The plugin in kind drops them.

An unresolved name is an anomaly in both rows. The rule wasn't tested, and that shouldn't look like a pass.

In the demo, port 9091 is listening and the target's own policy allows it. Only the watcher's egress policy is in the way, so opening that policy changes the result.

## Drift

The baseline holds five things for each Service: type, selector, ports, external name and external IPs. A Service that was added, removed or changed is an anomaly. The cluster IP is left out, since it changes whenever a Service is recreated.

`flowops baseline` writes the baseline from your machine. The watcher itself has no permission to write it, so a compromised watcher can't approve its own changes.

A Service with a selector must also have at least one ready endpoint. ExternalName Services have none by design and are exempt.

## Permissions and policy

The watcher's token can `list` Services and EndpointSlices in the watched namespaces, and nothing else. It is the only pod here with a token.

Both namespaces deny all traffic by default. The watcher may reach cluster DNS, `flow-demo` on 8080, and any address on 443 and 6443. The last rule is wide because the API server isn't a pod, so no selector matches it. An egress check on port 443 would therefore always be open.

## Report

The JSON follows [`schema/report.schema.json`](../schema/report.schema.json). Sanitising happens in the pod, so the pod log is clean as well.

| Found | Replaced with |
| --- | --- |
| IPv4 or IPv6 address | `<ip-1>`, `<ip-2>` and so on |
| Host name outside the cluster | `<host-1>` and so on |
| Email address | `<email>` |
| Home folder path | `<home>` |

A value keeps its placeholder throughout one report. Loopback addresses, ranges reserved for documentation, cluster names ending in `.svc` or `.svc.cluster.local`, and reserved example domains are left alone.

The baseline ConfigMap isn't sanitised. It has to hold real external names and IPs to compare them, so treat it as internal.
