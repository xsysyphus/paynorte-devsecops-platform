"""Cada check mostra a origem do resultado. As decisões destes testes vêm do próprio gate."""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "security" / "gate"))

import ci_checks  # noqa: E402

import gate  # noqa: E402

REPOSITORY = "https://github.com/o/r"
SHA = "a" * 40
PGJDBC = {
    "VulnerabilityID": "CVE-2024-1597",
    "PkgName": "org.postgresql:postgresql",
    "InstalledVersion": "42.7.1",
    "FixedVersion": "42.7.2",
    "Severity": "CRITICAL",
    "Title": "SQL injection",
}
POM = "application/pom.xml"
CLEAN: dict[str, Any] = {
    "gitleaks.json": [],
    "semgrep.json": {"version": "1.187.0", "results": [], "errors": [], "paths": {"scanned": ["A.java", "b.py"]}},
    "trivy-dependencies.json": {
        "SchemaVersion": 2,
        "Results": [{"Target": POM, "Type": "pom", "Packages": [{"Name": "org.example:web", "Version": "1.0"}]}],
    },
    "trivy-config.json": {"SchemaVersion": 2, "Results": [{"Target": "application/Dockerfile"}]},
}
ZAP: dict[str, Any] = {"@version": "2.17.1", "site": [{"@name": "http://api:8080", "alerts": []}]}
IMAGE = {
    "SchemaVersion": 2,
    "Metadata": {"OS": {"Family": "debian", "Name": "13.8"}},
    "Results": [{"Target": "Java", "Type": "jar", "Packages": [{"Name": "a:b", "Version": "1"}]}],
}


def vulnerable(relationship: str = "direct", **changes: Any) -> dict[str, Any]:
    package = {
        "Name": PGJDBC["PkgName"],
        "Version": PGJDBC["InstalledVersion"],
        "Relationship": relationship,
        "Locations": [{"StartLine": 44, "EndLine": 48}],
    }
    result = {"Target": POM, "Type": "pom", "Packages": [package], "Vulnerabilities": [PGJDBC | changes]}
    return {"SchemaVersion": 2, "Results": [result]}


