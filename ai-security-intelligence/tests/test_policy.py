import json
from typing import Any

import pytest
from conftest import output, trivy, vulnerability_item

from paynorte_ai.agents.definitions import SPECS
from paynorte_ai.agents.policy import build_report
from paynorte_ai.errors import ModelOutputRejectedError
from paynorte_ai.integrations.evidence import EvidenceSet, build_evidence
from paynorte_ai.schemas.common import AgentId, Document, DocumentKind
from paynorte_ai.schemas.reports import ArchitectureReport, AuditReport, IncidentReport


@pytest.fixture
def audit_evidence() -> EvidenceSet:
    matrix = {"controls": [{"id": "C-1", "title": "SBOM", "reference": "NIST SSDF"}, {"id": "C-2", "title": "WAF"}]}
    return build_evidence(
        [
            Document(name="matriz.json", kind=DocumentKind.CONTROL_MATRIX, content=json.dumps(matrix)),
            Document(name="ci.txt", kind=DocumentKind.PIPELINE_EVIDENCE, content="sbom gerado"),
        ]
    )


def control(ref: str, status: str, found: list[str], missing: list[str]) -> dict[str, Any]:
    return {
        "control_ref": ref,
        "evidence_found": found,
        "missing_evidence": missing,
        "status": status,
        "risk": "high",
        "recommendation": "coletar",
        "confidence": "medium",
    }


@pytest.mark.parametrize("ref", ["D1#F99", "D9#F1", "D1#X1", "", "D1#F1; outro"])
def test_invented_or_malformed_reference_invalidates_everything(ref: str) -> None:
    text = output(items=[vulnerability_item(ref)])
    with pytest.raises(ModelOutputRejectedError):
        build_report(AgentId.VULNERABILITY, text, build_evidence([trivy("HIGH")]))


def test_duplicate_assessment_is_refused() -> None:
    text = output(items=[vulnerability_item(), vulnerability_item(recommended_priority="P0")])
    with pytest.raises(ModelOutputRejectedError, match="mais de uma vez"):
        build_report(AgentId.VULNERABILITY, text, build_evidence([trivy("HIGH")]))


def test_rejection_message_does_not_repeat_model_values() -> None:
    with pytest.raises(ModelOutputRejectedError) as error:
        build_report(AgentId.VULNERABILITY, '{"summary": ["texto-malicioso"]}', build_evidence([trivy("HIGH")]))
    assert "string_type" in str(error.value)
    assert "texto-malicioso" not in str(error.value)


@pytest.mark.parametrize(
    ("status", "found", "missing", "final"),
    [
        ("evidence-found-pending-human-review", [], [], "missing-evidence"),
        ("partial-evidence", [], ["sbom"], "missing-evidence"),
        ("evidence-found-pending-human-review", ["D2#L1"], ["assinatura"], "partial-evidence"),
        ("evidence-found-pending-human-review", ["D2#L1"], [], "evidence-found-pending-human-review"),
        ("not-assessable", [], [], "not-assessable"),
    ],
)
def test_audit_status_needs_real_evidence(
    audit_evidence: EvidenceSet, status: str, found: list[str], missing: list[str], final: str
) -> None:
    report = build_report(AgentId.AUDIT, output(items=[control("D1#F1", status, found, missing)]), audit_evidence)
    assert isinstance(report, AuditReport)
    assert report.controls[0].status == final
    assert report.controls[0].status_lowered_by_policy is (status != final)
    assert report.controls[0].document_reference == "NIST SSDF"
    assert report.coverage.not_analyzed == ["D1#F2"]
    assert report.compliance_statement == "not-issued"


def test_control_description_is_not_proof(audit_evidence: EvidenceSet) -> None:
    item = control("D1#F1", "partial-evidence", ["D1#F2"], [])
    with pytest.raises(ModelOutputRejectedError):
        build_report(AgentId.AUDIT, output(items=[item]), audit_evidence)


def test_architecture_reference_comes_from_the_fixed_catalog() -> None:
    evidence = build_evidence([Document(name="Dockerfile", kind=DocumentKind.DOCKERFILE, content="USER root")])
    item = {
        "component": "Dockerfile",
        "problem": "root",
        "severity": "high",
        "impact": "impacto",
        "recommendation": "usar usuário próprio",
        "evidence": ["D1#L1"],
        "framework": "CIS Docker Benchmark",
        "confidence": "high",
    }
    report = build_report(AgentId.ARCHITECTURE, output(items=[item]), evidence)
    assert isinstance(report, ArchitectureReport)
    assert report.findings[0].reference == "https://www.cisecurity.org/benchmark/docker"
    assert report.evidence == {"D1#L1": "USER root"}
    with pytest.raises(ModelOutputRejectedError):
        build_report(AgentId.ARCHITECTURE, output(items=[item | {"evidence": []}]), evidence)


def incident(**changes: Any) -> str:
    return json.dumps(
        {
            "classification": "pix-key-enumeration",
            "severity": "high",
            "executive_summary": "resumo",
            "analysis": "análise",
            "recommendation": "investigar",
            "indicators": [{"description": "muitas chaves inexistentes", "evidence": ["D1#L1"]}],
            "suggested_actions": [{"action": "preserve-evidence", "rationale": "investigação"}],
            "confidence": "high",
        }
        | changes
    )


def test_incident_actions_need_approval_and_id_is_stable() -> None:
    evidence = build_evidence([Document(name="a.txt", kind=DocumentKind.ALERT, content="alerta")])
    first = build_report(AgentId.INCIDENT, incident(), evidence)
    second = build_report(AgentId.INCIDENT, incident(severity="low"), evidence)
    assert isinstance(first, IncidentReport)
    assert isinstance(second, IncidentReport)
    assert first.incident.incident_id == second.incident.incident_id
    # confere também o JSON, que é o que o cliente da API recebe
    assert json.loads(first.model_dump_json())["incident"]["suggested_actions"][0]["requires_human_approval"] is True


def test_incident_needs_evidence_unless_benign_or_inconclusive() -> None:
    evidence = build_evidence([Document(name="a.txt", kind=DocumentKind.ALERT, content="alerta")])
    with pytest.raises(ModelOutputRejectedError):
        build_report(AgentId.INCIDENT, incident(indicators=[]), evidence)
    build_report(AgentId.INCIDENT, incident(indicators=[], classification="benign"), evidence)


@pytest.mark.parametrize("spec", SPECS.values(), ids=lambda spec: spec.id.value)
def test_schema_follows_the_strict_mode_rules(spec: Any) -> None:
    unsupported = {"minLength", "maxLength", "pattern", "minItems", "maxItems", "minimum", "maximum", "default"}

    def check(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            assert not unsupported & node.keys()
            for value in node.values():
                check(value)
        elif isinstance(node, list):
            for value in node:
                check(value)

    check(spec.schema())
