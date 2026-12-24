# Network flow watch

Generated 2026-12-24T15:34:26Z. 5 ok, 2 anomalies.

| Status | Area | Name | Detail |
| --- | --- | --- | --- |
| ok | dns | Cluster DNS answers | kubernetes.default.svc.cluster.local resolved to &lt;ip-1> |
| ok | endpoint | Demo service is reachable | flow-target.flow-demo.svc.cluster.local resolved to &lt;ip-2>; port 8080 accepted a connection |
| anomaly | drift | flow-demo/flow-target | ports was TCP/8080 to 8080, TCP/9091 to 9091, now TCP/8080 to 8080, TCP/9092 to 9091 |
| ok | endpoints | flow-demo/flow-target | 1 ready |
| anomaly | drift | flow-demo/smoke-extra | new Service, type ExternalName, not in the baseline |
| ok | egress | Allowed port | flow-target.flow-demo.svc.cluster.local port 8080: expected open, was open |
| ok | egress | Port the policy does not allow | flow-target.flow-demo.svc.cluster.local port 9091: expected blocked, no answer |