class Run:
    """Uma execução do CI: relatórios, decisão real do gate e resultado de cada job."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.artifacts = folder / "artifacts"
        self.jobs = dict.fromkeys(ci_checks.TESTS, "success")
        self.source()
        for image in ("payments-api", "ai-security-intelligence"):
            self.image(image)
        self.dast()

    def _decide(self, stage: str, name: str, reports: dict[str, Any], job: str) -> None:
        target = self.artifacts / name
        target.mkdir(parents=True, exist_ok=True)
        for file, content in reports.items():
            text = content if isinstance(content, str) else json.dumps(content)
            (target / file).write_text(text, encoding="utf-8")
        output = target / f"gate-{stage}.json"
        code = gate.main(["--reports", str(target), "--stage", stage, "--output", str(output), "--commit", SHA])
        self.jobs[job] = "success" if code == 0 else "failure"

    def source(self, attempt: int = 1, **reports: Any) -> None:
        named = {f"{key.replace('_', '-')}.json": value for key, value in reports.items()}
        self._decide("source", f"security-source-{attempt}", CLEAN | named, ci_checks.SOURCE_JOB)

    def image(self, name: str, report: Any = None) -> None:
        job = ci_checks.IMAGE_JOB.format(name)
        self._decide("image", f"security-image-{name}-1", {"trivy-image.json": report or IMAGE}, job)

    def dast(self, report: Any = None) -> None:
        self._decide("dast", "security-dast-1", {"zap.json": report or ZAP}, ci_checks.DAST_JOB)

    def build(self) -> tuple[dict[str, dict[str, Any]], str]:
        jobs = [{"name": f"Verificações / {name}", "conclusion": result} for name, result in self.jobs.items()]
        (self.folder / "jobs.json").write_text(json.dumps(jobs), encoding="utf-8")
        paths = {name: str(self.folder / name) for name in ("checks.json", "resumo.md", "summary.md")}
        command = [sys.executable, str(ROOT / "security" / "gate" / "ci_checks.py")]
        command += ["--jobs", str(self.folder / "jobs.json"), "--artifacts", str(self.artifacts)]
        command += ["--repository", REPOSITORY, "--sha", SHA, "--url", f"{REPOSITORY}/actions/runs/1"]
        command += ["--results", str(self.folder / "results.txt")]
        command += ["--checks", paths["checks.json"], "--output", paths["resumo.md"], "--summary", paths["summary.md"]]
        result = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
        assert result.returncode == 0, result.stderr
        checks = json.loads((self.folder / "checks.json").read_text(encoding="utf-8"))
        return {item["name"]: item for item in checks}, (self.folder / "resumo.md").read_text(encoding="utf-8")


@pytest.fixture
def ci(tmp_path: Path) -> Run:
    return Run(tmp_path)


SECRETS, CODE, DEPENDENCIES, CONFIG, API_IMAGE, AI_IMAGE, DAST, TESTS = (
    "1. Segredos (Gitleaks)",
    "2. Código-fonte (Semgrep)",
    "3. Dependências (Trivy)",
    "4. Configuração (Trivy)",
    "5. Imagem da API (Trivy)",
    "6. Imagem dos agentes de IA (Trivy)",
    "7. Ataque simulado (ZAP)",
    "8. Testes e validações",
)


def test_each_tool_has_its_own_check_and_says_what_it_analyzed(ci: Run) -> None:
    checks, comment = ci.build()
    assert list(checks) == [SECRETS, CODE, DEPENDENCIES, CONFIG, API_IMAGE, AI_IMAGE, DAST, TESTS]
    assert {item["conclusion"] for item in checks.values()} == {"success"}
    for name, texts in {
        SECRETS: ("Gitleaks 8.", "histórico do Git"),
        CODE: ("Semgrep 1.187.0", "2 arquivos"),
        DEPENDENCIES: ("Trivy 0.", "application/pom.xml (1 pacote)"),
        CONFIG: ("Trivy 0.", "1 arquivo"),
        API_IMAGE: ("Trivy 0.", "debian 13.8"),
        DAST: ("OWASP ZAP 2.17.1", "API em execução (api:8080)", "security/dast/openapi.yaml"),
    }.items():
        for text in (*texts, "gate.py", "gate.toml", "Artefato"):
            assert text in checks[name]["summary"], (name, text)
    assert "## CI aprovado" in comment
    assert all(name in comment for name in checks)


def test_only_the_tool_that_found_the_problem_fails(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable())
    checks, comment = ci.build()
    assert {name for name, item in checks.items() if item["conclusion"] != "success"} == {DEPENDENCIES}
    assert checks[DEPENDENCIES]["title"] == "Bloqueado: 1 crítica"
    assert "## CI reprovado" in comment


def test_block_shows_origin_line_rule_and_fix(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable())
    checks, comment = ci.build()
    link = f"[application/pom.xml, linhas 44 a 48]({REPOSITORY}/blob/{SHA}/application/pom.xml#L44-L48)"
    for text in (checks[DEPENDENCIES]["summary"], comment):
        assert "CVE-2024-1597" in text
        assert "org.postgresql:postgresql@42.7.1" in text
        assert link in text
        assert "Falha crítica sempre bloqueia, salvo exceção válida" in text
        assert "42.7.2" in text
        assert "Como corrigir" in text
    (note,) = checks[DEPENDENCIES]["annotations"]
    assert (note["path"], note["start_line"], note["end_line"]) == (POM, 44, 48)
    assert note["annotation_level"] == "failure"
    assert "Trivy" in note["title"]
    assert "42.7.2" in note["message"]


def test_transitive_dependency_is_identified(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable(relationship="indirect"))
    assert "trazida por outra biblioteca" in ci.build()[0][DEPENDENCIES]["summary"]


def test_image_block_shows_the_file_inside_the_image(ci: Run) -> None:
    report = json.loads(json.dumps(IMAGE))
    report["Results"][0]["Vulnerabilities"] = [PGJDBC | {"PkgPath": "app/lib/postgresql-42.7.1.jar"}]
    ci.image("payments-api", report)
    checks, _ = ci.build()
    assert checks[API_IMAGE]["conclusion"] == "failure"
    assert "app/lib/postgresql-42.7.1.jar, dentro da imagem" in checks[API_IMAGE]["summary"]
    assert checks[API_IMAGE]["annotations"] == []
    assert checks[AI_IMAGE]["conclusion"] == "success"


def test_own_code_secret_and_configuration_blocks_have_their_own_rules(ci: Run) -> None:
    found = {"check_id": "sql", "path": "application/Dockerfile", "start": {"line": 3}}
    semgrep = CLEAN["semgrep.json"] | {"results": [found | {"extra": {"severity": "ERROR", "message": "m"}}]}
    issue = {"ID": "DS-0002", "Severity": "HIGH", "Status": "FAIL", "Title": "root"}
    config = {"SchemaVersion": 2, "Results": [{"Target": "application/Dockerfile", "Misconfigurations": [issue]}]}
    hidden = {"Secret": "NUNCA-MOSTRAR", "Match": "NUNCA-MOSTRAR"}
    secret = [{"RuleID": "token", "File": "README.md", "StartLine": 2} | hidden]
    ci.source(gitleaks=secret, semgrep=semgrep, trivy_config=config)
    checks, comment = ci.build()
    assert "Segredo sempre bloqueia" in checks[SECRETS]["summary"]
    assert "Troque o segredo antes de removê-lo" in checks[SECRETS]["summary"]
    for name in (CODE, CONFIG):
        assert "Falha alta em código ou configuração sempre bloqueia" in checks[name]["summary"]
    assert checks[CODE]["annotations"][0]["start_line"] == 3
    assert checks[DEPENDENCIES]["conclusion"] == "success"
    assert "NUNCA-MOSTRAR" not in json.dumps(checks) + comment


def test_fixable_high_dependency_rule_and_unfixed_warning(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable(Severity="HIGH"))
    assert "Falha alta com correção disponível bloqueia" in ci.build()[0][DEPENDENCIES]["summary"]
    ci.source(trivy_dependencies=vulnerable(Severity="HIGH", FixedVersion=""))
    check = ci.build()[0][DEPENDENCIES]
    assert check["conclusion"] == "success"
    assert check["title"] == "Aprovado: 1 aviso, nenhum bloqueio"
    assert "sem correção disponível" in check["summary"]


# ---------- na dúvida, nunca aparece como aprovado ----------


def test_missing_report_is_a_failure_that_says_which_step_failed(ci: Run) -> None:
    for path in (ci.artifacts / "security-source-1").iterdir():
        path.unlink()
    ci.jobs[ci_checks.SOURCE_JOB] = "failure"
    checks, comment = ci.build()
    for name in (SECRETS, CODE, DEPENDENCIES, CONFIG):
        assert checks[name]["conclusion"] == "failure"
        assert checks[name]["title"] == "Sem resultado: relatório não gerado"
        assert ci_checks.SOURCE_JOB in checks[name]["summary"]
    assert checks[API_IMAGE]["conclusion"] == "success"
    assert "## CI reprovado" in comment


def test_invalid_report_fails_only_its_check_as_invalid(ci: Run) -> None:
    ci.source(semgrep="{")
    checks, _ = ci.build()
    assert checks[CODE]["title"] == "Sem resultado: relatório inválido"
    assert checks[DEPENDENCIES]["title"] == "Sem decisão do gate"
    assert {checks[name]["conclusion"] for name in (SECRETS, CODE, DEPENDENCIES, CONFIG)} == {"failure"}


def test_report_changed_after_the_decision_is_rejected(ci: Run) -> None:
    changed = CLEAN["trivy-config.json"] | {"extra": True}
    (ci.artifacts / "security-source-1" / "trivy-config.json").write_text(json.dumps(changed), encoding="utf-8")
    checks, _ = ci.build()
    assert checks[CONFIG]["conclusion"] == "failure"
    assert checks[CONFIG]["title"] == "Sem resultado: o relatório mudou depois da decisão"


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", None])
def test_approved_decision_from_a_failed_job_is_not_an_approval(ci: Run, result: str | None) -> None:
    ci.jobs[ci_checks.SOURCE_JOB] = result
    checks, _ = ci.build()
    assert checks[DEPENDENCIES]["conclusion"] == "failure"
    assert "a etapa e o gate não concordam" in checks[DEPENDENCIES]["title"]


def test_job_missing_from_the_list_is_not_an_approval(ci: Run) -> None:
    del ci.jobs[ci_checks.SOURCE_JOB]
    assert ci.build()[0][SECRETS]["conclusion"] == "failure"


def test_latest_attempt_replaces_the_previous_one(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable())
    ci.source(attempt=10)
    assert ci.build()[0][DEPENDENCIES]["conclusion"] == "success"
    ci.source(attempt=11, trivy_dependencies=vulnerable())
    assert ci.build()[0][DEPENDENCIES]["conclusion"] == "failure"


# ---------- testes e validações ----------


def test_test_check_shows_tool_purpose_and_real_numbers(ci: Run) -> None:
    title = next(iter(ci_checks.TESTS))
    folder = ci.artifacts / "resumo-app-1"
    folder.mkdir()
    data = {"title": title, "details": ["90 testes aprovados"]}
    (folder / "app.json").write_text(json.dumps(data), encoding="utf-8")
    check = ci.build()[0][TESTS]
    assert check["title"] == f"Aprovado: {len(ci_checks.TESTS)} de {len(ci_checks.TESTS)} verificações passaram"
    tool, purpose = ci_checks.TESTS[title]
    assert f"| {title} | {tool} | {purpose} | Aprovado | 90 testes aprovados |" in check["summary"]


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", None])
def test_any_failed_or_missing_test_fails_the_check(ci: Run, result: str | None) -> None:
    title = list(ci_checks.TESTS)[2]
    ci.jobs[title] = result
    check = ci.build()[0][TESTS]
    assert check["conclusion"] == "failure"
    assert title in check["summary"]
    del ci.jobs[title]
    assert ci.build()[0][TESTS]["conclusion"] == "failure"


# ---------- registro de cada job ----------


def log(*args: str, code: int = 0) -> str:
    script = str(ROOT / "security" / "gate" / "ci_summary.py")
    result = subprocess.run([sys.executable, script, *args], capture_output=True, text=True, check=False)  # noqa: S603
    assert (result.returncode, result.stderr) == (code, "")
    return result.stdout


def test_scan_step_shows_tool_scope_findings_and_place(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable())
    text = log("scan", "--check", "3", "--reports", str(ci.artifacts / "security-source-1"))
    for expected in (
        "Trivy 0.",
        "Falhas conhecidas nas bibliotecas",
        "application/pom.xml",
        "trivy-dependencies.json",
        "1 crítica",
        "CVE-2024-1597 em org.postgresql:postgresql@42.7.1",
        "application/pom.xml, linhas 44 a 48",
        "42.7.2",
        "Esta etapa só procura problemas",
    ):
        assert expected in text, expected
    assert "::" not in text


def test_clean_scan_step_says_that_nothing_was_found(ci: Run) -> None:
    text = log("scan", "--check", "2", "--reports", str(ci.artifacts / "security-source-1"))
    assert "Semgrep 1.187.0" in text
    assert "2 arquivos" in text
    assert "Nenhum problema" in text


@pytest.mark.parametrize("content", [None, "{"])
def test_scan_step_without_a_valid_report_never_says_it_is_clean(ci: Run, content: str | None) -> None:
    path = ci.artifacts / "security-source-1" / "semgrep.json"
    path.unlink()
    if content is not None:
        path.write_text(content, encoding="utf-8")
    text = log("scan", "--check", "2", "--reports", str(path.parent))
    assert "Sem resultado" in text
    assert "Nenhum problema" not in text


def test_result_step_of_a_blocked_tool_fails_and_explains_why(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable())
    text = log("gate", "--check", "3", "--reports", str(ci.artifacts / "security-source-1"), code=1)
    for expected in (
        "security/gate/gate.py",
        "security/policies/gate.toml",
        "3. Dependências (Trivy)",
        "Bloqueado: 1 crítica",
        "onde:     application/pom.xml, linhas 44 a 48",
        "regra:    Falha crítica sempre bloqueia, salvo exceção válida",
        "correção: 42.7.2",
    ):
        assert expected in text, expected
    notes = [line for line in text.splitlines() if line.startswith("::")]
    assert len(notes) == 1
    assert notes[0].startswith("::error title=3. Dependências (Trivy)::Bloqueado: 1 crítica")
    assert "Trivy 0." in notes[0]
    assert "application/pom.xml" in notes[0]


def test_result_step_of_another_tool_is_not_blamed_for_the_block(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable())
    text = log("gate", "--check", "1", "--reports", str(ci.artifacts / "security-source-1"))
    assert "::notice title=1. Segredos (Gitleaks)::Aprovado" in text
    assert "CVE-" not in text


def test_result_step_explains_why_unfixed_findings_do_not_block(ci: Run) -> None:
    report = json.loads(json.dumps(IMAGE))
    report["Results"][0]["Vulnerabilities"] = [PGJDBC | {"Severity": "HIGH", "FixedVersion": ""}]
    ci.image("ai-security-intelligence", report)
    folder = ci.artifacts / "security-image-ai-security-intelligence-1"
    text = log("gate", "--check", "6", "--reports", str(folder))
    assert "Aprovado: 1 aviso, nenhum bloqueio" in text
    assert "1 alta" in text
    note = next(line for line in text.splitlines() if line.startswith("::notice"))
    assert "Trivy 0." in note
    assert "sem correção disponível" in note


@pytest.mark.parametrize("check", ["1", "2", "3", "4"])
def test_result_step_without_a_report_fails_and_never_approves(ci: Run, check: str) -> None:
    text = log("gate", "--check", check, "--reports", str(ci.folder / "vazio"), code=1)
    assert "Sem resultado: relatório não gerado" in text
    assert "\n::error title=" in text
    assert "Aprovado" not in text


def test_result_step_without_a_gate_decision_fails(ci: Run) -> None:
    ci.source()
    folder = ci.artifacts / "security-source-1"
    (folder / "gate-source.json").unlink()
    text = log("gate", "--check", "1", "--reports", str(folder), code=1)
    assert "Sem decisão do gate" in text
    assert "Aprovado" not in text


def test_step_names_show_the_result_of_each_tool(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable())
    folder = str(ci.artifacts / "security-source-1")
    lines = log("titles", "--checks", "1", "2", "3", "4", "--reports", folder).splitlines()
    assert lines[0] == "check1=Aprovado: nenhum problema encontrado"
    assert lines[2] == "check3=Bloqueado: 1 crítica"
    assert [line.split("=")[0] for line in lines] == ["check1", "check2", "check3", "check4"]
    missing = log("titles", "--checks", "5", "--reports", str(ci.folder / "vazio"))
    assert missing == "check5=Sem resultado: relatório não gerado\n"


def test_untrusted_text_cannot_create_commands_in_the_log(ci: Run) -> None:
    report = vulnerable(PkgName="x\n::error::falso\n##[error]falso", Title="t")
    ci.source(trivy_dependencies=report)
    folder = str(ci.artifacts / "security-source-1")
    for text in (
        log("scan", "--check", "3", "--reports", folder),
        log("gate", "--check", "3", "--reports", folder, code=1),
        log("titles", "--checks", "3", "--reports", folder),
    ):
        assert "##[" not in text
        commands = [line for line in text.splitlines() if line.lstrip().startswith("::")]
        assert all(line.startswith("::error title=3. Dependências (Trivy)::") for line in commands)


def test_final_job_lists_every_result(ci: Run) -> None:
    ci.source(trivy_dependencies=vulnerable())
    checks, _ = ci.build()
    lines = (ci.folder / "results.txt").read_text(encoding="utf-8").splitlines()
    assert lines == [f"{name}: {item['title']}" for name, item in checks.items()]
    assert "3. Dependências (Trivy): Bloqueado: 1 crítica" in lines


# ---------- segurança e coerência com os workflows ----------


def test_untrusted_text_cannot_create_links_html_or_table_cells(ci: Run) -> None:
    evil = "lib|<img src=x> @admin [clique](https://mal.example)\n# título"
    report = vulnerable(PkgName=evil, Title=evil)
    report["Results"][0]["Target"] = "../../etc/passwd](https://mal.example)"
    report["Results"][0]["Packages"][0]["Name"] = evil
    ci.source(trivy_dependencies=report)
    checks, comment = ci.build()
    assert checks[DEPENDENCIES]["conclusion"] == "failure"
    assert checks[DEPENDENCIES]["annotations"] == []
    for text in (checks[DEPENDENCIES]["summary"], comment):
        for forbidden in ("<img", "@admin", "](https://mal", "https://mal.example", "\n# título", "lib|"):
            assert forbidden not in text


def test_output_respects_the_github_limits(ci: Run) -> None:
    report = vulnerable()
    base = report["Results"][0]["Vulnerabilities"][0]
    many = [base | {"VulnerabilityID": f"CVE-2021-{number}", "Title": "x" * 500} for number in range(400)]
    report["Results"][0]["Vulnerabilities"] = many
    ci.source(trivy_dependencies=report)
    checks, comment = ci.build()
    check = checks[DEPENDENCIES]
    assert check["title"] == "Bloqueado: 400 críticas"
    assert len(check["summary"]) < 65_000
    assert len(check["annotations"]) <= 50
    assert len(comment) < 60_000


def test_every_blocking_combination_has_a_rule(ci: Run) -> None:
    policy = {"severity": {"critical": "block", "high": "block-if-fixable", "medium": "warn", "low": "warn"}}
    for severity in gate.SEVERITIES:
        for category in gate.CATEGORIES:
            for fixed in ("", "1.1"):
                finding = gate.Finding(severity, category, "trivy", "X", "c", fixed, "")
                item = {"severity": severity, "category": category, "fixed_version": fixed}
                assert bool(ci_checks.rule(item)) is gate.blocks(finding, policy)


def test_names_match_the_workflows() -> None:
    workflows = ROOT / ".github" / "workflows"
    verify = (workflows / "verify.yml").read_text(encoding="utf-8")
    ci_file = (workflows / "ci.yml").read_text(encoding="utf-8")
    listed = re.findall(r"- \{ target: \w+, title: \"([^\"]+)\", with: \"([^\"]+)\"", verify)
    assert listed == [(title, tool) for title, (tool, _) in ci_checks.TESTS.items()]
    # cada ferramenta tem uma etapa de resultado com o nome do check e o resultado no título
    for number, scan in enumerate(ci_checks.SCANS, start=1):
        assert scan.name.startswith(f"{number}. ")
        if scan.image:
            entry = rf'name: {scan.image}, context: [\w-]+, check: {number}, label: "{re.escape(scan.name)}" '
            assert re.search(entry, ci_file)
        elif scan.dast:
            assert f'- name: "{scan.name} → ${{{{ steps.titles.outputs.check{number} || ' in ci_file
            assert f"ci_summary.py scan --check {number} --reports reports" in ci_file
            assert f"ci_summary.py gate --check {number} --reports reports" in ci_file
        else:
            assert f'- name: "{scan.name} → ${{{{ steps.titles.outputs.check{number} || ' in verify
            assert f"ci_summary.py scan --check {number} --reports reports" in verify
            assert f"ci_summary.py gate --check {number} --reports reports" in verify
    assert "titles --checks 1 2 3 4 " in verify
    assert f'name: "{ci_checks.SOURCE_JOB}"' in verify
    assert f'name: "{ci_checks.IMAGE_JOB.format("${{ matrix.name }}")}"' in ci_file
    assert f'name: "{ci_checks.DAST_JOB}"' in ci_file
    images = {scan.image for scan in ci_checks.SCANS if scan.image}
    assert set(re.findall(r"- \{ name: ([\w-]+), context:", ci_file)) == images
    assert "name: Resultado final" in ci_file
    # a lista de checks só aparece no resultado final: a decisão depende apenas do resultado dos jobs
    final = ci_file[ci_file.index("  final:\n") :]
    assert "permissions: {}" in final
    assert "if [[ $VERIFY == success && $IMAGE == success && $DAST == success ]]; then" in final
    assert "VERIFY: ${{ needs.verify.result }}" in final
    assert "IMAGE: ${{ needs.image.result }}" in final
    assert "DAST: ${{ needs.dast.result }}" in final
    # o job que publica só aceita os nomes numerados: um relatório não consegue criar um "Resultado final" falso
    assert 'test("^[1-8][.] ")' in ci_file


def test_gate_command_stays_alone_in_its_step() -> None:
    """Nada roda depois do gate na mesma etapa: o código de saída da etapa é o dele."""
    for file, stages in (("verify.yml", ["source"]), ("ci.yml", ["image", "dast"])):
        text = (ROOT / ".github" / "workflows" / file).read_text(encoding="utf-8")
        steps = [step for step in re.split(r"\n      - ", text) if "gate.py --stage" in step]
        assert len(steps) == len(stages)
        for step, stage in zip(steps, stages, strict=True):
            command = " ".join(step.split("run: >-", 1)[1].split())
            assert command.startswith(f"python3 security/gate/gate.py --stage {stage} ")
            assert not re.search(r"[|;&]|continue-on-error", step)


def test_every_step_has_a_readable_name() -> None:
    for file in ("verify.yml", "ci.yml"):
        text = (ROOT / ".github" / "workflows" / file).read_text(encoding="utf-8")
        steps = re.split(r"\n      - ", text.split("\njobs:\n", 1)[1])[1:]
        # itens da matriz ficam entre chaves e com mais recuo, então não entram aqui
        assert steps
        assert [step.splitlines()[0] for step in steps if not step.startswith("name: ")] == []
