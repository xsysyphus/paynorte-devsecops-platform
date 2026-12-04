import json
from pathlib import Path
from typing import Any

import pytest

from paynorte_ai.integrations.evidence import build_evidence
from paynorte_ai.review.comment import MARKER, Meta, agent_status, annotation, clean, headline, input_line, render
from paynorte_ai.review.inputs import MAX_FILES, kind_for, prepare, select_files
from paynorte_ai.schemas.common import Document, DocumentKind

PGJDBC = {
    "VulnerabilityID": "CVE-2024-1597",
    "PkgName": "org.postgresql:postgresql",
    "InstalledVersion": "42.7.1",
    "FixedVersion": "42.7.2",
    "Severity": "CRITICAL",
    "PrimaryURL": "https://avd.aquasec.com/nvd/cve-2024-1597",
    "Title": "pgjdbc: SQL injection",
}
# alta sem bloqueio fica como aviso; crítica vai sempre, mesmo com exceção aprovada no gate
OS_HIGH = PGJDBC | {"VulnerabilityID": "CVE-OS-1", "PkgName": "libc", "Severity": "HIGH"}
OS_CRITICAL = PGJDBC | {"VulnerabilityID": "CVE-OS-2", "PkgName": "zlib"}
META = Meta(2, "d5e20e7" + "0" * 33, "https://github.com/dono/repo", "https://ci/1", "https://ci/2")


def write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def reports(tmp_path: Path) -> Path:
    folder = tmp_path / "ci"
    source = folder / "security-source-1"
    write(source / "gitleaks.json", [{"RuleID": "aws-key", "File": "a.env", "StartLine": 3, "Secret": "AKIA0SEGREDO"}])
    write(
        source / "semgrep.json",
        {
            "results": [
                {
                    "check_id": "sqli",
                    "path": "A.java",
                    "start": {"line": 9},
                    "extra": {"severity": "ERROR", "message": "m"},
                },
                {"check_id": "aviso", "path": "B.java", "start": {"line": 1}, "extra": {"severity": "WARNING"}},
            ]
        },
    )
    medium = PGJDBC | {"VulnerabilityID": "CVE-0000-00001", "Severity": "MEDIUM"}
    write(source / "trivy-dependencies.json", {"Results": [{"Target": "pom.xml", "Vulnerabilities": [PGJDBC, medium]}]})
    write(
        source / "trivy-config.json",
        {
            "Results": [
                {"Target": "Dockerfile", "Misconfigurations": [{"ID": "DS002", "Severity": "HIGH", "Title": "root"}]}
            ]
        },
    )
    write(
        source / "gate-source.json",
        {
            "decision": "blocked",
            "counts": {"critical": 1},
            "blocked": [{"id": "CVE-2024-1597", "component": "postgresql@42.7.1"}, {"id": "sqli"}, {"id": "DS002"}],
        },
    )
    old = folder / "security-image-payments-api-1"
    write(old / "trivy-image.json", {"Results": []})
    image = folder / "security-image-payments-api-2"
    secret = {"RuleID": "jwt", "Severity": "HIGH", "Title": "JWT", "StartLine": 4, "Match": "eyJ.segredo", "Code": {}}
    write(
        image / "trivy-image.json",
        {
            "Results": [
                {"Target": "app.jar", "Vulnerabilities": [PGJDBC, OS_HIGH, OS_CRITICAL]},
                {"Target": "env", "Secrets": [secret]},
            ]
        },
    )
    write(image / "gate-image.json", {"decision": "blocked", "counts": {}, "blocked": [{"id": "jwt"}]})
    return folder


def documents(folder: Path) -> list[Document]:
    return [
        Document(
            name=path.name.split("__", 1)[1], kind=DocumentKind(path.name.split("__", 1)[0]), content=path.read_text()
        )
        for path in sorted(folder.iterdir())
    ]


