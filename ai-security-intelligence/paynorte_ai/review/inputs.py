"""Monta a entrada dos agentes a partir dos relatórios do CI de um PR.

Relatórios e arquivos vêm do PR e são dados não confiáveis. Daqui saem cópias reduzidas, no formato original, só com
o que o gate bloqueou e as falhas críticas. O resto continua como aviso nos checks, e quem decide é sempre o gate.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paynorte_ai.schemas.common import AgentId, DocumentKind

MAX_ITEMS = 25
MAX_FILES = 10
MAX_FILE_BYTES = 200_000
# sem caminho absoluto, sem ".." e só caracteres que não precisam de escape em URL
_SAFE_PATH = re.compile(r"^(?!/)(?!(?:.*/)?\.\.(?:/|$))[A-Za-z0-9._/-]{1,200}$")


@dataclass(frozen=True)
class Source:
    label: str
    artifact: str
    report: str


SOURCES = (
    Source("1. Segredos (Gitleaks)", "security-source", "gitleaks.json"),
    Source("2. Código-fonte (Semgrep)", "security-source", "semgrep.json"),
    Source("3. Dependências (Trivy)", "security-source", "trivy-dependencies.json"),
    Source("4. Configuração (Trivy)", "security-source", "trivy-config.json"),
    Source("5. Imagem da API (Trivy)", "security-image-payments-api", "trivy-image.json"),
    Source("6. Imagem dos agentes de IA (Trivy)", "security-image-ai-security-intelligence", "trivy-image.json"),
)
GATES = (
    Source("Código", "security-source", "gate-source.json"),
    Source("Imagem da API", "security-image-payments-api", "gate-image.json"),
    Source("Imagem dos agentes de IA", "security-image-ai-security-intelligence", "gate-image.json"),
)


def kind_for(path: str) -> DocumentKind | None:
    """Tipo de documento do arquivo alterado, ou None se o agente de arquitetura não deve lê-lo."""
    if not _SAFE_PATH.match(path):
        return None
    name = path.rsplit("/", 1)[-1]
    yaml = path.endswith((".yml", ".yaml"))
    if name.startswith("Dockerfile"):
        return DocumentKind.DOCKERFILE
    if path.endswith(".tf"):
        return DocumentKind.TERRAFORM
    if path.startswith(".github/") and yaml:
        return DocumentKind.WORKFLOW
    if path.startswith(("kubernetes/", "argocd/", "kyverno/")) and yaml:
        return DocumentKind.KUBERNETES
    return None


def select_files(paths: Iterable[str]) -> list[str]:
    """Arquivos alterados que vão para o agente de arquitetura, no máximo MAX_FILES."""
    return sorted({path for path in paths if kind_for(path)})[:MAX_FILES]


def latest(folder: Path, prefix: str) -> Path | None:
    """Pasta da tentativa mais recente do artefato: ao repetir só os jobs com falha, as outras continuam valendo."""
    found = {}
    for path in folder.glob(f"{prefix}-*"):
        attempt = path.name.removeprefix(f"{prefix}-")
        if path.is_dir() and attempt.isdecimal():
            found[int(attempt)] = path
    return found[max(found)] if found else None


def _read(folder: Path, source: Source) -> Any:
    place = latest(folder, source.artifact)
    if place is None:
        return None
    try:
        return json.loads((place / source.report).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _text(value: Any, size: int = 200) -> str:
    return str(value or "")[:size]


def _keep(item: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    return {name: item[name] for name in fields if name in item}


_TRIVY_FIELDS = {
    "Vulnerabilities": (
        "VulnerabilityID",
        "PkgName",
        "InstalledVersion",
        "FixedVersion",
        "Severity",
        "PrimaryURL",
        "Title",
    ),
    "Misconfigurations": ("ID", "Severity", "PrimaryURL", "Title", "Message"),
    # Match e Code trazem o segredo e nunca saem daqui
    "Secrets": ("RuleID", "Severity", "Title", "StartLine"),
}


class _TrivyMerge:
    """Junta os achados escolhidos dos relatórios do Trivy. O mesmo achado em dois relatórios vira um item só."""

    def __init__(self, blocked: frozenset[str]) -> None:
        self.blocked = blocked
        self.items: dict[tuple[str, ...], tuple[str, dict[str, Any], list[str]]] = {}

    def add(self, data: Any, label: str) -> tuple[int, int]:
        sent = other = 0
        for result in data.get("Results") or []:
            origin = f"{label}: {_text(result.get('Target'))}"
            for group, fields in _TRIVY_FIELDS.items():
                for item in result.get(group) or []:
                    if not _wanted(str(item.get(fields[0], "")), str(item.get("Severity", "")), self.blocked):
                        other += 1
                        continue
                    sent += 1
                    kept = _keep(item, fields)
                    # a mesma falha da mesma biblioteca vira um item; configuração e segredo valem por arquivo
                    scope = fields[:3] if group == "Vulnerabilities" else fields
                    place = "" if group == "Vulnerabilities" else origin
                    key = (group, place, *(str(kept.get(name)) for name in scope))
                    entry = self.items.setdefault(key, (group, kept, []))
                    if origin not in entry[2]:
                        entry[2].append(origin)
        return sent, other

    def report(self) -> dict[str, Any]:
        ordered = sorted(self.items.values(), key=lambda entry: str(entry[1].get("Severity", "")).upper() != "CRITICAL")
        results = [{"Target": "; ".join(origins), group: [item]} for group, item, origins in ordered[:MAX_ITEMS]]
        return {"Results": results}


def _wanted(finding: str, severity: str, blocked: frozenset[str]) -> bool:
    """Vai para o agente o que o gate bloqueou e toda falha crítica. O resto fica como aviso nos checks."""
    return finding in blocked or severity.upper() == "CRITICAL"


def _semgrep(data: Any, blocked: frozenset[str]) -> tuple[list[dict[str, Any]], int]:
    kept, other = [], 0
    for item in data.get("results") or []:
        extra = item.get("extra") or {}
        if not _wanted(str(item.get("check_id", "")), "", blocked):
            other += 1
            continue
        kept.append(
            {
                "check_id": _text(item.get("check_id")),
                "path": _text(item.get("path")),
                "start": {"line": (item.get("start") or {}).get("line")},
                "extra": {"severity": _text(extra.get("severity"), 20), "message": _text(extra.get("message"), 600)},
            }
        )
    return kept, other


def _gitleaks(data: Any) -> list[dict[str, Any]]:
    # todo segredo bloqueia. Secret e Match trazem o valor e nunca saem daqui
    return [_keep(item, ("RuleID", "Description", "File", "StartLine")) for item in data or []]


def _gate(data: Any, name: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {"name": name, "decision": "missing", "counts": {}, "blocked": []}
    blocked = [
        {key: _text(item.get(key)) for key in ("id", "component", "severity", "fixed_version")}
        for item in (data.get("blocked") or [])[:50]
        if isinstance(item, dict)
    ]
    counts = {key: int(value) for key, value in (data.get("counts") or {}).items() if str(value).isdecimal()}
    return {"name": name, "decision": _text(data.get("decision"), 20), "counts": counts, "blocked": blocked}


def _write(folder: Path, kind: DocumentKind, name: str, content: Any) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    (folder / f"{kind.value}__{name}").write_text(text, encoding="utf-8")


def document_name(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", path.replace("/", "_"))[-100:]


def prepare(reports: Path, changed: Path, changed_paths: Iterable[str], output: Path) -> dict[str, Any]:
    """Grava a entrada de cada agente em output/<agente>/ e devolve o contexto usado no comentário."""
    vulnerability = output / AgentId.VULNERABILITY.value
    gates = [_gate(_read(reports, gate), gate.label) for gate in GATES]
    blocked = frozenset(item["id"] for gate in gates for item in gate["blocked"])
    trivy = _TrivyMerge(blocked)
    sources, missing = [], []
    semgrep: list[dict[str, Any]] = []
    gitleaks: list[dict[str, Any]] = []
    for source in SOURCES:
        data = _read(reports, source)
        # o Gitleaks grava uma lista; os outros, um objeto. Formato errado conta como relatório ausente
        if not isinstance(data, list if source.report == "gitleaks.json" else dict):
            missing.append(source.label)
            continue
        if source.report == "gitleaks.json":
            gitleaks = _gitleaks(data)
            sent, other = len(gitleaks), 0
        elif source.report == "semgrep.json":
            semgrep, other = _semgrep(data, blocked)
            sent = len(semgrep)
        else:
            sent, other = trivy.add(data, source.label)
        sources.append({"label": source.label, "sent": sent, "other": other})
    if trivy.items:
        _write(vulnerability, DocumentKind.TRIVY, "bloqueios-e-criticos.json", trivy.report())
    if semgrep:
        _write(vulnerability, DocumentKind.SEMGREP, "semgrep.json", {"results": semgrep})
    if gitleaks:
        _write(vulnerability, DocumentKind.GITLEAKS, "gitleaks.json", gitleaks)

    files = []
    for path in select_files(changed_paths):
        kind = kind_for(path)
        place = changed / path
        if kind is None or not place.is_file() or place.stat().st_size > MAX_FILE_BYTES:
            continue
        _write(output / AgentId.ARCHITECTURE.value, kind, document_name(path), place.read_text(errors="replace"))
        files.append(path)

    agents = [agent.value for agent in (AgentId.VULNERABILITY, AgentId.ARCHITECTURE) if (output / agent.value).is_dir()]
    return {
        "agents": agents,
        "sources": sources,
        "missing": missing,
        "unique_sent": min(len(trivy.items), MAX_ITEMS) + len(semgrep) + len(gitleaks),
        "gates": [gate | {"blocked": gate["blocked"][:10]} for gate in gates],
        "files": files,
    }
