# Network flow watch

Generated 2026-12-24T15:34:14Z. 6 ok, 0 anomalies.

| Status | Area | Name | Detail |
| --- | --- | --- | --- |
| ok | dns | Cluster DNS answers | kubernetes.default.svc.cluster.local resolved to &lt;ip-1> |
| ok | endpoint | Demo service is reachable | flow-target.flow-demo.svc.cluster.local resolved to &lt;ip-2>; port 8080 accepted a connection |
| ok | drift | flow-demo/flow-target | matches the baseline |
| ok | endpoints | flow-demo/flow-target | 1 ready |
| ok | egress | Allowed port | flow-target.flow-demo.svc.cluster.local port 8080: expected open, was open |
| ok | egress | Port the policy does not allow | flow-target.flow-demo.svc.cluster.local port 9091: expected blocked, no answer |