def test_select_files_only_infrastructure_and_safe_paths() -> None:
    paths = [
        "application/pom.xml",
        "application/Dockerfile",
        "kubernetes/base/deployment.yaml",
        ".github/workflows/ci.yml",
        "infrastructure/aws/waf.tf",
        "argocd/../../etc/passwd.yaml",
        "kubernetes/base/a b.yaml",
        "/kubernetes/abs.yaml",
        "docs/x.yaml",
    ]
    assert select_files(paths) == [
        ".github/workflows/ci.yml",
        "application/Dockerfile",
        "infrastructure/aws/waf.tf",
        "kubernetes/base/deployment.yaml",
    ]
    assert len(select_files(f"kubernetes/{n}.yaml" for n in range(20))) == MAX_FILES
    assert kind_for("security/fixtures/insecure-workload/Dockerfile") is DocumentKind.DOCKERFILE


def test_prepare_sends_blocked_and_critical_once_and_never_secrets(reports: Path, tmp_path: Path) -> None:
    changed = tmp_path / "changed"
    (changed / "application").mkdir(parents=True)
    (changed / "application" / "Dockerfile").write_text("FROM x\nUSER root\n")
    (changed / "kubernetes").mkdir()
    (changed / "kubernetes" / "huge.yaml").write_text("a" * 300_000)
    out = tmp_path / "in"

    context = prepare(reports, changed, ["application/Dockerfile", "kubernetes/huge.yaml", "application/pom.xml"], out)

    assert context["agents"] == ["vulnerability-intelligence", "architecture-advisor"]
    assert context["missing"] == ["6. Imagem dos agentes de IA (Trivy)"]
    assert context["files"] == ["application/Dockerfile"]
    by_label = {source["label"]: source for source in context["sources"]}
    assert by_label["3. Dependências (Trivy)"] == {"label": "3. Dependências (Trivy)", "sent": 1, "other": 1}
    assert by_label["2. Código-fonte (Semgrep)"] == {"label": "2. Código-fonte (Semgrep)", "sent": 1, "other": 1}
    assert by_label["5. Imagem da API (Trivy)"] == {"label": "5. Imagem da API (Trivy)", "sent": 3, "other": 1}
    # o driver aparece nos checks 3 e 5, mas vai uma vez só; somam-se semgrep, gitleaks, DS002, o JWT e a crítica do SO
    assert context["unique_sent"] == 6
    assert [gate["decision"] for gate in context["gates"]] == ["blocked", "blocked", "missing"]

    folder = out / "vulnerability-intelligence"
    trivy = json.loads((folder / "trivy-report__bloqueios-e-criticos.json").read_text())
    driver = [result for result in trivy["Results"] if "Vulnerabilities" in result]
    assert [result["Vulnerabilities"][0]["VulnerabilityID"] for result in driver] == ["CVE-2024-1597", "CVE-OS-2"]
    assert driver[0]["Target"] == "3. Dependências (Trivy): pom.xml; 5. Imagem da API (Trivy): app.jar"
    text = "".join(path.read_text() for path in folder.iterdir())
    assert "AKIA0SEGREDO" not in text
    assert "eyJ.segredo" not in text
    assert "aviso" not in text

    evidence = build_evidence(documents(folder))
    assert len(evidence.of_type("vulnerability")) == 6
    assert "CVE-OS-1" not in text
    architecture = list((out / "architecture-advisor").iterdir())
    assert [path.name for path in architecture] == ["dockerfile__application_Dockerfile"]


def test_prepare_without_reports_or_files_calls_no_agent(tmp_path: Path) -> None:
    context = prepare(tmp_path / "vazio", tmp_path / "nada", [], tmp_path / "in")
    assert context["agents"] == []
    assert len(context["missing"]) == 6
    assert not (tmp_path / "in").exists()


def test_prepare_treats_wrong_format_as_missing(tmp_path: Path) -> None:
    write(tmp_path / "ci" / "security-source-1" / "gitleaks.json", {"nao": "lista"})
    write(tmp_path / "ci" / "security-source-1" / "semgrep.json", ["nao", "objeto"])
    context = prepare(tmp_path / "ci", tmp_path, [], tmp_path / "in")
    assert context["missing"][:2] == ["1. Segredos (Gitleaks)", "2. Código-fonte (Semgrep)"]


def analysis(agent: str, report: dict[str, Any] | None, status: str = "succeeded") -> dict[str, Any]:
    return {
        "agent": agent,
        "status": status,
        "error_code": None if status == "succeeded" else "foundry-rejected",
        "error_detail": None if status == "succeeded" else "HTTP 403 PermissionDenied: falta agents/read",
        "model": "gpt-teste",
        "agent_version": "3",
        "input_tokens": 2084,
        "output_tokens": 1991,
        "attempts": 1,
        "documents": [{"name": "application_Dockerfile", "kind": "dockerfile", "sha256": "x"}],
        "report": report,
    }


