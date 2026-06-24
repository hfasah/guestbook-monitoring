# Plan — Monitoring for the Pulumi Guestbook

**Goal:** Extend the Pulumi Kubernetes Guestbook example with Prometheus + Grafana
monitoring, expose Grafana, and output its access URL and admin credentials.

**Stack:** Pulumi (Python) · Kubernetes (OrbStack local cluster) · Helm
(`kube-prometheus-stack`) · Redis exporter for backend metrics.

## Architecture (target end state)

```
namespace: default                         namespace: monitoring
┌──────────────────────────────┐           ┌─────────────────────────────────────┐
│ frontend (gb-frontend)       │           │ kube-prometheus-stack (Helm)        │
│   Service: LoadBalancer :80  │◀──reads──▶ │  • Prometheus Operator (+ CRDs)     │
│ redis-leader  (writes)       │           │  • Prometheus  ──scrapes──┐         │
│ redis-follower (reads)       │           │  • Grafana   LB/NodePort  │         │
│ redis-exporter ──/metrics────┼──scraped──┤  • node-exporter          │         │
│ ServiceMonitors ─────────────┼──────────▶│  • kube-state-metrics ◀───┘         │
└──────────────────────────────┘           └─────────────────────────────────────┘
```

Metrics exposed:
- **Resource usage** (pod CPU / memory) — automatic via kube-state-metrics + cAdvisor.
- **Backend request/command counts** — Redis exporter (`redis_commands_processed_total`, connections, keyspace).
- Scraped through Prometheus-Operator **ServiceMonitor** resources.

## Phases

| # | Phase | Output |
|---|-------|--------|
| **1** | **Foundation & base Guestbook** | Pulumi TS project scaffold + Redis leader/follower + PHP frontend (LoadBalancer). Deploy & verify the app is reachable. |
| 2 | Deploy monitoring stack | `kube-prometheus-stack` Helm release in `monitoring` ns (Prometheus operator + ServiceMonitor CRD, Grafana, exporters). |
| 3 | Enable Guestbook monitoring | Redis exporter Deployment/Service + ServiceMonitor(s) selecting guestbook services. Confirm Prometheus targets UP. |
| 4 | Expose Grafana + outputs | Grafana service as LoadBalancer/NodePort. Pulumi stack outputs: Grafana URL, admin user/password, frontend URL. |
| 5 | *(stretch)* Grafana dashboard | Provision a Guestbook dashboard via ConfigMap (`grafana_dashboard` label): request rates, Redis ops, pod CPU/memory. |
| 6 | Docs & submission | Finalize README (deploy steps, access URL, credentials), end-to-end verify, prep repo. |

## Key decisions

- **Language:** Pulumi Python (`pulumi` + `pulumi-kubernetes`), modeling the
  resources from the upstream `kubernetes-ts-guestbook` example.
- **Monitoring install:** `kube-prometheus-stack` Helm chart — the standard bundle that
  ships the Prometheus Operator (so `ServiceMonitor` CRDs exist), Grafana, node-exporter
  and kube-state-metrics in one release. Satisfies both the "ServiceMonitor" and
  "resource usage" requirements out of the box.
- **Guestbook metrics:** the stock PHP frontend does not expose Prometheus metrics, so
  "request/usage" metrics come from (a) pod CPU/memory via kube-state-metrics and
  (b) a Redis exporter sidecar/deployment for backend command counts.
- **Cluster:** local OrbStack Kubernetes (LoadBalancer services resolve on 127.0.0.1).
- **State backend:** Pulumi local login (`pulumi login --local`) — no Pulumi Cloud account required.
