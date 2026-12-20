#!/usr/bin/env python3
"""Asserts the hardening contract on the rendered k8s manifests.

Reads `kustomize build` output for k8s/base and fails (exit 1) when a
pod, container, Service or NetworkPolicy breaks it.
Needs kustomize on PATH and PyYAML; run it as
`uv run --with pyyaml python scripts/k8s-policy-check.py`.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILDS = ("k8s/base",)
POD_KINDS = ("Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob")


def render(path: str) -> list[dict]:
    """Renders a kustomize directory into a list of manifests.

    Args:
        path: Directory relative to the repo root.

    Returns:
        The parsed manifests.
    """
    out = subprocess.run(
        ["kustomize", "build", str(REPO_ROOT / path)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [doc for doc in yaml.safe_load_all(out) if doc]


def pod_template(doc: dict) -> dict | None:
    """Returns the pod template of a workload manifest, if it has one.

    Args:
        doc: A rendered manifest.

    Returns:
        The pod template dict, or None for a non-workload kind.
    """
    if doc["kind"] not in POD_KINDS:
        return None
    spec = doc["spec"]
    if doc["kind"] == "CronJob":
        spec = spec["jobTemplate"]["spec"]
    return spec["template"]


def workloads(docs: list[dict]) -> list[tuple[str, dict]]:
    """Returns each workload's name and pod template."""
    found = []
    for doc in docs:
        tpl = pod_template(doc)
        if tpl is not None:
            found.append((doc["metadata"]["name"], tpl))
    return found


def container_ports(containers: list[dict]) -> set[int | str | None]:
    """Returns every declared container port and port name."""
    ports: set[int | str | None] = set()
    for container in containers:
        for port in container.get("ports", []):
            ports.update({port["containerPort"], port.get("name")})
    return ports


def selects(selector: dict, labels: dict) -> bool:
    """Tells whether a label selector matches a label set.

    Args:
        selector: A matchLabels/matchExpressions selector, or a plain label map.
        labels: The labels of the pod template.

    Returns:
        True when every requirement holds; an empty selector matches all.
    """
    plain = selector.get("matchLabels", {} if "matchExpressions" in selector else selector)
    if any(labels.get(k) != v for k, v in plain.items()):
        return False

    for expr in selector.get("matchExpressions", []):
        value = labels.get(expr["key"])
        if expr["operator"] == "In" and value not in expr["values"]:
            return False
        if expr["operator"] == "NotIn" and value in expr["values"]:
            return False

    return True


def check_pod(name: str, tpl: dict) -> list[str]:
    """Checks pod-level and container-level hardening of one workload.

    Args:
        name: Workload name, for messages.
        tpl: The pod template.

    Returns:
        A list of violation messages.
    """
    errors = []
    spec = tpl["spec"]
    sec = spec.get("securityContext", {})
    if sec.get("runAsNonRoot") is not True:
        errors.append(f"{name}: pod runAsNonRoot is not true")
    if sec.get("seccompProfile", {}).get("type") != "RuntimeDefault":
        errors.append(f"{name}: pod seccompProfile is not RuntimeDefault")
    if spec.get("automountServiceAccountToken") is not False:
        errors.append(f"{name}: automountServiceAccountToken is not false")

    ports = container_ports(spec["containers"])

    for c in spec["containers"] + spec.get("initContainers", []):
        csec = c.get("securityContext", {})
        where = f"{name}/{c['name']}"
        if csec.get("allowPrivilegeEscalation") is not False:
            errors.append(f"{where}: allowPrivilegeEscalation is not false")
        if csec.get("readOnlyRootFilesystem") is not True:
            errors.append(f"{where}: readOnlyRootFilesystem is not true")
        if csec.get("capabilities", {}).get("drop") != ["ALL"]:
            errors.append(f"{where}: capabilities.drop is not [ALL]")

    for c in spec["containers"]:
        for probe in ("livenessProbe", "readinessProbe", "startupProbe"):
            probe_spec = c.get(probe, {})
            http_port = probe_spec.get("httpGet", {}).get("port")
            tcp_port = probe_spec.get("tcpSocket", {}).get("port")
            port = http_port or tcp_port
            if port is not None and port not in ports:
                errors.append(f"{name}/{c['name']}: {probe} port {port} is not a containerPort")

    return errors


def check_services(docs: list[dict]) -> list[str]:
    """Checks that every Service selects a workload and targets a real port.

    Args:
        docs: All rendered manifests of one build.

    Returns:
        A list of violation messages.
    """
    errors = []
    found = workloads(docs)
    for svc in (d for d in docs if d["kind"] == "Service"):
        name = svc["metadata"]["name"]
        selector = svc["spec"].get("selector", {})
        matched = [tpl for _, tpl in found if selects(selector, tpl["metadata"].get("labels", {}))]
        if not matched:
            errors.append(f"Service {name}: selector matches no workload")
            continue

        ports = set()
        for tpl in matched:
            ports |= container_ports(tpl["spec"]["containers"])

        for p in svc["spec"]["ports"]:
            target = p.get("targetPort", p["port"])
            if target not in ports:
                errors.append(f"Service {name}: targetPort {target} is not a containerPort")

    return errors


def check_policies(docs: list[dict]) -> list[str]:
    """Checks default-deny exists and every Service backend has an ingress policy.

    Args:
        docs: All rendered manifests of one build.

    Returns:
        A list of violation messages.
    """
    errors = []
    policies = [d for d in docs if d["kind"] == "NetworkPolicy"]
    if not any(
        p["spec"]["podSelector"] == {}
        and {"Ingress", "Egress"} <= set(p["spec"].get("policyTypes", []))
        and not p["spec"].get("ingress")
        and not p["spec"].get("egress")
        for p in policies
    ):
        errors.append("no default-deny NetworkPolicy (empty podSelector, Ingress+Egress)")

    ingress = [p for p in policies if "Ingress" in p["spec"].get("policyTypes", [])]
    by_name = dict(workloads(docs))

    for svc in (d for d in docs if d["kind"] == "Service"):
        selector = svc["spec"].get("selector", {})
        for wname, tpl in by_name.items():
            labels = tpl["metadata"].get("labels", {})
            if not selects(selector, labels):
                continue

            if not any(
                p["spec"]["podSelector"] != {} and selects(p["spec"]["podSelector"], labels)
                for p in ingress
            ):
                errors.append(
                    f"{wname}: behind Service {svc['metadata']['name']} but has no ingress policy"
                )

    return errors


def check_build(path: str) -> list[str]:
    """Runs every check against one kustomize build.

    Args:
        path: Directory relative to the repo root.

    Returns:
        A list of violation messages, each prefixed with the build path.
    """
    docs = render(path)
    errors = []

    for name, tpl in workloads(docs):
        errors += check_pod(name, tpl)

    errors += check_services(docs)
    errors += check_policies(docs)

    return [f"{path}: {e}" for e in errors]


def main() -> int:
    """Checks all builds and prints violations.

    Returns:
        0 when every build passes, 1 otherwise.
    """
    errors = []
    for path in BUILDS:
        errors += check_build(path)

    for e in errors:
        print(f"FAIL {e}", file=sys.stderr)

    if errors:
        return 1

    print(f"k8s-policy-check: OK ({len(BUILDS)} builds)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