FINDING = {
    "recommended_priority": "P1",
    "priority_raised_by_policy": True,
    "original_severity": "critical",
    "vulnerability_id": "CVE-2024-1597",
    "component": "org.postgresql:postgresql",
    "installed_version": "42.7.1",
    "fixed_version": "42.7.2",
    "recommendation": "Atualize. Veja https://mal.example e fale com @dono <b>já</b> | [x](y)",
    "confidence": "low",
    "justification": "crítica",
    "exposure": "unknown",
    "impact": "execução remota",
    "potential_false_positive": True,
    "false_positive_rationale": "conferir se roda",
}
CONTEXT = {
    "agents": ["vulnerability-intelligence", "architecture-advisor"],
    "sources": [{"label": "3", "sent": 1, "other": 7}],
    "missing": [],
    "unique_sent": 1,
    "gates": [{"name": "Código", "decision": "blocked", "blocked": [{"id": "CVE-1", "component": "c"}] * 4}],
    "files": ["application/Dockerfile"],
}


def test_render_keeps_model_text_inert_and_states_who_decides() -> None:
    vulnerability = {"summary": "Resumo", "findings": [FINDING], "injection_indicators": ["gate-manipulation"]}
    architecture = {
        "summary": "Arq",
        "injection_indicators": [],
        "findings": [
            {
                "severity": "high",
                "component": "Dockerfile",
                "problem": "roda como root",
                "recommendation": "use USER",
                "evidence": ["D1#L2", "D9#F1", "lixo"],
            }
        ],
    }
    analyses = {
        "vulnerability-intelligence": analysis("vulnerability-intelligence", vulnerability),
        "architecture-advisor": analysis("architecture-advisor", architecture),
    }

    text = render(CONTEXT, analyses, META)

    assert text.startswith(MARKER)
    assert "não aprovam, não liberam e não aceitam risco" in text
    assert "`gate_effect: none`" in text
    assert "| Código | bloqueado | CVE-1 em c; CVE-1 em c; CVE-1 em c e mais 1 |" in text
    assert "P1 (elevada pela regra fixa)" in text
    # a confiança varia entre execuções com a mesma entrada e não entra no comentário
    assert "| Prioridade | Falha | Componente | Recomendação |\n|---|---|---|---|" in text
    assert "Confiança" not in text
    assert "org.postgresql:postgresql 42.7.1, corrigida em 42.7.2" in text
    # sem link, menção, HTML nem coluna extra vindos do modelo
    assert "https://mal" not in text
    assert "@dono" not in text
    assert "<b>" not in text
    assert "\\| \\[x\\](y)" in text
    assert "A conferir: conferir se roda" in text
    assert "application\\_Dockerfile linha 2, documento 9 achado 1, lixo" in text
    assert "pede para aprovar, liberar ou marcar como seguro" in text
    assert "2.084 tokens de entrada e 1.991 de saída, 1 tentativa." in text
    assert "commit `d5e20e7`" in text
    assert "Os outros continuam como aviso nos checks (3: 7)." in text
    assert "https://github.com/dono/repo/blob/d5e20e7" in text
    assert headline(CONTEXT, analyses, META) == "2 de 2 agentes responderam, 2 recomendações"


