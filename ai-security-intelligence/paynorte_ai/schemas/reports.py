"""Relatórios devolvidos pela API: análise do modelo já validada, mais os fatos copiados da entrada."""

from typing import Annotated, Literal

from pydantic import Field

from paynorte_ai.schemas.common import AgentId, EvidenceRef, Strict
from paynorte_ai.schemas.model_output import (
    ArchitectureItem,
    ControlItem,
    IncidentOutput,
    SuggestedAction,
    VulnerabilityItem,
)


class VulnerabilityFinding(VulnerabilityItem):
    vulnerability_id: str
    component: str
    installed_version: str | None
    fixed_version: str | None
    original_severity: str
    references: list[str]
    priority_raised_by_policy: bool


class ControlAssessment(ControlItem):
    control_id: str
    control_title: str
    document_reference: str | None
    status_lowered_by_policy: bool


class ArchitectureFinding(ArchitectureItem):
    reference: str


class ProposedAction(SuggestedAction):
    requires_human_approval: Literal[True] = True


class IncidentDetails(IncidentOutput):
    incident_id: str
    suggested_actions: list[ProposedAction]  # type: ignore[assignment]


class Coverage(Strict):
    """Mostra o que o modelo não viu ou não avaliou, para a ausência de achado não parecer segurança."""

    documents: int
    evidence_total: int
    evidence_sent: int
    not_analyzed: list[EvidenceRef]
    truncated: bool


class BaseReport(Strict):
    """As marcas de consultivo são constantes do serviço. O modelo não escreve nestes campos."""

    advisory_only: Literal[True] = True
    gate_effect: Literal["none"] = "none"
    human_review_required: Literal[True] = True
    coverage: Coverage
    evidence: dict[str, str]
    injection_indicators: list[str]
    redactions: int


class VulnerabilityReport(BaseReport):
    agent: Literal[AgentId.VULNERABILITY] = AgentId.VULNERABILITY
    summary: str
    findings: list[VulnerabilityFinding]


class AuditReport(BaseReport):
    agent: Literal[AgentId.AUDIT] = AgentId.AUDIT
    compliance_statement: Literal["not-issued"] = "not-issued"
    summary: str
    controls: list[ControlAssessment]


class ArchitectureReport(BaseReport):
    agent: Literal[AgentId.ARCHITECTURE] = AgentId.ARCHITECTURE
    summary: str
    findings: list[ArchitectureFinding]


class IncidentReport(BaseReport):
    agent: Literal[AgentId.INCIDENT] = AgentId.INCIDENT
    incident: IncidentDetails


Report = Annotated[
    VulnerabilityReport | AuditReport | ArchitectureReport | IncidentReport, Field(discriminator="agent")
]
