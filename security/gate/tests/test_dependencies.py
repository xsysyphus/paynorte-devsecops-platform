"""O relatório de dependências só é aceito se tiver tudo o que o Maven resolveu."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "dependencies.py"
MAVEN = """
The following files have been resolved:
   org.example:web:jar:1.2.3:compile -- module org.example.web
   org.example:native:jar:linux-x86_64:4.5.6:runtime
"""
PACKAGES = ["br.com.paynorte:app@1.0.0", "org.example:web@1.2.3", "org.example:native@4.5.6"]


def report(packages: list[str], kind: str = "pom") -> str:
    items: list[dict[str, Any]] = [dict(zip(("Name", "Version"), item.split("@"), strict=True)) for item in packages]
    return json.dumps({"Results": [{"Type": kind, "Packages": items}]})


def run(folder: Path, maven: str | None, trivy: str | None) -> subprocess.CompletedProcess[str]:
    for name, content in (("maven.txt", maven), ("trivy.json", trivy)):
        if content is not None:
            (folder / name).write_text(content, encoding="utf-8")
    command = [sys.executable, str(SCRIPT), str(folder / "maven.txt"), str(folder / "trivy.json")]
    return subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603


def test_complete_report_is_accepted(tmp_path: Path) -> None:
    result = run(tmp_path, MAVEN, report(PACKAGES))
    assert result.returncode == 0, result.stderr
    assert "2" in result.stdout


@pytest.mark.parametrize("missing", ["org.example:web@1.2.3", "org.example:native@4.5.6"])
def test_missing_dependency_is_rejected_and_named(tmp_path: Path, missing: str) -> None:
    result = run(tmp_path, MAVEN, report([item for item in PACKAGES if item != missing]))
    assert result.returncode == 1
    assert missing in result.stderr


def test_different_version_is_rejected(tmp_path: Path) -> None:
    result = run(tmp_path, MAVEN, report([item.replace("1.2.3", "1.2.4") for item in PACKAGES]))
    assert result.returncode == 1
    assert "org.example:web@1.2.3" in result.stderr


def test_packages_from_other_ecosystems_do_not_count(tmp_path: Path) -> None:
    assert run(tmp_path, MAVEN, report(PACKAGES, kind="npm")).returncode == 1


@pytest.mark.parametrize(
    ("maven", "trivy"),
    [
        (None, report(PACKAGES)),
        ("", report(PACKAGES)),
        ("The following files have been resolved:\n   none\n", report(PACKAGES)),
        ("   org.example:web:jar:compile\n", report(PACKAGES)),
        (MAVEN, None),
        (MAVEN, ""),
        (MAVEN, "{"),
        (MAVEN, "[]"),
        (MAVEN, '{"Results": ["inesperado"]}'),
    ],
)
def test_missing_or_invalid_input_is_an_error(tmp_path: Path, maven: str | None, trivy: str | None) -> None:
    result = run(tmp_path, maven, trivy)
    assert result.returncode == 2
    # o Python também usa o código 2 quando não encontra o script: a mensagem prova que a conferência rodou
    assert "não foi possível conferir as dependências" in result.stderr


def test_dependency_without_version_was_not_analyzed(tmp_path: Path) -> None:
    trivy = json.loads(report(PACKAGES))
    del trivy["Results"][0]["Packages"][1]["Version"]
    result = run(tmp_path, MAVEN, json.dumps(trivy))
    assert result.returncode == 1
    assert "org.example:web@1.2.3" in result.stderr


def test_report_without_results_is_rejected(tmp_path: Path) -> None:
    result = run(tmp_path, MAVEN, "{}")
    assert result.returncode == 1
    assert "faltam 2 de 2" in result.stderr
