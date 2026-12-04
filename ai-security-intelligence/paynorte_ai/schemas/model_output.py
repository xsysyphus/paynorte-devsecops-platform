"""Contrato do que o modelo pode responder.

Nenhum campo permite ignorar, aceitar, suprimir, aprovar ou declarar conformidade. Dados factuais, como CVE,
severidade original e links, também ficam de fora: o serviço os copia da entrada.
"""

from typing import Annotated, Any, Literal

from pydantic import Field

from paynorte_ai.schemas.common import Confidence, EvidenceRef, Risk, Severity, ShortText, Strict, Text

Refs = Annotated[list[EvidenceRef], Field(max_length=10)]
RequiredRefs = Annotated[list[EvidenceRef], Field(min_length=1, max_length=10)]
Priority = Literal["P0", "P1", "P2", "P3"]
Framework = Literal[
    "CIS Docker Benchmark",
    "CIS Kubernetes Benchmark",
    "CIS AWS Foundations Benchmark",
    "Kubernetes Pod Security Standards",
    "GitHub Actions Security Hardening",
    "OWASP ASVS",
    "NIST SSDF",
    "SLSA",
]


class VulnerabilityItem(Strict):
    finding_ref: EvidenceRef
    recommended_priority: Priority
    exposure: Literal["internet", "internal", "build-only", "unknown"]
    justification: Text
    impact: Text
    recommendation: Text
    potential_false_positive: bool
    false_positive_rationale: ShortText | None
    confidence: Confidence


class VulnerabilityOutput(Strict):
    summary: Text
    items: Annotated[list[VulnerabilityItem], Field(max_length=60)]


class ControlItem(Strict):
    control_ref: EvidenceRef
    evidence_found: Refs
    missing_evidence: Annotated[list[ShortText], Field(max_length=10)]
    status: Literal["evidence-found-pending-human-review", "partial-evidence", "missing-evidence", "not-assessable"]
    risk: Risk
    recommendation: Text
    confidence: Confidence


class AuditOutput(Strict):
    summary: Text
    items: Annotated[list[ControlItem], Field(max_length=60)]


class ArchitectureItem(Strict):
    component: ShortText
    problem: Text
    severity: Severity
    impact: Text
    recommendation: Text
    evidence: RequiredRefs
    framework: Framework
    confidence: Confidence


class ArchitectureOutput(Strict):
    summary: Text
    items: Annotated[list[ArchitectureItem], Field(max_length=40)]


class Indicator(Strict):
    description: ShortText
    evidence: RequiredRefs


class SuggestedAction(Strict):
    action: Literal[
        "investigate-identity",
        "revoke-sessions",
        "tighten-application-limit",
        "tighten-waf-rule",
        "contact-customer",
        "preserve-evidence",
        "notify-compliance",
        "keep-monitoring",
    ]
    rationale: ShortText


class IncidentOutput(Strict):
    classification: Literal[
        "pix-key-enumeration", "bot-traffic", "credential-abuse", "web-attack", "benign", "inconclusive"
    ]
    severity: Severity
    executive_summary: Text
    analysis: Text
    recommendation: Text
    indicators: Annotated[list[Indicator], Field(max_length=15)]
    suggested_actions: Annotated[list[SuggestedAction], Field(max_length=8)]
    confidence: Confidence


ModelOutput = VulnerabilityOutput | AuditOutput | ArchitectureOutput | IncidentOutput

# Aceitas pela validação local, mas não pelo modo estrito do Foundry.
# Fonte: learn.microsoft.com/azure/foundry/openai/how-to/structured-outputs
_UNSUPPORTED = frozenset(
    {"minLength", "maxLength", "pattern", "format", "minimum", "maximum", "minItems", "maxItems", "title", "default"}
)


def strict_schema(model: type[Strict]) -> dict[str, Any]:
    """Gera o JSON Schema do modo estrito. Os limites retirados continuam valendo na validação local."""

    def clean(node: Any, *, is_properties: bool = False) -> Any:
        if isinstance(node, list):
            return [clean(item) for item in node]
        if not isinstance(node, dict):
            return node
        if is_properties:
            # aqui as chaves são nomes de campos, e não palavras do JSON Schema
            return {name: clean(value) for name, value in node.items()}
        cleaned = {
            key: clean(value, is_properties=key in {"properties", "$defs"})
            for key, value in node.items()
            if key not in _UNSUPPORTED
        }
        if cleaned.get("type") == "object":
            cleaned["additionalProperties"] = False
            cleaned["required"] = list(cleaned.get("properties", {}))
        return cleaned

    result: dict[str, Any] = clean(model.model_json_schema())
    return result
