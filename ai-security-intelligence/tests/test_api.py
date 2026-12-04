import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from conftest import PRINCIPALS, FakeRunner, auth, output, principal, trivy, vulnerability_item
from fastapi.testclient import TestClient
from pydantic import ValidationError

from paynorte_ai.api.app import create_app
from paynorte_ai.config import Settings

VALID = output(items=[vulnerability_item()])
UNKNOWN = "00000000-0000-0000-0000-000000000000"


def body(**changes: Any) -> dict[str, Any]:
    document = trivy("CRITICAL").model_dump(mode="json")
    return {"agent": "vulnerability-intelligence", "documents": [document]} | changes


def submit(client: TestClient, user: str = "pipeline") -> dict[str, Any]:
    response = client.post("/v1/analyses", json=body(commit_sha="a" * 40), headers=auth(user))
    assert response.status_code == 202, response.text
    return wait(client, response.json()["analysis_ids"][0])


def wait(client: TestClient, analysis_id: str) -> dict[str, Any]:
    for _ in range(200):
        found: dict[str, Any] = client.get(f"/v1/analyses/{analysis_id}", headers=auth("leitor")).json()
        if found["status"] not in {"queued", "running"}:
            return found
        time.sleep(0.02)
    raise AssertionError("a análise não terminou")


def review(client: TestClient, analysis_id: str, user: str) -> int:
    payload = {"decision": "agree", "comment": "conferido com o relatório original"}
    return client.post(f"/v1/analyses/{analysis_id}/review", json=payload, headers=auth(user)).status_code


async def no_wait(_: float) -> None:
    return None


def test_full_flow_with_human_review_and_audit(client: TestClient, runner: FakeRunner) -> None:
    runner.replies = [VALID]
    result = submit(client)
    assert result["status"] == "succeeded"
    assert result["report"]["gate_effect"] == "none"
    assert result["report"]["findings"][0]["vulnerability_id"] == "CVE-2099-0001"
    assert result["review"] is None

    assert review(client, result["id"], "ana") == 403
    assert review(client, result["id"], "bia") == 201
    assert review(client, result["id"], "bia") == 409
    reviewed = wait(client, result["id"])
    assert reviewed["review"]["reviewer"] == "bia"
    assert reviewed["report"] == result["report"]

    events = client.get("/v1/audit/events", headers=auth("bia")).json()
    assert events[-1]["action"] == "analysis-reviewed"
    verification = client.get("/v1/audit/verification", headers=auth("bia")).json()
    assert (verification["valid"], verification["head"]) == (True, events[-1]["hash"])


def test_requester_cannot_review_own_analysis(client: TestClient, runner: FakeRunner) -> None:
    runner.replies = [VALID]
    result = submit(client)
    # simula alguém que mudou de papel depois de pedir a análise
    client.app.state.store._db.execute("UPDATE analysis SET requested_by = 'bia'")  # type: ignore[attr-defined]
    assert review(client, result["id"], "bia") == 403


def test_only_finished_analysis_can_be_reviewed(client: TestClient, runner: FakeRunner) -> None:
    runner.replies = ["{}"] * 3
    client.app.state.service._sleep = no_wait  # type: ignore[attr-defined]
    result = submit(client)
    assert result["status"] == "rejected"
    assert review(client, result["id"], "bia") == 409


def test_workflow_shares_the_correlation(client: TestClient, runner: FakeRunner) -> None:
    runner.replies = [VALID]
    payload = {"correlation_id": "execucao-123", "steps": [body()]}
    accepted = client.post("/v1/workflows", json=payload, headers=auth("ana")).json()
    wait(client, accepted["analysis_ids"][0])
    found = client.get("/v1/analyses?correlation_id=execucao-123", headers=auth("leitor")).json()
    assert [item["id"] for item in found] == accepted["analysis_ids"]
    repeated = client.post("/v1/workflows", json={"steps": [body(), body()]}, headers=auth("ana"))
    assert repeated.status_code == 422


@pytest.mark.parametrize("value", [None, "errado", "x" * 5_000], ids=["ausente", "errado", "longo"])
def test_every_v1_route_requires_a_valid_token(client: TestClient, value: str | None) -> None:
    headers = {"Authorization": f"Bearer {value}"} if value else {}
    checked = 0
    for path, methods in client.get("/openapi.json").json()["paths"].items():
        if path.startswith("/v1/"):
            for method in methods:
                url = path.replace("{analysis_id}", UNKNOWN)
                assert client.request(method, url, headers=headers, json={}).status_code == 401, (method, path)
                checked += 1
    assert checked == 8


def test_roles_are_enforced(client: TestClient) -> None:
    assert client.post("/v1/analyses", json=body(), headers=auth("leitor")).status_code == 403
    assert client.post("/v1/analyses", json=body(), headers=auth("bia")).status_code == 403
    assert client.get("/v1/audit/events", headers=auth("ana")).status_code == 403
    assert client.get(f"/v1/analyses/{UNKNOWN}", headers=auth("leitor")).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"agent": "agente-inventado"},
        {"documents": []},
        {"commit_sha": "main"},
        {"image_digest": "latest"},
        {"tools": ["shell"]},
        {"documents": [{"name": "../../fora", "kind": "dockerfile", "content": "conteudo-sensivel"}]},
        {"documents": [{"name": "a", "kind": "dockerfile", "path": "/caminho/local"}]},
    ],
)
def test_invalid_request_is_refused_without_echoing_content(client: TestClient, change: dict[str, Any]) -> None:
    response = client.post("/v1/analyses", json=body(**change), headers=auth("ana"))
    assert response.status_code == 422
    assert response.json()["code"] == "invalid-request"
    for value in ("conteudo-sensivel", "../../fora", "/caminho/local"):
        assert value not in response.text


def test_service_errors_have_stable_codes(client: TestClient) -> None:
    document = {"name": "Dockerfile", "kind": "dockerfile", "content": "FROM x"}
    response = client.post("/v1/analyses", json=body(documents=[document]), headers=auth("ana"))
    assert (response.status_code, response.json()["code"]) == (422, "invalid-input")


def test_body_limit_applies_with_and_without_content_length(
    make_settings: Callable[..., Settings], runner: FakeRunner
) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(20):
            yield b"x" * 1_000

    headers = auth("ana") | {"Content-Type": "application/json"}
    with TestClient(create_app(make_settings(max_body_bytes=10_000), runner)) as client:
        assert client.post("/v1/analyses", content=b"x" * 10_001, headers=headers).status_code == 413
        streamed = client.post("/v1/analyses", content=chunks(), headers=headers)
        assert (streamed.status_code, streamed.json()) == (413, {"code": "body-too-large"})


def test_security_headers_health_and_optional_docs(
    client: TestClient, make_settings: Callable[..., Settings], runner: FakeRunner
) -> None:
    response = client.get("/v1/agents", headers=auth("leitor"))
    assert response.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert client.get("/health/live").json() == client.get("/health/ready").json() == {"status": "up"}
    with TestClient(create_app(make_settings(docs_enabled=False), runner)) as closed:
        assert closed.get("/docs").status_code == closed.get("/openapi.json").status_code == 404


def test_configuration_refuses_unsafe_values(make_settings: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError, match="exclusiva de pessoas"):
        make_settings(principals=[*PRINCIPALS, principal("pipeline", "reviewer", "service")])
    for endpoint in ("http://recurso.services.ai.azure.com/api/projects/p", "https://malicioso.example/api/projects/p"):
        with pytest.raises(ValidationError):
            make_settings(foundry_endpoint=endpoint)
    with pytest.raises(ValidationError):
        make_settings(principals=[])