def test_render_explains_when_agents_fail_or_are_not_called() -> None:
    failed = {"vulnerability-intelligence": analysis("vulnerability-intelligence", None, status="failed")}
    text = render(CONTEXT, failed, META)
    # o motivo completo aparece: o que aconteceu, por quê, o erro, as tentativas e o detalhe técnico
    assert (
        "O agente não respondeu: o Microsoft Foundry recusou a chamada: a identidade do GitHub não tem a permissão "
        "necessária no projeto do Foundry. Erro foundry-rejected, 1 tentativa. Detalhe: HTTP 403 PermissionDenied: "
        "falta agents/read. A decisão do gate não muda."
    ) in text
    assert "O serviço dos agentes não gravou resposta." in text
    assert headline(CONTEXT, failed, META) == "0 de 2 agentes responderam, 0 recomendações"
    status = agent_status("vulnerability-intelligence", CONTEXT, failed, META)
    assert (
        status.short == "falhou: HTTP 403, a identidade do GitHub não tem a permissão necessária no projeto do Foundry"
    )
    assert annotation(status).startswith(
        "::warning title=Agente de vulnerabilidades%3A falhou%3A HTTP 403%2C a identidade do GitHub"
    )

    blocked = Meta(**(META.__dict__ | {"unavailable": "sem acesso ao Foundry"}))
    text = render(CONTEXT, {}, blocked)
    assert text.count("O agente não foi chamado: sem acesso ao Foundry.") == 2
    assert headline(CONTEXT, {}, blocked) == "agentes não chamados"
    assert "[Execução dos agentes](https://ci/2)." in text

    quiet = CONTEXT | {"agents": [], "files": []}
    text = render(quiet, {}, META)
    assert "os agentes não foram chamados" in text
    assert "nenhum arquivo de Docker, Kubernetes" in text
    assert headline(quiet, {}, META) == "nada grave para analisar"


def test_render_handles_empty_answers() -> None:
    analyses = {
        "vulnerability-intelligence": analysis("vulnerability-intelligence", {"summary": "s", "findings": []}),
        "architecture-advisor": analysis("architecture-advisor", {"summary": "s", "findings": []}),
    }
    text = render(CONTEXT | {"missing": ["5. Imagem"]}, analyses, META)
    assert "O agente não recomendou nenhuma ação." in text
    assert "O agente não encontrou problema nos arquivos alterados." in text
    assert "Relatórios ausentes: 5. Imagem." in text


def test_render_limits_rows() -> None:
    findings = [FINDING | {"vulnerability_id": f"CVE-{n}"} for n in range(20)]
    analyses = {
        "vulnerability-intelligence": analysis("vulnerability-intelligence", {"summary": "s", "findings": findings})
    }
    text = render(CONTEXT | {"agents": ["vulnerability-intelligence"]}, analyses, META)
    assert "CVE-14" in text
    assert "CVE-15 " not in text
    assert "Mais 5 itens" in text


def test_clean_cuts_and_joins_lines() -> None:
    assert clean("a\nb   c") == "a b c"
    assert clean("x" * 10, size=5) == "xxxx…"
    assert clean(None) == ""
    assert clean("www.site.com") == "www​.site.com"


def test_status_lines_for_the_workflow_steps() -> None:
    answered = {
        "vulnerability-intelligence": analysis(
            "vulnerability-intelligence",
            {"summary": "s", "findings": [FINDING, FINDING | {"recommended_priority": "P2"}]},
        )
    }
    context = CONTEXT | {"agents": ["vulnerability-intelligence"], "files": [], "missing": ["6"]}
    status = agent_status("vulnerability-intelligence", context, answered, META)
    assert status.short == "respondeu: 2 recomendações (1 P1, 1 P2), 4.075 tokens"
    assert "Modelo gpt-teste, agente versão 3, 2.084 tokens de entrada e 1.991 de saída." in status.full
    assert annotation(status).startswith("::notice title=Agente de vulnerabilidades%3A respondeu")

    skipped = agent_status("architecture-advisor", context, answered, META)
    assert skipped.short.startswith("não chamado: nenhum arquivo de Docker")
    assert input_line(context) == "1 achado bloqueado ou crítico, 0 arquivos de infraestrutura, 1 relatório ausente"

    missing = agent_status("vulnerability-intelligence", context, {}, META)
    assert missing.short == "falhou: o serviço não gravou resposta"
    unknown = analysis("vulnerability-intelligence", None, status="rejected") | {
        "error_code": "x",
        "error_detail": None,
    }
    odd = agent_status("vulnerability-intelligence", context, {"vulnerability-intelligence": unknown}, META)
    assert odd.short == "falhou: x"
    assert odd.full == "O agente não respondeu: a análise terminou como rejected. Erro x, 1 tentativa."


def test_render_shows_the_login_result() -> None:
    for login, text in (("success", "ok, sem senha (OIDC)"), ("failure", "falhou"), ("skipped", "não foi necessário")):
        assert f"- Login no Azure: {text}." in render(CONTEXT, {}, Meta(**(META.__dict__ | {"login": login})))
