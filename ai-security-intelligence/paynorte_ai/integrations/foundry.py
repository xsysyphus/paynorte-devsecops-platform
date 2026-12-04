"""Chamada aos agentes do Microsoft Foundry com Entra ID. Nenhuma chave de API é usada."""

import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import openai
from azure.ai.projects import AIProjectClient
from azure.core.credentials import TokenCredential
from azure.core.exceptions import AzureError
from azure.identity import AzureCliCredential, ManagedIdentityCredential, WorkloadIdentityCredential

from paynorte_ai.agents.definitions import SPECS
from paynorte_ai.config import Settings
from paynorte_ai.errors import FoundryRejectedError, FoundryUnavailableError, ModelOutputRejectedError
from paynorte_ai.schemas.common import AgentId

LOG = logging.getLogger(__name__)
_RETRYABLE_STATUS = frozenset({408, 409, 429})
# Em erro de acesso, a resposta traz o código e a permissão que faltou, sem repetir a entrada. Nos outros, só o status.
_ACCESS_STATUS = frozenset({401, 403, 404})
_GUID = re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b")


@dataclass(frozen=True)
class ModelResult:
    text: str
    response_id: str
    model: str
    agent_version: str
    input_tokens: int
    output_tokens: int


class AgentRunner(Protocol):
    """Porta usada pela orquestração. Nos testes, é trocada por uma implementação local."""

    def run(self, agent: AgentId, message: str, timeout: float) -> ModelResult: ...


@dataclass(frozen=True)
class PublishedAgent:
    name: str
    version: str
    fingerprint: str


def load_lock(path: Path) -> dict[AgentId, PublishedAgent]:
    """Lê as versões publicadas e recusa definição que mudou sem nova publicação."""
    data = json.loads(path.read_text(encoding="utf-8"))
    published = {AgentId(agent): PublishedAgent(**entry) for agent, entry in data["agents"].items()}
    outdated = [
        spec.id.value
        for spec in SPECS.values()
        if spec.id not in published or published[spec.id].fingerprint != spec.fingerprint()
    ]
    if outdated:
        raise ValueError(f"definição diferente da publicada: {outdated}. Rode python -m paynorte_ai.provision")
    return published


def build_credential(kind: str) -> TokenCredential:
    factories: Mapping[str, type[AzureCliCredential | WorkloadIdentityCredential | ManagedIdentityCredential]] = {
        "azure-cli": AzureCliCredential,
        "workload-identity": WorkloadIdentityCredential,
        "managed-identity": ManagedIdentityCredential,
    }
    return factories[kind]()


class FoundryRunner:
    def __init__(self, settings: Settings) -> None:
        self._published = load_lock(settings.agents_lock)
        self._max_output_tokens = settings.max_output_tokens
        project = AIProjectClient(endpoint=settings.foundry_endpoint, credential=build_credential(settings.identity))
        # as novas tentativas ficam na orquestração, que conhece o prazo total da análise
        self._client = project.get_openai_client(max_retries=0)

    def run(self, agent: AgentId, message: str, timeout: float) -> ModelResult:
        published = self._published[agent]
        try:
            response = self._client.responses.create(
                input=message,
                store=False,
                max_output_tokens=self._max_output_tokens,
                timeout=timeout,
                extra_body={
                    "agent_reference": {
                        "type": "agent_reference",
                        "name": published.name,
                        "version": published.version,
                    }
                },
            )
        except openai.APIStatusError as error:
            raise _translate(error) from error
        except (openai.APIConnectionError, AzureError) as error:
            # inclui timeout e falha ao obter o token do Entra ID
            raise FoundryUnavailableError(type(error).__name__) from error
        if response.status != "completed" or not response.output_text:
            reason = response.incomplete_details.reason if response.incomplete_details else "sem texto"
            raise ModelOutputRejectedError(f"resposta incompleta: {response.status}, {reason}")
        usage = response.usage
        return ModelResult(
            text=response.output_text,
            response_id=response.id,
            model=str(response.model),
            agent_version=published.version,
            input_tokens=usage.input_tokens if usage else 0,
            output_tokens=usage.output_tokens if usage else 0,
        )


def _translate(error: openai.APIStatusError) -> Exception:
    status = error.status_code
    detail = f"HTTP {status}"
    # fora dos erros de acesso, o corpo pode repetir a entrada e por isso não vai para o log
    if status in _ACCESS_STATUS:
        detail = f"{detail} {access_detail(error)}".rstrip()
    LOG.warning("o Foundry respondeu %s (request_id=%s)", detail, error.request_id)
    if status in _RETRYABLE_STATUS or status >= 500:
        return FoundryUnavailableError(detail, _retry_after(error))
    return FoundryRejectedError(detail)


def access_detail(error: openai.APIStatusError) -> str:
    """Código e mensagem de um erro de acesso, sem identificadores da conta."""
    body: dict[str, Any] = error.body if isinstance(error.body, dict) else {}
    nested = body.get("error")
    inner: dict[str, Any] = nested if isinstance(nested, dict) else body
    code = str(inner.get("code") or "")
    message = str(inner.get("message") or "")
    text = " ".join(f"{code}: {message}".strip(": ").split())
    return _GUID.sub("<id>", text)[:300]


def _retry_after(error: openai.APIStatusError) -> float | None:
    try:
        return max(0.0, float(error.response.headers["retry-after"]))
    except (KeyError, ValueError):
        return None
