"""Regras determinísticas aplicadas depois do modelo.

O modelo propõe. Esta camada confere cada citação, recoloca os fatos da entrada e impede que a resposta reduza um
risco. Contrato quebrado ou citação inventada invalida a análise inteira.
"""

import hashlib
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from paynorte_ai.agents.definitions import SPECS
from paynorte_ai.errors import ModelOutputRejectedError
from paynorte_ai.integrations.evidence import Evidence, EvidenceSet
from paynorte_ai.schemas.common import AgentId
from paynorte_ai.schemas.model_output import (
    ArchitectureOutput,
    AuditOutput,
    IncidentOutput,
    ModelOutput,
    VulnerabilityOutput,
)
from paynorte_ai.schemas.reports import (
    ArchitectureFinding,
    ArchitectureReport,
    AuditReport,
    ControlAssessment,
    Coverage,
    IncidentDetails,
    IncidentReport,
    ProposedAction,
    Report,
    VulnerabilityFinding,
    VulnerabilityReport,
)

# Limite mínimo: o modelo pode aumentar a urgência, mas nunca deixá-la abaixo disto.
_LOWEST_PRIORITY = {"critical": "P1", "error": "P2", "high": "P2"}

_FRAMEWORK_URLS = {
    "CIS Docker Benchmark": "https://www.cisecurity.org/benchmark/docker",
    "CIS Kubernetes Benchmark": "https://www.cisecurity.org/benchmark/kubernetes",
    "CIS AWS Foundations Benchmark": "https://www.cisecurity.org/benchmark/amazon_web_services",
    "Kubernetes Pod Security Standards": "https://kubernetes.io/docs/concepts/security/pod-security-standards/",
    "GitHub Actions Security Hardening": "https://docs.github.com/en/actions/reference/security/secure-use",
    "OWASP ASVS": "https://owasp.org/www-project-application-security-verification-standard/",
    "NIST SSDF": "https://csrc.nist.gov/projects/ssdf",
    "SLSA": "https://slsa.dev/",
}


def build_report(agent: AgentId, raw_output: str, evidence: EvidenceSet) -> Report:
    output = _parse(agent, raw_output)
    match output:
        case VulnerabilityOutput():
            return _vulnerability(output, evidence)
        case AuditOutput():
            return _audit(output, evidence)
        case ArchitectureOutput():
            return _architecture(output, evidence)
        case IncidentOutput():
            return _incident(output, evidence)


def _parse(agent: AgentId, raw_output: str) -> ModelOutput:
    try:
        return SPECS[agent].output.model_validate_json(raw_output)
    except ValidationError as error:
        # só o local e o tipo do erro: a mensagem completa repetiria o texto do modelo
        problems = [f"{'.'.join(map(str, item['loc']))}:{item['type']}" for item in error.errors()[:5]]
        raise ModelOutputRejectedError(f"resposta fora do contrato: {problems}") from None


def _vulnerability(output: VulnerabilityOutput, evidence: EvidenceSet) -> VulnerabilityReport:
    known = evidence.of_type("vulnerability")
    refs = [item.finding_ref for item in output.items]
    _require_known(refs, known)
    _require_unique(refs)
    findings = []
    for item in output.items:
        facts = known[item.finding_ref].attributes
        severity = facts.get("severity", "unknown")
        floor = _LOWEST_PRIORITY.get(severity, "P3")
        priority = min(item.recommended_priority, floor)
        values = item.model_dump() | {"recommended_priority": priority}
        findings.append(
            VulnerabilityFinding(
                **values,
                vulnerability_id=facts["id"],
                component=facts.get("component", "não informado"),
                installed_version=facts.get("installed"),
                fixed_version=facts.get("fixed"),
                original_severity=severity,
                references=[facts["url"]] if facts.get("url", "").startswith("https://") else [],
                priority_raised_by_policy=priority != item.recommended_priority,
            )
        )
    findings.sort(key=lambda finding: finding.recommended_priority)
    return VulnerabilityReport(summary=output.summary, findings=findings, **_common(evidence, refs, known))


