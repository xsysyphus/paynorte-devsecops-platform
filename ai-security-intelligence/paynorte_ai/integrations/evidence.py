"""Transforma documentos em evidências pequenas, limpas e numeradas.

O modelo só recebe evidências e só pode citar os identificadores delas. Isso limita o contexto, reduz o espaço
para injeção e permite conferir cada citação.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from paynorte_ai.errors import InvalidInputError
from paynorte_ai.integrations.log_events import summarize_events
from paynorte_ai.schemas.common import Document, DocumentKind
from paynorte_ai.security.sanitizer import injection_indicators, normalize, redact

MAX_EVIDENCE_TEXT = 600
MAX_CONTEXT_CHARS = 120_000
SEVERITY_ORDER = {"critical": 0, "error": 1, "high": 1, "warning": 2, "medium": 2, "low": 3, "info": 4}


@dataclass(frozen=True)
class Fact:
    """Dado extraído de um documento, antes de receber um identificador."""

    marker: str
    text: str
    attributes: Mapping[str, str] = field(default_factory=dict)
    position: int | None = None
    # essencial para a tarefa: nunca perde o lugar para outra evidência e não usa a severidade, que o modelo lê
    essential: bool = False

    @property
    def rank(self) -> int:
        if self.essential:
            return -1
        return SEVERITY_ORDER.get(self.attributes.get("severity", "").lower(), 5)


@dataclass(frozen=True)
class Evidence:
    ref: str
    document: str
    kind: DocumentKind
    text: str
    attributes: Mapping[str, str]


@dataclass(frozen=True)
class EvidenceSet:
    sent: Mapping[str, Evidence]
    total: int
    documents: int
    redactions: int
    injection_indicators: tuple[str, ...]

    @property
    def truncated(self) -> bool:
        return len(self.sent) < self.total

    def of_type(self, fact_type: str) -> dict[str, Evidence]:
        return {ref: item for ref, item in self.sent.items() if item.attributes.get("type") == fact_type}


def build_evidence(documents: list[Document]) -> EvidenceSet:
    redactions = 0
    indicators: set[str] = set()
    candidates: list[tuple[int, int, Evidence]] = []
    for number, document in enumerate(documents, start=1):
        content = normalize(document.content)
        indicators.update(injection_indicators(content))
        counters: dict[str, int] = {}
        for fact in _extract(document, content):
            counters[fact.marker] = counters.get(fact.marker, 0) + 1
            position = fact.position or counters[fact.marker]
            text = redact(fact.text)
            attributes = {key: redact(value) for key, value in fact.attributes.items()}
            redactions += text.count + sum(item.count for item in attributes.values())
            evidence = Evidence(
                ref=f"D{number}#{fact.marker}{position}",
                document=document.name,
                kind=document.kind,
                text=text.text[:MAX_EVIDENCE_TEXT],
                attributes={key: item.text[:300] for key, item in attributes.items()},
            )
            candidates.append((fact.rank, len(candidates), evidence))
    if not candidates:
        raise InvalidInputError("nenhuma evidência foi encontrada nos documentos")
    return EvidenceSet(
        sent=_fit_context(candidates),
        total=len(candidates),
        documents=len(documents),
        redactions=redactions,
        injection_indicators=tuple(sorted(indicators)),
    )


def _fit_context(candidates: list[tuple[int, int, Evidence]]) -> dict[str, Evidence]:
    """Quando não cabe tudo, mantém o mais grave primeiro. O restante aparece na cobertura do relatório."""
    chosen: list[tuple[int, Evidence]] = []
    used = 0
    for _, order, evidence in sorted(candidates, key=lambda item: item[:2]):
        size = len(evidence.text) + sum(len(value) for value in evidence.attributes.values()) + 80
        if used + size > MAX_CONTEXT_CHARS:
            break
        used += size
        chosen.append((order, evidence))
    return {evidence.ref: evidence for _, evidence in sorted(chosen, key=lambda item: item[0])}


def _extract(document: Document, content: str) -> Iterable[Fact]:
    extractor = _EXTRACTORS.get(document.kind)
    if extractor is None:
        return _lines(content)
    try:
        return list(extractor(content))
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as error:
        raise InvalidInputError(f"o documento {document.name} não está no formato {document.kind}") from error


def _lines(content: str) -> Iterable[Fact]:
    for number, line in enumerate(content.split("\n"), start=1):
        if line.strip():
            yield Fact("L", line.rstrip(), position=number)


def _clean(values: Mapping[str, Any]) -> dict[str, str]:
    return {key: str(value) for key, value in values.items() if value not in (None, "")}


def _trivy(content: str) -> Iterable[Fact]:
    for result in json.loads(content).get("Results") or []:
        target = str(result.get("Target", ""))
        for item in result.get("Vulnerabilities") or []:
            attributes = {
                "type": "vulnerability",
                "id": item["VulnerabilityID"],
                "component": item.get("PkgName"),
                "installed": item.get("InstalledVersion"),
                "fixed": item.get("FixedVersion"),
                "severity": str(item.get("Severity", "UNKNOWN")).lower(),
                "url": item.get("PrimaryURL"),
            }
            yield Fact("F", f"{target}: {item.get('Title') or item['VulnerabilityID']}", _clean(attributes))
        for item in result.get("Misconfigurations") or []:
            attributes = {
                "type": "vulnerability",
                "id": item["ID"],
                "component": target,
                "severity": str(item.get("Severity", "UNKNOWN")).lower(),
                "url": item.get("PrimaryURL"),
            }
            yield Fact("F", f"{item.get('Title', '')}: {item.get('Message', '')}", _clean(attributes))
        for item in result.get("Secrets") or []:
            # o campo Match traz o segredo e nunca é lido
            attributes = {
                "type": "vulnerability",
                "id": item["RuleID"],
                "component": f"{target}:{item.get('StartLine', '')}",
                "severity": str(item.get("Severity", "UNKNOWN")).lower(),
            }
            yield Fact("F", f"segredo detectado: {item.get('Title', '')}", _clean(attributes))


def _semgrep(content: str) -> Iterable[Fact]:
    for item in json.loads(content)["results"]:
        extra = item.get("extra", {})
        attributes = {
            "type": "vulnerability",
            "id": item["check_id"],
            "component": f"{item['path']}:{item['start']['line']}",
            "severity": str(extra.get("severity", "UNKNOWN")).lower(),
        }
        yield Fact("F", str(extra.get("message", "")), _clean(attributes))


def _gitleaks(content: str) -> Iterable[Fact]:
    for item in json.loads(content):
        # os campos Secret e Match trazem o segredo e nunca são lidos
        attributes = {
            "type": "vulnerability",
            "id": item["RuleID"],
            "component": f"{item.get('File', '')}:{item.get('StartLine', '')}",
            "severity": "critical",
        }
        yield Fact("F", f"segredo detectado: {item.get('Description', '')}", _clean(attributes))


def _sbom(content: str) -> Iterable[Fact]:
    bom = json.loads(content)
    if bom.get("bomFormat") != "CycloneDX":
        raise ValueError("SBOM não é CycloneDX")
    components = bom.get("components") or []
    subject = (bom.get("metadata") or {}).get("component") or {}
    yield Fact(
        "F",
        f"SBOM CycloneDX {bom.get('specVersion')} de {subject.get('name')} com {len(components)} componentes",
        _clean({"type": "sbom", "serial": bom.get("serialNumber")}),
    )


def _control_matrix(content: str) -> Iterable[Fact]:
    for control in json.loads(content)["controls"]:
        attributes = {
            "type": "control",
            "id": control["id"],
            "title": control["title"],
            "reference": control.get("reference"),
        }
        yield Fact(
            "F",
            f"objetivo: {control.get('objective', '')} | evidência esperada: {control.get('evidence', '')} | "
            f"critério de aceite: {control.get('acceptance', '')}",
            _clean(attributes),
            essential=True,
        )


def _events(content: str) -> Iterable[Fact]:
    summaries, lines = summarize_events(content)
    for summary in summaries:
        yield Fact("E", summary.text, {"type": "event-summary"}, essential=True)
    for number, line in lines:
        yield Fact("L", line, position=number)


_EXTRACTORS: dict[DocumentKind, Callable[[str], Iterable[Fact]]] = {
    DocumentKind.TRIVY: _trivy,
    DocumentKind.SEMGREP: _semgrep,
    DocumentKind.GITLEAKS: _gitleaks,
    DocumentKind.SBOM: _sbom,
    DocumentKind.CONTROL_MATRIX: _control_matrix,
    DocumentKind.APPLICATION_LOG: _events,
    DocumentKind.HTTP_EVENT: _events,
    DocumentKind.WAF_EVENT: _events,
}
