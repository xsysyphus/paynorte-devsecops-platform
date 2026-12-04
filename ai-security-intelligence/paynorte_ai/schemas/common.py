"""Tipos compartilhados do contrato de entrada e de saída."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class Strict(BaseModel):
    """Campo desconhecido é erro: o contrato não aceita dado a mais, nem do cliente nem do modelo."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class AgentId(StrEnum):
    VULNERABILITY = "vulnerability-intelligence"
    AUDIT = "audit-compliance"
    ARCHITECTURE = "architecture-advisor"
    INCIDENT = "incident-analyst"


class DocumentKind(StrEnum):
    TRIVY = "trivy-report"
    SEMGREP = "semgrep-report"
    GITLEAKS = "gitleaks-report"
    SBOM = "sbom-cyclonedx"
    CONTROL_MATRIX = "control-matrix"
    PIPELINE_EVIDENCE = "pipeline-evidence"
    DEPLOY_RECORD = "deploy-record"
    KUBERNETES = "kubernetes-manifest"
    DOCKERFILE = "dockerfile"
    WORKFLOW = "github-workflow"
    TERRAFORM = "terraform"
    ARCHITECTURE_DOC = "architecture-doc"
    APPLICATION_LOG = "application-log"
    HTTP_EVENT = "http-event"
    WAF_EVENT = "waf-event"
    ALERT = "alert"


ALLOWED_KINDS: dict[AgentId, frozenset[DocumentKind]] = {
    AgentId.VULNERABILITY: frozenset(
        {DocumentKind.TRIVY, DocumentKind.SEMGREP, DocumentKind.GITLEAKS, DocumentKind.SBOM}
    ),
    AgentId.AUDIT: frozenset(
        {
            DocumentKind.CONTROL_MATRIX,
            DocumentKind.PIPELINE_EVIDENCE,
            DocumentKind.DEPLOY_RECORD,
            DocumentKind.SBOM,
            DocumentKind.TRIVY,
            DocumentKind.SEMGREP,
            DocumentKind.GITLEAKS,
            DocumentKind.KUBERNETES,
            DocumentKind.APPLICATION_LOG,
        }
    ),
    AgentId.ARCHITECTURE: frozenset(
        {
            DocumentKind.KUBERNETES,
            DocumentKind.DOCKERFILE,
            DocumentKind.WORKFLOW,
            DocumentKind.TERRAFORM,
            DocumentKind.ARCHITECTURE_DOC,
        }
    ),
    AgentId.INCIDENT: frozenset(
        {DocumentKind.APPLICATION_LOG, DocumentKind.HTTP_EVENT, DocumentKind.WAF_EVENT, DocumentKind.ALERT}
    ),
}

MAX_DOCUMENTS = 12
MAX_DOCUMENT_CHARS = 2_000_000

# D1#F3: terceiro achado do documento 1. D2#L40: linha 40 do documento 2. D3#E1: agregado 1 do documento 3.
EvidenceRef = Annotated[
    str,
    StringConstraints(pattern=r"^D[1-9][0-9]?#[FLE][1-9][0-9]{0,5}$"),
    # a descrição vai no JSON Schema: o modo estrito do Foundry não aceita "pattern"
    Field(description="Somente o valor do campo ref de uma evidência, como D1#F3. Sem texto antes ou depois."),
]
Text = Annotated[str, StringConstraints(min_length=1, max_length=1_500)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=300)]
Severity = Literal["critical", "high", "medium", "low", "info"]
Risk = Literal["critical", "high", "medium", "low"]
Confidence = Literal["high", "medium", "low"]


class Document(Strict):
    """Conteúdo enviado no corpo. O serviço nunca lê caminho de arquivo nem URL indicados pelo cliente."""

    # sem cortar espaços: retirar linhas do início mudaria o número das linhas citadas
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=False)

    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,100}$")]
    kind: DocumentKind
    content: Annotated[str, Field(min_length=1, max_length=MAX_DOCUMENT_CHARS)]