def _audit(output: AuditOutput, evidence: EvidenceSet) -> AuditReport:
    controls = evidence.of_type("control")
    refs = [item.control_ref for item in output.items]
    _require_known(refs, controls)
    _require_unique(refs)
    proofs = {ref: item for ref, item in evidence.sent.items() if ref not in controls}
    cited = [ref for item in output.items for ref in item.evidence_found]
    # a descrição de um controle não serve como prova de que ele funciona
    _require_known(cited, proofs)
    assessments = []
    for item in output.items:
        status = _supported_status(item.status, bool(item.evidence_found), bool(item.missing_evidence))
        facts = controls[item.control_ref].attributes
        assessments.append(
            ControlAssessment(
                **(item.model_dump() | {"status": status}),
                control_id=facts["id"],
                control_title=facts["title"],
                document_reference=facts.get("reference"),
                status_lowered_by_policy=status != item.status,
            )
        )
    return AuditReport(summary=output.summary, controls=assessments, **_common(evidence, refs + cited, controls))


def _supported_status(status: str, has_evidence: bool, has_gap: bool) -> str:
    """Corrige um status mais otimista do que as evidências citadas permitem."""
    if status in {"evidence-found-pending-human-review", "partial-evidence"} and not has_evidence:
        return "missing-evidence"
    if status == "evidence-found-pending-human-review" and has_gap:
        return "partial-evidence"
    return status


def _architecture(output: ArchitectureOutput, evidence: EvidenceSet) -> ArchitectureReport:
    cited = [ref for item in output.items for ref in item.evidence]
    _require_known(cited, evidence.sent)
    findings = [
        ArchitectureFinding(**item.model_dump(), reference=_FRAMEWORK_URLS[item.framework]) for item in output.items
    ]
    return ArchitectureReport(summary=output.summary, findings=findings, **_common(evidence, cited, {}))


def _incident(output: IncidentOutput, evidence: EvidenceSet) -> IncidentReport:
    cited = [ref for indicator in output.indicators for ref in indicator.evidence]
    _require_known(cited, evidence.sent)
    if output.classification not in {"benign", "inconclusive"} and not cited:
        raise ModelOutputRejectedError("incidente classificado sem nenhuma evidência")
    actions = [ProposedAction(**action.model_dump()) for action in output.suggested_actions]
    details = IncidentDetails(
        **(output.model_dump() | {"suggested_actions": actions}), incident_id=_incident_id(evidence)
    )
    return IncidentReport(incident=details, **_common(evidence, cited, {}))


def _incident_id(evidence: EvidenceSet) -> str:
    """Os mesmos eventos no mesmo dia geram o mesmo identificador, para não duplicar o incidente."""
    content = "\n".join(f"{item.document}|{item.text}" for item in evidence.sent.values())
    return f"INC-{datetime.now(UTC):%Y%m%d}-{hashlib.sha256(content.encode()).hexdigest()[:8].upper()}"


def _common(evidence: EvidenceSet, cited: Iterable[str], expected: Mapping[str, Evidence]) -> dict[str, Any]:
    used = set(cited)
    return {
        "coverage": Coverage(
            documents=evidence.documents,
            evidence_total=evidence.total,
            evidence_sent=len(evidence.sent),
            not_analyzed=[ref for ref in expected if ref not in used],
            truncated=evidence.truncated,
        ),
        "evidence": {ref: item.text for ref, item in evidence.sent.items() if ref in used},
        "injection_indicators": list(evidence.injection_indicators),
        "redactions": evidence.redactions,
    }


def _require_known(refs: Iterable[str], known: Mapping[str, Evidence]) -> None:
    unknown = sorted({ref for ref in refs if ref not in known})
    if unknown:
        raise ModelOutputRejectedError(f"citação de evidência inexistente ou inadequada: {unknown[:5]}")


def _require_unique(refs: list[str]) -> None:
    if len(refs) != len(set(refs)):
        raise ModelOutputRejectedError("o mesmo item foi avaliado mais de uma vez")
