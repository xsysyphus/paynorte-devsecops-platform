"""Testa cada regra das políticas com a CLI oficial do Kyverno.

Parte de um pod válido, aplica uma única violação e exige que só a política esperada o rejeite. Assim, uma regra
que parou de funcionar não fica escondida pela rejeição de outra.
"""

import copy
import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
POLICIES = sorted(
    path for path in (ROOT / "kyverno" / "policies").glob("*.yaml")
    if path.name != "kustomization.yaml"
)  # fmt: skip
DIGEST = "@sha256:" + "a" * 64
APP = f"ghcr.io/xsysyphus/paynorte-payments-api{DIGEST}"
LAB = f"paynorte-registry.localhost:5000/paynorte-payments-api{DIGEST}"
POSTGRES = f"docker.io/library/postgres:18-alpine{DIGEST}"
Spec = dict[str, Any]


def valid_spec() -> Spec:
    container = {
        "name": "app",
        "image": APP,
        "resources": {"requests": {"cpu": "1", "memory": "1Mi"}, "limits": {"cpu": "1", "memory": "1Mi"}},
        "securityContext": {
            "allowPrivilegeEscalation": False,
            "readOnlyRootFilesystem": True,
            "capabilities": {"drop": ["ALL"]},
        },
    }
    return {
        "automountServiceAccountToken": False,
        "securityContext": {"runAsNonRoot": True, "runAsUser": 65532, "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [container],
        "initContainers": [copy.deepcopy(container) | {"name": "init"}],
    }


def put(path: str, value: Any) -> Callable[[Spec], None]:
    """Altera um campo. ``None`` remove o campo."""

    def change(spec: Spec) -> None:
        node: Any = spec
        *parents, last = [int(part) if part.isdigit() else part for part in path.split("/")]
        for part in parents:
            node = node.setdefault(part, {}) if isinstance(node, dict) else node[part]
        if value is None:
            del node[last]
        else:
            node[last] = value

    return change


CONTEXT = "containers/0/securityContext"
INIT = "initContainers/0/securityContext"
VIOLATIONS: list[tuple[str, str, Callable[[Spec], None]]] = [
    ("privileged", "disallow-privileged", put(f"{CONTEXT}/privileged", True)),
    ("init-privileged", "disallow-privileged", put(f"{INIT}/privileged", True)),
    ("host-network", "disallow-privileged", put("hostNetwork", True)),
    ("host-pid", "disallow-privileged", put("hostPID", True)),
    ("host-ipc", "disallow-privileged", put("hostIPC", True)),
    ("host-path", "disallow-privileged", put("volumes", [{"name": "host", "hostPath": {"path": "/"}}])),
    ("host-port", "disallow-privileged", put("containers/0/ports", [{"containerPort": 1, "hostPort": 1}])),
    ("pod-non-root-missing", "require-non-root", put("securityContext/runAsNonRoot", None)),
    ("container-overrides-non-root", "require-non-root", put(f"{CONTEXT}/runAsNonRoot", False)),
    ("pod-uid-zero", "require-non-root", put("securityContext/runAsUser", 0)),
    ("container-uid-zero", "require-non-root", put(f"{CONTEXT}/runAsUser", 0)),
    ("init-uid-zero", "require-non-root", put(f"{INIT}/runAsUser", 0)),
    ("escalation-missing", "require-hardening", put(f"{CONTEXT}/allowPrivilegeEscalation", None)),
    ("escalation", "require-hardening", put(f"{INIT}/allowPrivilegeEscalation", True)),
    ("writable-root", "require-hardening", put(f"{CONTEXT}/readOnlyRootFilesystem", None)),
    ("no-drop", "require-hardening", put(f"{CONTEXT}/capabilities", None)),
    ("partial-drop", "require-hardening", put(f"{CONTEXT}/capabilities/drop", ["NET_RAW"])),
    ("added-capability", "require-hardening", put(f"{CONTEXT}/capabilities/add", ["NET_ADMIN"])),
    ("seccomp-missing", "require-hardening", put("securityContext/seccompProfile", None)),
    ("seccomp-override", "require-hardening", put(f"{CONTEXT}/seccompProfile", {"type": "Unconfined"})),
    ("token-mounted", "require-hardening", put("automountServiceAccountToken", True)),
    ("token-default", "require-hardening", put("automountServiceAccountToken", None)),
    ("no-resources", "require-resources", put("containers/0/resources", None)),
    ("no-memory-limit", "require-resources", put("containers/0/resources/limits/memory", None)),
    ("no-cpu-request", "require-resources", put("initContainers/0/resources/requests/cpu", None)),
    ("tag-only", "restrict-images", put("containers/0/image", "ghcr.io/xsysyphus/paynorte-payments-api:1.0")),
    ("no-tag", "restrict-images", put("containers/0/image", "ghcr.io/xsysyphus/paynorte-payments-api")),
    ("other-owner", "restrict-images", put("containers/0/image", f"ghcr.io/outro/paynorte-payments-api{DIGEST}")),
    ("unknown-name", "restrict-images", put("containers/0/image", f"ghcr.io/xsysyphus/paynorte-outra{DIGEST}")),
    ("prefix", "restrict-images", put("containers/0/image", f"malicioso.example/{APP}")),
    ("lookalike", "restrict-images", put("containers/0/image", APP.replace("ghcr.io", "ghcrXio"))),
    ("suffix", "restrict-images", put("containers/0/image", f"{APP}0")),
    ("short-digest", "restrict-images", put("containers/0/image", APP[:-1])),
    ("init-image", "restrict-images", put("initContainers/0/image", "nginx")),
]


def manifest(name: str, spec: Spec, kind: str = "Pod", namespace: str = "paynorte-prd") -> Spec:
    metadata = {"name": name, "namespace": namespace}
    template = {"metadata": {"labels": {"app": name}}, "spec": spec}
    workload = {"selector": {"matchLabels": {"app": name}}, "template": template}
    if kind == "Pod":
        return {"apiVersion": "v1", "kind": kind, "metadata": metadata, "spec": spec}
    if kind == "CronJob":
        job = {"schedule": "0 0 * * *", "jobTemplate": {"spec": {"template": template}}}
        return {"apiVersion": "batch/v1", "kind": kind, "metadata": metadata, "spec": job}
    group = "batch/v1" if kind == "Job" else "apps/v1"
    return {"apiVersion": group, "kind": kind, "metadata": metadata, "spec": workload}


def rejected_by(folder: Path, resources: list[Spec]) -> dict[str, set[str]]:
    """Devolve, por recurso, as políticas que o rejeitaram."""
    namespaces = [
        {"name": f"paynorte-{env}", "labels": {"paynorte.io/policy": "enforced", "paynorte.io/environment": env}}
        for env in ("dev", "hml", "prd")
    ]
    values = {"apiVersion": "cli.kyverno.io/v1alpha1", "kind": "Values", "namespaceSelector": namespaces}
    (folder / "values.yaml").write_text(json.dumps(values), encoding="utf-8")
    text = "\n---\n".join(json.dumps(resource) for resource in resources)
    (folder / "resources.yaml").write_text(text, encoding="utf-8")
    command = ["kyverno", "apply", *map(str, POLICIES), "--resource", str(folder / "resources.yaml")]
    result = subprocess.run(  # noqa: S603
        [*command, "-f", str(folder / "values.yaml")], capture_output=True, text=True, check=False, timeout=120
    )
    output = result.stdout + result.stderr
    totals = re.search(r"pass: (\d+), fail: (\d+), warn: (\d+), error: (\d+)", output)
    assert totals, output
    assert totals[4] == "0", output
    assert int(totals[1]) + int(totals[2]) > 0 or not any(
        resource["metadata"]["namespace"].startswith("paynorte-") for resource in resources
    ), "nenhuma política foi avaliada"
    failures: dict[str, set[str]] = {}
    for policy, resource in re.findall(r"^policy (\S+) -> resource \S+/([a-z0-9-]+) failed", output, flags=re.M):
        failures.setdefault(resource, set()).add(policy)
    return failures


@pytest.fixture(scope="module")
def results(tmp_path_factory: pytest.TempPathFactory) -> dict[str, set[str]]:
    resources = []
    for name, _, change in VIOLATIONS:
        spec = valid_spec()
        change(spec)
        resources.append(manifest(name, spec))
    return rejected_by(tmp_path_factory.mktemp("kyverno"), resources)


@pytest.mark.parametrize(("name", "policy"), [(name, policy) for name, policy, _ in VIOLATIONS])
def test_each_violation_is_rejected_only_by_the_right_policy(
    results: dict[str, set[str]], name: str, policy: str
) -> None:
    assert results.get(name) == {policy}


def test_valid_workloads_are_accepted(tmp_path: Path) -> None:
    kinds = ("Pod", "Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob")
    assert rejected_by(tmp_path, [manifest(f"ok-{kind.lower()}", valid_spec(), kind) for kind in kinds]) == {}


@pytest.mark.parametrize("kind", ["Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob"])
def test_controllers_are_checked_before_creating_pods(tmp_path: Path, kind: str) -> None:
    spec = valid_spec()
    spec["containers"][0]["securityContext"]["privileged"] = True
    assert rejected_by(tmp_path, [manifest("ruim", spec, kind)]) == {"ruim": {"disallow-privileged"}}


@pytest.mark.parametrize(
    ("namespace", "image", "accepted"),
    [
        ("paynorte-dev", LAB, True),
        ("paynorte-dev", POSTGRES, True),
        ("paynorte-hml", LAB, False),
        ("paynorte-prd", LAB, False),
        ("paynorte-prd", POSTGRES, False),
        ("paynorte-prd", APP, True),
    ],
)
def test_lab_images_are_accepted_only_in_dev(tmp_path: Path, namespace: str, image: str, accepted: bool) -> None:
    spec = valid_spec()
    spec["containers"][0]["image"] = image
    expected = {} if accepted else {"imagem": {"restrict-images"}}
    assert rejected_by(tmp_path, [manifest("imagem", spec, namespace=namespace)]) == expected


def test_policies_apply_only_to_labeled_namespaces(tmp_path: Path) -> None:
    spec = valid_spec()
    spec["hostNetwork"] = True
    assert rejected_by(tmp_path, [manifest("sistema", spec, namespace="kube-system")]) == {}


def test_policies_use_the_supported_api_deny_and_fail_closed() -> None:
    # a assinatura depende do registro e é testada no cluster, por scripts/lab/signature.sh
    files = [*POLICIES, ROOT / "kyverno" / "lab" / "verify-signatures.yaml"]
    assert len(POLICIES) == 6
    for path in files:
        text = path.read_text(encoding="utf-8")
        # o Kyverno 1.20 não executa mais kyverno.io/v1 ClusterPolicy
        assert "apiVersion: policies.kyverno.io/v1\n" in text, path.name
        assert "validationActions: [Deny]" in text, path.name
        assert "failurePolicy: Fail" in text, path.name
    listed = (ROOT / "kyverno" / "policies" / "kustomization.yaml").read_text(encoding="utf-8")
    assert all(path.name in listed for path in POLICIES)
