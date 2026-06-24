"""The classic three-tier Guestbook: a Redis leader (writes), Redis followers
(reads) and a PHP frontend. Mirrors the Pulumi kubernetes guestbook example."""
from typing import Optional

import pulumi
from pulumi_kubernetes.apps.v1 import Deployment, DeploymentSpecArgs
from pulumi_kubernetes.core.v1 import (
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
from pulumi_kubernetes.meta.v1 import LabelSelectorArgs, ObjectMetaArgs


def _loadbalancer_url(status, hint: str) -> str:
    """Build an http URL from a Service's LoadBalancer ingress, else a hint."""
    ingress = None
    if status is not None:
        lb = getattr(status, "load_balancer", None)
        if lb is not None:
            ingress = getattr(lb, "ingress", None)
    if ingress:
        first = ingress[0]
        host = getattr(first, "ip", None) or getattr(first, "hostname", None)
        if host:
            return f"http://{host}"
    return hint


class Guestbook(pulumi.ComponentResource):
    def __init__(
        self,
        name: str,
        service_type: str = "LoadBalancer",
        namespace: Optional[str] = None,
        opts: Optional[pulumi.ResourceOptions] = None,
    ):
        super().__init__("guestbook:app:Guestbook", name, None, opts)
        child = pulumi.ResourceOptions(parent=self)

        # --- Redis leader (handles writes) -----------------------------------
        leader_labels = {"app": "redis", "role": "leader", "tier": "backend"}
        redis_leader = Deployment(
            "redis-leader",
            metadata=ObjectMetaArgs(name="redis-leader", namespace=namespace, labels=leader_labels),
            spec=DeploymentSpecArgs(
                selector=LabelSelectorArgs(match_labels=leader_labels),
                replicas=1,
                template=PodTemplateSpecArgs(
                    metadata=ObjectMetaArgs(labels=leader_labels),
                    spec=PodSpecArgs(containers=[ContainerArgs(
                        name="leader",
                        image="redis:6.0.5",
                        resources=ResourceRequirementsArgs(requests={"cpu": "100m", "memory": "100Mi"}),
                        ports=[ContainerPortArgs(container_port=6379)],
                    )]),
                ),
            ),
            opts=child,
        )

        self.redis_leader_service = Service(
            "redis-leader",
            metadata=ObjectMetaArgs(name="redis-leader", namespace=namespace, labels=leader_labels),
            spec=ServiceSpecArgs(
                ports=[ServicePortArgs(port=6379, target_port=6379)],
                selector=leader_labels,
            ),
            opts=pulumi.ResourceOptions(parent=self, depends_on=[redis_leader]),
        )

        # --- Redis follower (handles reads, replicates from the leader) -------
        follower_labels = {"app": "redis", "role": "follower", "tier": "backend"}
        redis_follower = Deployment(
            "redis-follower",
            metadata=ObjectMetaArgs(name="redis-follower", namespace=namespace, labels=follower_labels),
            spec=DeploymentSpecArgs(
                selector=LabelSelectorArgs(match_labels=follower_labels),
                replicas=2,
                template=PodTemplateSpecArgs(
                    metadata=ObjectMetaArgs(labels=follower_labels),
                    spec=PodSpecArgs(containers=[ContainerArgs(
                        name="follower",
                        # Google sample image that auto-replicates from `redis-leader`.
                        image="gcr.io/google_samples/gb-redis-follower:v2",
                        resources=ResourceRequirementsArgs(requests={"cpu": "100m", "memory": "100Mi"}),
                        ports=[ContainerPortArgs(container_port=6379)],
                    )]),
                ),
            ),
            opts=child,
        )

        self.redis_follower_service = Service(
            "redis-follower",
            metadata=ObjectMetaArgs(name="redis-follower", namespace=namespace, labels=follower_labels),
            spec=ServiceSpecArgs(
                ports=[ServicePortArgs(port=6379, target_port=6379)],
                selector=follower_labels,
            ),
            opts=pulumi.ResourceOptions(parent=self, depends_on=[redis_follower]),
        )

        # --- Frontend (PHP guestbook UI) -------------------------------------
        frontend_labels = {"app": "guestbook", "tier": "frontend"}
        frontend = Deployment(
            "frontend",
            metadata=ObjectMetaArgs(name="frontend", namespace=namespace, labels=frontend_labels),
            spec=DeploymentSpecArgs(
                selector=LabelSelectorArgs(match_labels=frontend_labels),
                replicas=3,
                template=PodTemplateSpecArgs(
                    metadata=ObjectMetaArgs(labels=frontend_labels),
                    spec=PodSpecArgs(containers=[ContainerArgs(
                        name="php-redis",
                        image="gcr.io/google-samples/gb-frontend:v5",
                        resources=ResourceRequirementsArgs(requests={"cpu": "100m", "memory": "100Mi"}),
                        env=[EnvVarArgs(name="GET_HOSTS_FROM", value="dns")],
                        ports=[ContainerPortArgs(container_port=80)],
                    )]),
                ),
            ),
            opts=child,
        )

        self.frontend_service = Service(
            "frontend",
            metadata=ObjectMetaArgs(name="frontend", namespace=namespace, labels=frontend_labels),
            spec=ServiceSpecArgs(
                type=service_type,
                ports=[ServicePortArgs(port=80, target_port=80)],
                selector=frontend_labels,
            ),
            opts=pulumi.ResourceOptions(parent=self, depends_on=[frontend]),
        )

        # Resolve a friendly URL from the LoadBalancer ingress when available.
        self.frontend_url = self.frontend_service.status.apply(
            lambda s: _loadbalancer_url(
                s, "pending — run `kubectl get svc frontend` for the address"))

        self.register_outputs({
            "frontend_url": self.frontend_url,
            "frontend_service": self.frontend_service,
            "redis_leader_service": self.redis_leader_service,
            "redis_follower_service": self.redis_follower_service,
        })
