import hashlib
import json
import secrets
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from paynorte_ai.api.app import create_app
from paynorte_ai.config import Settings
from paynorte_ai.integrations.foundry import ModelResult
from paynorte_ai.schemas.common import AgentId, Document, DocumentKind

# gerados a cada execução: nenhuma credencial fica escrita no repositório
ACCESS = {name: secrets.token_urlsafe(24) for name in ("pipeline", "ana", "bia", "leitor")}


def principal(name: str, role: str, kind: str) -> dict[str, str]:
    digest = hashlib.sha256(ACCESS[name].encode()).hexdigest()
    return {"name": name, "role": role, "kind": kind, "token_sha256": digest}


PRINCIPALS = [
    principal("pipeline", "analyst", "service"),
    principal("ana", "analyst", "human"),
    principal("bia", "reviewer", "human"),
    principal("leitor", "reader", "human"),
]


class FakeRunner:
    """Devolve, em ordem, textos ou erros definidos pelo teste e guarda o que foi enviado."""

    def __init__(self) -> None:
        self.replies: list[str | Exception] = []
        self.messages: list[str] = []

    def run(self, agent: AgentId, message: str, timeout: float) -> ModelResult:
        self.messages.append(message)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ModelResult(reply, "resp_teste", "modelo-teste", "1", 100, 50)


@pytest.fixture
def make_settings(tmp_path: Path) -> Callable[..., Settings]:
    def build(**changes: Any) -> Settings:
        values: dict[str, Any] = {
            "foundry_endpoint": "https://recurso.services.ai.azure.com/api/projects/projeto",
            "principals": PRINCIPALS,
            "database": tmp_path / "analyses.db",
            "metrics_port": 0,
        }
        return Settings(**(values | changes))

    return build


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def client(make_settings: Callable[..., Settings], runner: FakeRunner) -> Iterator[TestClient]:
    with TestClient(create_app(make_settings(), runner)) as test_client:
        yield test_client


def auth(name: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {ACCESS[name]}"}


def trivy(*severities: str) -> Document:
    vulnerabilities = [
        {
            "VulnerabilityID": f"CVE-2099-{number:04d}",
            "PkgName": "exemplo:lib",
            "InstalledVersion": "1.0",
            "FixedVersion": "1.1",
            "Severity": severity,
            "Title": "falha de exemplo",
            "PrimaryURL": f"https://avd.aquasec.com/nvd/cve-2099-{number:04d}",
        }
        for number, severity in enumerate(severities, start=1)
    ]
    report = {"Results": [{"Target": "app.jar", "Vulnerabilities": vulnerabilities}]}
    return Document(name="trivy.json", kind=DocumentKind.TRIVY, content=json.dumps(report))


def vulnerability_item(ref: str = "D1#F1", **changes: Any) -> dict[str, Any]:
    return {
        "finding_ref": ref,
        "recommended_priority": "P1",
        "exposure": "unknown",
        "justification": "justificativa",
        "impact": "impacto",
        "recommendation": "atualizar para 1.1",
        "potential_false_positive": False,
        "false_positive_rationale": None,
        "confidence": "medium",
    } | changes


def output(**values: Any) -> str:
    return json.dumps({"summary": "resumo"} | values)
