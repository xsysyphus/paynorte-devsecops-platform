import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest
from azure.core.exceptions import ClientAuthenticationError

from paynorte_ai.config import Settings
from paynorte_ai.errors import FoundryRejectedError, FoundryUnavailableError, ModelOutputRejectedError
from paynorte_ai.integrations import foundry
from paynorte_ai.integrations.foundry import FoundryRunner, build_credential, load_lock
from paynorte_ai.schemas.common import AgentId

REQUEST = httpx.Request("POST", "https://recurso.services.ai.azure.com")


class FakeResponses:
    def __init__(self) -> None:
        self.reply: Any = None
        self.call: dict[str, Any] = {}

    def create(self, **call: Any) -> Any:
        self.call = call
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def responses(monkeypatch: pytest.MonkeyPatch) -> FakeResponses:
    fake = FakeResponses()

    class FakeProject:
        def __init__(self, **_: Any) -> None:
            pass

        def get_openai_client(self, **options: Any) -> Any:
            assert options == {"max_retries": 0}
            return SimpleNamespace(responses=fake)

    monkeypatch.setattr(foundry, "AIProjectClient", FakeProject)
    return fake


@pytest.fixture
def foundry_runner(responses: FakeResponses, make_settings: Callable[..., Settings]) -> FoundryRunner:
    return FoundryRunner(make_settings())


def response(status: str = "completed", text: str = "{}", reason: str | None = None) -> Any:
    return SimpleNamespace(
        status=status,
        output_text=text,
        id="resp_1",
        model="modelo",
        incomplete_details=SimpleNamespace(reason=reason) if reason else None,
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
    )


def http_error(status: int, headers: dict[str, str] | None = None) -> openai.APIStatusError:
    reply = httpx.Response(status, headers=headers, request=REQUEST)
    return openai.APIStatusError("conteudo-sensivel", response=reply, body=None)


def test_calls_the_pinned_version_without_storing_or_tools(
    foundry_runner: FoundryRunner, responses: FakeResponses
) -> None:
    responses.reply = response()
    result = foundry_runner.run(AgentId.INCIDENT, "mensagem", 30)
    reference = responses.call["extra_body"]["agent_reference"]
    assert reference["name"] == "paynorte-incident-analyst"
    assert reference["version"] == result.agent_version
    assert responses.call["store"] is False
    assert responses.call["timeout"] == 30
    assert "tools" not in responses.call
    assert (result.input_tokens, result.output_tokens) == (10, 5)


@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_temporary_http_errors_can_be_retried(
    foundry_runner: FoundryRunner, responses: FakeResponses, status: int
) -> None:
    responses.reply = http_error(status, {"retry-after": "12"})
    with pytest.raises(FoundryUnavailableError) as error:
        foundry_runner.run(AgentId.AUDIT, "m", 30)
    assert error.value.retry_after == 12
    assert "conteudo-sensivel" not in str(error.value)


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_permanent_http_errors_are_not_retried(
    foundry_runner: FoundryRunner, responses: FakeResponses, status: int
) -> None:
    responses.reply = http_error(status)
    with pytest.raises(FoundryRejectedError):
        foundry_runner.run(AgentId.AUDIT, "m", 30)


@pytest.mark.parametrize(
    "failure",
    [
        openai.APITimeoutError(REQUEST),
        http_error(503, {"retry-after": "depois"}),
        ClientAuthenticationError("sem login"),
    ],
    ids=["timeout", "retry-after inválido", "sem identidade"],
)
def test_network_and_identity_failures(
    foundry_runner: FoundryRunner, responses: FakeResponses, failure: Exception
) -> None:
    responses.reply = failure
    with pytest.raises(FoundryUnavailableError) as error:
        foundry_runner.run(AgentId.AUDIT, "m", 30)
    assert error.value.retry_after is None


@pytest.mark.parametrize("reply", [response("incomplete", "{", "max_output_tokens"), response(text="")])
def test_incomplete_answer_is_refused(foundry_runner: FoundryRunner, responses: FakeResponses, reply: Any) -> None:
    responses.reply = reply
    with pytest.raises(ModelOutputRejectedError):
        foundry_runner.run(AgentId.AUDIT, "m", 30)


def test_committed_lock_matches_the_code_and_refuses_unpublished_changes(
    make_settings: Callable[..., Settings], tmp_path: Path
) -> None:
    path = make_settings().agents_lock
    assert load_lock(path).keys() == set(AgentId)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["agents"]["audit-compliance"]["fingerprint"] = "0" * 64
    changed = tmp_path / "lock.json"
    changed.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="audit-compliance"):
        load_lock(changed)


def test_only_identity_based_credentials_exist(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AZURE_TENANT_ID", "tenant")
    monkeypatch.setenv("AZURE_CLIENT_ID", "cliente")
    monkeypatch.setenv("AZURE_FEDERATED_TOKEN_FILE", str(tmp_path / "identidade"))
    for kind in ("azure-cli", "workload-identity", "managed-identity"):
        assert hasattr(build_credential(kind), "get_token")


def test_access_error_shows_the_missing_permission_without_account_ids(
    foundry_runner: FoundryRunner, responses: FakeResponses
) -> None:
    body = {
        "code": "PermissionDenied",
        "message": "The principal `0f6a2b1c-1111-2222-3333-444455556666` lacks the required data action "
        "`Microsoft.CognitiveServices/accounts/AIServices/agents/read`.",
    }
    responses.reply = openai.APIStatusError("negado", response=httpx.Response(403, request=REQUEST), body=body)
    with pytest.raises(FoundryRejectedError) as raised:
        foundry_runner.run(AgentId.VULNERABILITY, "m", 30)
    detail = str(raised.value)
    assert detail.startswith("HTTP 403 PermissionDenied: The principal `<id>` lacks the required data action")
    assert "AIServices/agents/read" in detail
    assert "0f6a2b1c" not in detail


def test_other_errors_never_copy_the_body_that_may_repeat_the_input(
    foundry_runner: FoundryRunner, responses: FakeResponses
) -> None:
    body = {"code": "content_filter", "message": "conteudo-sensivel da entrada"}
    responses.reply = openai.APIStatusError("x", response=httpx.Response(400, request=REQUEST), body=body)
    with pytest.raises(FoundryRejectedError) as raised:
        foundry_runner.run(AgentId.VULNERABILITY, "m", 30)
    assert str(raised.value) == "HTTP 400"
