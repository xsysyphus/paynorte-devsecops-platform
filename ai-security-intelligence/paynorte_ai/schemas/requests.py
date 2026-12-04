"""Pedidos e respostas da API."""

from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, model_validator

from paynorte_ai.schemas.common import MAX_DOCUMENTS, AgentId, Document, Strict
from paynorte_ai.schemas.reports import Report

CorrelationId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{8,64}$")]
CommitSha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
ImageDigest = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]


class AnalysisRequest(Strict):
    agent: AgentId
    commit_sha: CommitSha | None = None
    image_digest: ImageDigest | None = None
    documents: Annotated[list[Document], Field(min_length=1, max_length=MAX_DOCUMENTS)]


class SubmitRequest(AnalysisRequest):
    correlation_id: CorrelationId | None = None


class WorkflowRequest(Strict):
    """Análises executadas em sequência, na ordem enviada, com a mesma correlação."""

    correlation_id: CorrelationId | None = None
    steps: Annotated[list[AnalysisRequest], Field(min_length=1, max_length=4)]

    @model_validator(mode="after")
    def unique_agents(self) -> "WorkflowRequest":
        agents = [step.agent for step in self.steps]
        if len(agents) != len(set(agents)):
            raise ValueError("cada agente pode aparecer uma vez por sequência")
        return self


class Accepted(Strict):
    correlation_id: str
    analysis_ids: list[str]


class ReviewRequest(Strict):
    """Opinião humana sobre a análise. Não existe decisão que libere pipeline ou deploy."""

    decision: Literal["agree", "disagree", "needs-more-evidence"]
    comment: Annotated[str, StringConstraints(min_length=10, max_length=2_000)]


class Review(Strict):
    reviewer: str
    decision: str
    comment: str
    created_at: str


class Analysis(Strict):
    id: str
    correlation_id: str
    agent: AgentId
    status: Literal["queued", "running", "succeeded", "failed", "rejected"]
    requested_by: str
    created_at: str
    finished_at: str | None
    commit_sha: str | None
    image_digest: str | None
    input_sha256: str
    documents: list[dict[str, str]]
    report: Report | None
    error_code: str | None
    # motivo da falha sem dado da entrada, como "HTTP 403 PermissionDenied: ..."
    error_detail: str | None = None
    model: str | None
    agent_version: str | None
    response_id: str | None
    input_tokens: int
    output_tokens: int
    attempts: int
    review: Review | None


class AgentInfo(Strict):
    id: AgentId
    title: str
    model: str
    accepts: list[str]
    tools: list[str]
    definition_sha256: str


class AuditEvent(Strict):
    seq: int
    created_at: str
    actor: str
    action: str
    analysis_id: str | None
    details: dict[str, Any]
    previous_hash: str
    hash: str


class AuditVerification(Strict):
    valid: bool
    events: int
    first_invalid_seq: int | None
    head: str
