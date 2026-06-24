# Guestbook + Monitoring (Pulumi)

The Pulumi Kubernetes [Guestbook example](https://github.com/pulumi/examples/blob/master/kubernetes-ts-guestbook/README.md)
extended with **Prometheus + Grafana** monitoring, all defined as **Python**
(Pulumi) infrastructure-as-code. Deploys with a single `pulumi up`.

> ✅ **Verified working (Python).** Deployed from scratch on a local OrbStack
> Kubernetes cluster (`pulumi destroy` → `pulumi up` = **15 resources created**):
> the frontend returns HTTP 200, Grafana is healthy, Prometheus scrapes the Redis
> exporter via the ServiceMonitor (`redis_commands_processed_total`), and the
> "Guestbook Overview" dashboard is auto-provisioned.

**What you get**

- The classic three-tier Guestbook (Redis leader/follower + PHP frontend).
- `kube-prometheus-stack` (Prometheus Operator, Prometheus, Grafana, node-exporter,
  kube-state-metrics) deployed via Helm.
- A **Redis exporter** + a Prometheus **ServiceMonitor** scraping Guestbook backend
  metrics (commands processed, connections, keyspace).
- Pod **CPU / memory** for the Guestbook pods via kube-state-metrics + cAdvisor.
- Grafana exposed via **NodePort** with the access URL and admin credentials emitted
  as Pulumi stack outputs.
- A pre-provisioned **"Guestbook Overview"** Grafana dashboard.

See [`PLAN.md`](./PLAN.md) for the phased build plan and architecture diagram.

## Architecture

```mermaid
flowchart LR
    user((User / Browser))

    subgraph appNs["namespace: default — Guestbook"]
        fe["frontend (PHP)<br/>Deployment ×3<br/>Svc: LoadBalancer :80"]
        leader["redis-leader<br/>(writes)"]
        follower["redis-follower ×2<br/>(reads)"]
        exporter["redis-exporter<br/>/metrics :9121"]
        sm["ServiceMonitor<br/>redis-exporter"]
    end

    subgraph monNs["namespace: monitoring — kube-prometheus-stack"]
        prom["Prometheus<br/>(Operator-managed)"]
        graf["Grafana<br/>Svc: NodePort :30080"]
        ksm["kube-state-metrics<br/>+ node-exporter"]
    end

    user -->|HTTP :80| fe
    user -->|HTTP :30080| graf

    fe -->|writes| leader
    fe -->|reads| follower
    leader -->|replicates| follower
    exporter -->|RESP| leader

    sm -. discovers .-> exporter
    prom -. selects .-> sm
    prom -->|scrape /metrics| exporter
    prom -->|scrape| ksm
    graf -->|PromQL| prom
```

- The **frontend** is exposed via LoadBalancer; **Grafana** via NodePort.
- The **Redis exporter** turns Redis backend state into Prometheus metrics; a
  **ServiceMonitor** tells the Prometheus Operator to scrape it.
- **Grafana** reads from Prometheus and renders the provisioned dashboard below.

> The diagram above is verified to render on GitHub by
> [`scripts/verify_mermaid.py`](scripts/verify_mermaid.py) (drives a headless
> browser, scrolls the block into view, and asserts the enriched `flowchart-v2`
> SVG and all node labels). Rendered result: [`docs/architecture-rendered.png`](docs/architecture-rendered.png).

## Dashboard

The pre-provisioned **Guestbook Overview** dashboard in Grafana:

![Guestbook Overview Grafana dashboard](docs/grafana-dashboard.png)

## Grafana access details

| | |
|---|---|
| **URL** | http://localhost:30080 |
| **Username** | `admin` |
| **Password** | `admin` *(override with `pulumi config set --secret grafanaPassword <pw>`)* |

These are also Pulumi stack outputs:

```bash
pulumi stack output grafanaUrl
pulumi stack output grafanaAdminUser
pulumi stack output grafanaAdminPassword --show-secrets
pulumi stack output frontendUrl
```

> On OrbStack/minikube/kind, NodePort services are reachable on `localhost`. The
> Guestbook frontend is exposed as a LoadBalancer (`frontendUrl`, e.g. `http://192.168.139.2`).

## Prerequisites

| Tool | Notes |
|------|-------|
| [Pulumi CLI](https://www.pulumi.com/docs/install/) | `brew install pulumi` |
| Python 3.9+ / `venv` | runtime for the Pulumi program |
| `kubectl` + a cluster | local **OrbStack** (used here), minikube, kind, or cloud |
| `helm` | the provider uses it for the `kube-prometheus-stack` chart |

## Deploy

```bash
cd guestbook-monitoring
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Use the local filesystem for Pulumi state (no Pulumi Cloud account needed).
pulumi login --local
export PULUMI_CONFIG_PASSPHRASE=""        # local stacks need a passphrase; empty is fine for dev

pulumi stack init dev                     # first time only
pulumi config set serviceType LoadBalancer        # frontend exposure ("NodePort" on bare minikube)
pulumi config set grafanaServiceType NodePort     # Grafana exposure ("LoadBalancer" on cloud)

pulumi up
```

The first run pulls the monitoring images and can take several minutes. When it
finishes, Pulumi prints the outputs above. Open `grafanaUrl`, log in with
`admin`/`admin`, and find **Dashboards → Guestbook Overview**.

### Generate traffic to see metrics move

```bash
FRONTEND=$(pulumi stack output frontendUrl)
for i in $(seq 1 50); do curl -s -o /dev/null "$FRONTEND/"; done
```

The Redis command-rate and client panels will react within ~15s (the scrape interval).

## Verify Guestbook metrics are scraped by Prometheus

The Redis exporter exposes Guestbook backend metrics, and a **ServiceMonitor**
(`monitoring.coreos.com/v1`) tells the Prometheus Operator to scrape it. To confirm
the pipeline end-to-end:

```bash
# The Prometheus pod name carries a Helm-release suffix — look it up by label.
PROM=$(kubectl -n monitoring get pod -l app.kubernetes.io/name=prometheus \
  -o jsonpath='{.items[0].metadata.name}')

# 1) Is Prometheus successfully scraping the redis-exporter target?
#    A result value of "1" means the target is UP (being scraped).
kubectl -n monitoring exec "$PROM" -c prometheus -- \
  wget -qO- 'http://localhost:9090/api/v1/query?query=up{job="redis-exporter"}'

# 2) Are the Guestbook backend metrics actually present in Prometheus?
kubectl -n monitoring exec "$PROM" -c prometheus -- \
  wget -qO- 'http://localhost:9090/api/v1/query?query=redis_commands_processed_total'

# 3) Confirm the scrape pool comes from our ServiceMonitor (default/redis-exporter):
kubectl -n monitoring exec "$PROM" -c prometheus -- \
  wget -qO- 'http://localhost:9090/api/v1/targets?state=active' | grep -o 'serviceMonitor/default/redis-exporter/0'
```

Prefer the UI? Port-forward Prometheus and open the **Targets** page:

```bash
kubectl -n monitoring port-forward "$PROM" 9090:9090
# Browse http://localhost:9090/targets and find serviceMonitor/default/redis-exporter — State: UP
```

Grafana itself:

```bash
curl -s -u admin:admin http://localhost:30080/api/health        # {"database":"ok",...}
```

## Tear down

```bash
pulumi destroy --yes
```

## What's exposed as metrics

The **Guestbook Overview** dashboard shows:

| Panel | Source | Query |
|-------|--------|-------|
| Redis commands processed (request rate) | redis_exporter → ServiceMonitor | `sum(rate(redis_commands_processed_total[5m]))` |
| Redis connected clients | redis_exporter | `sum(redis_connected_clients)` |
| Redis memory used (backend resource usage) | redis_exporter | `sum(redis_memory_used_bytes)` |
| Redis keys stored (guestbook entries) | redis_exporter | `sum(redis_db_keys)` |

> The stock PHP frontend does not expose Prometheus metrics, so request/usage
> metrics come from the Redis backend exporter (which we deploy + scrape via a
> ServiceMonitor).
>
> **Pod CPU/memory:** `kube-prometheus-stack` also scrapes the kubelet's cAdvisor
> endpoint, so per-pod CPU/memory (`container_cpu_usage_seconds_total`,
> `container_memory_working_set_bytes`) are available on any standard cluster.
> The current OrbStack build stopped emitting those cAdvisor series, so the
> dashboard uses the always-available Redis exporter metrics above for resource
> usage instead.

## Project layout

```
guestbook-monitoring/
├── Pulumi.yaml             # Pulumi project metadata (python runtime)
├── __main__.py             # entry point — composes Guestbook + Monitoring
├── guestbook.py            # Redis leader/follower + PHP frontend component
├── monitoring.py           # kube-prometheus-stack + redis exporter + ServiceMonitor + Grafana
├── dashboards/
│   └── guestbook.json       # provisioned Grafana dashboard
├── requirements.txt        # pulumi, pulumi-kubernetes
├── PLAN.md                 # phased build plan + architecture
└── README.md
```
