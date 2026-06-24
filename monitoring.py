"""Deploys kube-prometheus-stack (Prometheus Operator + Prometheus + Grafana +
node-exporter + kube-state-metrics) and wires the Guestbook into it: a Redis
exporter, a ServiceMonitor, a provisioned dashboard, and Grafana exposure."""
import os
from typing import Optional

import pulumi
from pulumi_kubernetes.apiextensions import CustomResource
from pulumi_kubernetes.apps.v1 import Deployment, DeploymentSpecArgs
from pulumi_kubernetes.core.v1 import (
    ConfigMap,
    ContainerArgs,
    ContainerPortArgs,
    EnvVarArgs,
    PodSpecArgs,
    PodTemplateSpecArgs,
    ResourceRequirementsArgs,
    Service,
    ServicePortArgs,
    ServiceSpecArgs,
)
from pulumi_kubernetes.helm.v3 import Release, ReleaseArgs, RepositoryOptsArgs
from pulumi_kubernetes.meta.v1 import LabelSelectorArgs, ObjectMetaArgs

RELEASE_NAME = "kps"
GRAFANA_NODE_PORT = 30080


class Monitoring(pulumi.ComponentResource):
    def __init__(
        self,
        name: str,
        grafana_admin_password: pulumi.Input[str],
        grafana_service_type: str = "NodePort",
        namespace: str = "monitoring",
        app_namespace: str = "default",
        opts: Optional[pulumi.ResourceOptions] = None,
    ):
        super().__init__("guestbook:monitoring:Monitoring", name, None, opts)
        child = pulumi.ResourceOptions(parent=self)
        ns = namespace
        app_ns = app_namespace

        # --- Phase 2: kube-prometheus-stack via Helm -------------------------
        stack = Release(
            RELEASE_NAME,
            ReleaseArgs(
                chart="kube-prometheus-stack",
                version="65.5.0",
                namespace=ns,
                create_namespace=True,
                repository_opts=RepositoryOptsArgs(
                    repo="https://prometheus-community.github.io/helm-charts"),
                timeout=600,
                values={
                    "grafana": {
                        "adminPassword": grafana_admin_password,
                        # Chart's own service stays ClusterIP; we expose Grafana via the
                        # dedicated NodePort service below.
                        "service": {"type": "ClusterIP"},
                        "sidecar": {"dashboards": {"enabled": True, "label": "grafana_dashboard"}},
                    },
                    "prometheus": {
                        "prometheusSpec": {
                            # Scrape every ServiceMonitor/PodMonitor regardless of release label.
                            "serviceMonitorSelectorNilUsesHelmValues": False,
                            "podMonitorSelectorNilUsesHelmValues": False,
                            "ruleSelectorNilUsesHelmValues": False,
                            "probeSelectorNilUsesHelmValues": False,
                        },
                    },
                },
            ),
            opts=child,
        )

        # --- Phase 3: Redis exporter for backend metrics ---------------------
        exporter_labels = {"app": "redis-exporter", "tier": "backend"}
        redis_exporter = Deployment(
            "redis-exporter",
            metadata=ObjectMetaArgs(name="redis-exporter", namespace=app_ns, labels=exporter_labels),
            spec=DeploymentSpecArgs(
                selector=LabelSelectorArgs(match_labels=exporter_labels),
                replicas=1,
                template=PodTemplateSpecArgs(
                    metadata=ObjectMetaArgs(labels=exporter_labels),
                    spec=PodSpecArgs(containers=[ContainerArgs(
                        name="redis-exporter",
                        image="oliver006/redis_exporter:v1.62.0-alpine",
                        env=[EnvVarArgs(name="REDIS_ADDR", value="redis://redis-leader:6379")],
                        ports=[ContainerPortArgs(name="metrics", container_port=9121)],
                        resources=ResourceRequirementsArgs(requests={"cpu": "50m", "memory": "50Mi"}),
                    )]),
                ),
            ),
            opts=child,
        )

        redis_exporter_service = Service(
            "redis-exporter",
            metadata=ObjectMetaArgs(name="redis-exporter", namespace=app_ns, labels=exporter_labels),
            spec=ServiceSpecArgs(
                ports=[ServicePortArgs(name="metrics", port=9121, target_port=9121)],
                selector=exporter_labels,
            ),
            opts=pulumi.ResourceOptions(parent=self, depends_on=[redis_exporter]),
        )

        # ServiceMonitor: tell Prometheus to scrape the Redis exporter.
        CustomResource(
            "redis-exporter-sm",
            api_version="monitoring.coreos.com/v1",
            kind="ServiceMonitor",
            metadata=ObjectMetaArgs(name="redis-exporter", namespace=app_ns,
                                    labels={"release": RELEASE_NAME}),
            spec={
                "selector": {"matchLabels": exporter_labels},
                "namespaceSelector": {"matchNames": [app_ns]},
                "endpoints": [{"port": "metrics", "interval": "15s", "path": "/metrics"}],
            },
            opts=pulumi.ResourceOptions(parent=self, depends_on=[stack, redis_exporter_service]),
        )

        # --- Phase 5 (stretch): provision a Grafana dashboard ----------------
        dashboard_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "dashboards", "guestbook.json")
        with open(dashboard_path, "r", encoding="utf-8") as fh:
            dashboard_json = fh.read()
        ConfigMap(
            "guestbook-dashboard",
            metadata=ObjectMetaArgs(name="guestbook-dashboard", namespace=ns,
                                    labels={"grafana_dashboard": "1"}),
            data={"guestbook.json": dashboard_json},
            opts=pulumi.ResourceOptions(parent=self, depends_on=[stack]),
        )

        # --- Phase 4: expose Grafana + resolve access details ----------------
        Service(
            "grafana-lb",
            metadata=ObjectMetaArgs(name="grafana-lb", namespace=ns),
            spec=ServiceSpecArgs(
                type=grafana_service_type,
                # Match the chart's Grafana pod by name only — the Helm release
                # name carries a random suffix, so we don't pin the instance label.
                selector={"app.kubernetes.io/name": "grafana"},
                ports=[ServicePortArgs(
                    name="http",
                    port=80,
                    target_port=3000,
                    node_port=GRAFANA_NODE_PORT if grafana_service_type == "NodePort" else None,
                )],
            ),
            opts=pulumi.ResourceOptions(parent=self, depends_on=[stack]),
        )

        # OrbStack/minikube/kind map NodePorts onto localhost.
        self.grafana_url = pulumi.Output.from_input(f"http://localhost:{GRAFANA_NODE_PORT}")
        self.grafana_admin_user = pulumi.Output.from_input("admin")
        self.grafana_admin_password = pulumi.Output.secret(grafana_admin_password)

        self.register_outputs({
            "grafana_url": self.grafana_url,
            "grafana_admin_user": self.grafana_admin_user,
            "grafana_admin_password": self.grafana_admin_password,
        })
