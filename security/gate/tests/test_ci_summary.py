"""O resumo do CI mostra resultados reais e trata logs e relatórios como dados não confiáveis."""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "ci_summary.py"
MAVEN = """
[INFO] Tests run: 4, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 0.4 s -- in a.UnitTest
[INFO] Tests run: 38, Failures: 0, Errors: 0, Skipped: 0
[INFO] Tests run: 52, Failures: 0, Errors: 0, Skipped: 0
"""


def call(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)  # noqa: S603


def job(folder: Path, log: str | None, outcome: str = "success", title: str = "Testes") -> tuple[str, str, Any]:
    source, summary, output = folder / "verify.log", folder / "summary.md", folder / "out" / "app.json"
    step = folder / "step.txt"
    if log is not None:
        source.write_text(log, encoding="utf-8")
    common = ("--title", title, "--log", str(source), "--outcome", outcome)
    result = call("job", *common, "--output", str(output), "--summary", str(summary), "--result", str(step))
    assert result.returncode == 0, result.stderr
    # uma linha só: o registro não consegue criar outra saída da etapa
    assert re.fullmatch(r"result=[^\n]+\n", step.read_text(encoding="utf-8"))
    return result.stdout, summary.read_text(encoding="utf-8"), json.loads(output.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        (MAVEN, "90 testes aprovados"),
        ("\x1b[32m91 passed\x1b[0m in 0.61s\n", "91 testes aprovados"),
        ("Success! 5 passed, 0 failed.\nSuccess! 21 passed, 0 failed.\n", "26 testes aprovados"),
        (
            "Summary: 15 resources found parsing stdin - Valid: 15, Invalid: 0, Errors: 0, Skipped: 0\n"
            "Summary: 3 resources found parsing stdin - Valid: 3, Invalid: 0, Errors: 0, Skipped: 0\n",
            "18 recursos válidos",
        ),
        ("nada para contar\n", "Concluído sem erros"),
    ],
)
def test_successful_job_shows_what_was_checked(tmp_path: Path, log: str, expected: str) -> None:
    stdout, summary, data = job(tmp_path, log)
    assert "\n::notice title=Testes::" in stdout
    assert expected in stdout
    assert "Aprovado" in summary
    assert expected in summary
    assert data == {"title": "Testes", "details": [expected]}


def test_failed_tests_are_counted(tmp_path: Path) -> None:
    stdout, summary, _ = job(tmp_path, "1 failed, 90 passed in 1.2s\n", "failure")
    assert "\n::error title=Testes::" in stdout
    assert "90 testes aprovados, 1 reprovado" in stdout
    assert "Reprovado" in summary
    assert "1 failed, 90 passed" in summary


def test_failed_maven_tests_are_counted(tmp_path: Path) -> None:
    log = "[ERROR] Tests run: 10, Failures: 1, Errors: 2, Skipped: 3\n"
    assert "4 testes aprovados, 3 reprovados" in job(tmp_path, log, "failure")[0]


@pytest.mark.parametrize("outcome", ["failure", "cancelled", "skipped", ""])
def test_job_without_success_or_log_is_never_shown_as_approved(tmp_path: Path, outcome: str) -> None:
    stdout, summary, data = job(tmp_path, None, outcome)
    assert "\n::error " in stdout
    assert "Aprovado" not in stdout + summary
    assert "sem erros" not in json.dumps(data, ensure_ascii=False)


def test_success_without_log_does_not_invent_a_result(tmp_path: Path) -> None:
    stdout, _, data = job(tmp_path, None)
    assert "sem erros" not in stdout
    assert data["details"] == ["Sem detalhes: o registro não foi encontrado"]


def test_log_cannot_escape_the_code_block(tmp_path: Path) -> None:
    _, summary, _ = job(tmp_path, "```\n<script>alert(1)</script> @todos\n::error::falso\n", "failure")
    assert summary.count("```") == 2
    assert "<script>" in summary.split("```")[1]


def test_title_and_message_cannot_create_another_command(tmp_path: Path) -> None:
    stdout, _, _ = job(tmp_path, "ok\n", title="a,b:c\n::error::falso%")
    commands = [line for line in stdout.splitlines() if line.lstrip().startswith("::")]
    assert len(commands) == 1
    assert "title=a%2Cb%3Ac%0A%3A%3Aerror%3A%3Afalso%25::" in commands[0]


def test_known_job_shows_its_tool_purpose_and_command_in_the_log(tmp_path: Path) -> None:
    stdout, summary, _ = job(tmp_path, MAVEN, title="API Java: testes")
    for text in (stdout, summary):
        assert "Maven e JUnit" in text
        assert "Regras, segurança e acesso a um PostgreSQL real" in text
        assert "90 testes aprovados" in text
    assert "scripts/verify.sh app" in stdout
    note = next(line for line in stdout.splitlines() if line.startswith("::notice"))
    assert "Maven e JUnit" in note


@pytest.mark.parametrize(
    ("log", "outcome", "expected"),
    [
        (MAVEN, "success", "aprovado (90 testes aprovados)"),
        # os testes passam, mas a etapa falha, por exemplo, pela cobertura
        (MAVEN, "failure", "reprovado (90 testes aprovados)"),
        ("1 failed, 90 passed in 1.2s\n", "failure", "reprovado (90 testes aprovados, 1 reprovado)"),
        (None, "failure", "reprovado (Sem detalhes: o registro não foi encontrado)"),
    ],
)
def test_step_name_shows_the_result(tmp_path: Path, log: str | None, outcome: str, expected: str) -> None:
    job(tmp_path, log, outcome)
    assert (tmp_path / "step.txt").read_text(encoding="utf-8") == f"result={expected}\n"
