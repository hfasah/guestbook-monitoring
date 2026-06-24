"""Composes the full stack:
  Phase 1   — base Guestbook (Redis leader/follower + PHP frontend).
  Phases 2-5 — Prometheus + Grafana monitoring, Redis exporter + ServiceMonitor,
               Grafana exposed via NodePort, and a provisioned dashboard.
"""
import pulumi

from guestbook import Guestbook
from monitoring import Monitoring

config = pulumi.Config()
# "LoadBalancer" works on OrbStack / cloud clusters; use "NodePort" on bare minikube.
service_type = config.get("serviceType") or "LoadBalancer"
# Grafana admin password — override with: pulumi config set --secret grafanaPassword <pw>
grafana_password = config.get("grafanaPassword") or "admin"
# How to expose Grafana. NodePort is the reliable local default; "LoadBalancer" on cloud.
grafana_service_type = config.get("grafanaServiceType") or "NodePort"

guestbook = Guestbook("guestbook", service_type=service_type)

monitoring = Monitoring(
    "monitoring",
    grafana_admin_password=grafana_password,
    grafana_service_type=grafana_service_type,
    app_namespace="default",
)

# --- Stack outputs ----------------------------------------------------------
pulumi.export("frontendUrl", guestbook.frontend_url)
pulumi.export("grafanaUrl", monitoring.grafana_url)
pulumi.export("grafanaAdminUser", monitoring.grafana_admin_user)
pulumi.export("grafanaAdminPassword", monitoring.grafana_admin_password)
