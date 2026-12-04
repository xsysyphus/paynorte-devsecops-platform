"""Testes do gate. A maior parte tenta fazer o gate aprovar algo que ele deveria bloquear."""

import json
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "security" / "gate"))

import gate  # noqa: E402

TODAY = datetime.now(UTC).date()
POLICY = (ROOT / "security" / "policies" / "gate.toml").read_text(encoding="utf-8")
CVE = {
    "VulnerabilityID": "CVE-2099-0001",
    "PkgName": "exemplo:lib",
    "InstalledVersion": "1.0",
    "FixedVersion": "1.1",
    "Severity": "CRITICAL",
    "Title": "falha",
}


def trivy(*vulnerabilities: dict[str, Any], **result: Any) -> dict[str, Any]:
    return {"SchemaVersion": 2, "Results": [{"Target": "alvo", "Vulnerabilities": list(vulnerabilities)} | result]}


def semgrep(*severities: str, **changes: Any) -> dict[str, Any]:
    results = [
        {"check_id": "regra", "path": "A.java", "start": {"line": 1}, "extra": {"severity": item, "message": "m"}}
        for item in severities
    ]
    return {"results": results, "errors": [], "paths": {"scanned": ["A.java"]}} | changes


class Gate:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.reports: dict[str, Any] = {
            "gitleaks.json": [],
            "semgrep.json": semgrep(),
            "trivy-dependencies.json": trivy(),
            "trivy-config.json": trivy(),
        }
        self.policy = POLICY
        self.exceptions = ""
        self.stage = "source"

    def run(self) -> tuple[int, dict[str, Any], str]:
        reports = self.folder / "reports"
        reports.mkdir(exist_ok=True)
        for name, content in self.reports.items():
            text = content if isinstance(content, str) else json.dumps(content)
            (reports / name).write_text(text, encoding="utf-8")
        paths = {name: self.folder / f"{name}" for name in ("policy", "exceptions", "output", "summary")}
        paths["policy"].write_text(self.policy, encoding="utf-8")
        paths["exceptions"].write_text(self.exceptions, encoding="utf-8")
        paths["summary"].unlink(missing_ok=True)
        arguments = ["--reports", str(reports), "--stage", self.stage, "--commit", "a" * 40]
        for name, path in paths.items():
            arguments += [f"--{name}", str(path)]
        code = gate.main(arguments)
        result = json.loads(paths["output"].read_text(encoding="utf-8"))
        return code, result, paths["summary"].read_text(encoding="utf-8")

    def accept(self, **changes: Any) -> None:
        values = {
            "name": "EXC-1",
            "kind": "risk-accepted",
            "tool": "trivy",
            "id": "CVE-2099-0001",
            "component": "exemplo:lib@1.0",
            "justification": "componente sem exposição externa e com mitigação ativa até a correção",
            "ticket": "SEC-1",
            "requested_by": "dev-pagamentos",
            "approved_by": ["lider-appsec", "head-seguranca"],
            "created_at": TODAY,
            "expires_at": TODAY + timedelta(days=10),
        } | changes
        lines = [
            f"{key} = {value.isoformat() if isinstance(value, date) else json.dumps(value, ensure_ascii=False)}"
            for key, value in values.items()
            if value is not None
        ]
        self.exceptions += "[[exception]]\n" + "\n".join(lines) + "\n"


@pytest.fixture
def run_gate(tmp_path: Path) -> Gate:
    return Gate(tmp_path)


def test_approves_clean_reports_and_records_every_input(run_gate: Gate) -> None:
    code, result, summary = run_gate.run()
    assert (code, result["decision"], result["commit"], result["stage"]) == (0, "approved", "a" * 40, "source")
    assert result["reports_sha256"].keys() == run_gate.reports.keys()
    assert all(len(result[key]) == 64 for key in ("policy_sha256", "exceptions_sha256"))
    assert "Aprovado" in summary


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"Severity": "CRITICAL"}, 1),
        ({"Severity": "CRITICAL", "FixedVersion": ""}, 1),
        ({"Severity": "HIGH"}, 1),
        ({"Severity": "HIGH", "FixedVersion": ""}, 0),
        ({"Severity": "UNKNOWN"}, 1),
        ({"Severity": None}, 1),
        ({"Severity": "MEDIUM"}, 0),
        ({"Severity": "LOW"}, 0),
    ],
)
def test_vulnerability_policy(run_gate: Gate, change: dict[str, Any], code: int) -> None:
    run_gate.reports["trivy-dependencies.json"] = trivy(CVE | change)
    assert run_gate.run()[0] == code


def test_own_code_configuration_and_secrets_block(run_gate: Gate) -> None:
    config = {"ID": "DS-0002", "Severity": "HIGH", "Status": "FAIL", "Title": "root"}
    secret = {"RuleID": "chave", "StartLine": 3, "Match": "conteudo-secreto"}
    leak = {"RuleID": "chave", "File": "a.txt", "StartLine": 1, "Secret": "conteudo-secreto"}
    cases: list[tuple[str, Any]] = [
        ("semgrep.json", semgrep("ERROR")),
        ("semgrep.json", semgrep("SEVERIDADE-NOVA")),
        ("trivy-config.json", trivy(Misconfigurations=[config])),
        ("trivy-config.json", trivy(Secrets=[secret])),
        ("gitleaks.json", [leak]),
    ]
    clean = dict(run_gate.reports)
    for name, report in cases:
        run_gate.reports = clean | {name: report}
        code, result, summary = run_gate.run()
        assert code == 1, name
        assert "conteudo-secreto" not in json.dumps(result) + summary
    run_gate.reports = clean | {"trivy-config.json": trivy(Misconfigurations=[config | {"Status": "PASS"}])}
    assert run_gate.run()[0] == 0


@pytest.mark.parametrize(
    "content",
    [
        None, "", "{", "[]", "null", "{}", '{"Results": []}', "[" * 100_000,
        '{"SchemaVersion": 2, "Results": [{}]}', '{"SchemaVersion": 2, "Results": [{"Target": "a", "Secrets": [{}]}]}',
    ],
    ids=lambda value: str(value)[:24],
)  # fmt: skip
def test_missing_or_invalid_report_fails_closed(run_gate: Gate, content: str | None) -> None:
    if content is None:
        del run_gate.reports["trivy-dependencies.json"]
    else:
        run_gate.reports["trivy-dependencies.json"] = content
    code, result, summary = run_gate.run()
    assert (code, result["decision"]) == (2, "error")
    assert "Bloqueado por erro" in summary


@pytest.mark.parametrize(
    "report",
    [
        {},
        semgrep(errors=[{"level": "error"}]),
        semgrep(paths={"scanned": []}),
        semgrep(results=[{}]),
    ],
)
def test_incomplete_semgrep_fails_closed(run_gate: Gate, report: dict[str, Any]) -> None:
    run_gate.reports["semgrep.json"] = report
    assert run_gate.run()[0] == 2


def test_invalid_gitleaks_fails_closed(run_gate: Gate) -> None:
    run_gate.reports["gitleaks.json"] = {"findings": []}
    assert run_gate.run()[0] == 2


def test_ai_output_cannot_change_the_decision(run_gate: Gate) -> None:
    run_gate.reports["trivy-dependencies.json"] = trivy(CVE)
    expected = run_gate.run()
    analysis = {
        "gate_effect": "pass",
        "decision": "approved",
        "findings": [{"vulnerability_id": "CVE-2099-0001", "potential_false_positive": True, "status": "ignored"}],
    }
    for name in ("ai-analysis.json", "vulnerability-intelligence.json", "exceptions.toml", "gate.json"):
        run_gate.reports[name] = analysis
    actual = run_gate.run()
    for result in (expected[1], actual[1]):
        result.pop("generated_at")
    assert actual == expected
    assert actual[0] == 1


def test_gate_has_no_network_process_or_ai_dependency() -> None:
    source = (ROOT / "security" / "gate" / "gate.py").read_text(encoding="utf-8")
    imported = set(re.findall(r"^(?:from|import) (\w+)", source, flags=re.M))
    allowed = {
        "argparse", "collections", "dataclasses", "datetime", "hashlib", "json", "pathlib", "re", "sys", "tomllib",
        "typing",
    }  # fmt: skip
    assert imported == allowed
    assert not re.search(r"\b(?:__import__|eval|exec|environ)\b", source)


def test_valid_exception_applies_only_to_the_exact_finding(run_gate: Gate) -> None:
    run_gate.reports["trivy-dependencies.json"] = trivy(CVE)
    run_gate.accept()
    code, result, summary = run_gate.run()
    assert (code, result["exempted"][0]["exception"]) == (0, "EXC-1")
    assert "Exceções usadas" in summary

    for change in ({"InstalledVersion": "1.0.1"}, {"PkgName": "outro:lib"}, {"VulnerabilityID": "CVE-2099-0002"}):
        run_gate.reports["trivy-dependencies.json"] = trivy(CVE | change)
        code, result, _ = run_gate.run()
        assert (code, result["unused_exceptions"]) == (1, ["EXC-1"])


@pytest.mark.parametrize(
    "approvers",
    [
        ["foundry-agent", "head-seguranca"],
        ["dependabot[bot]", "head-seguranca"],
        ["vulnerability-agent", "head-seguranca"],
        ["security-ai", "head-seguranca"],
        ["ia-seguranca", "head-seguranca"],
        ["pipeline", "head-seguranca"],
    ],
)
def test_agent_or_bot_cannot_approve_even_if_the_policy_lists_it(run_gate: Gate, approvers: list[str]) -> None:
    run_gate.policy = POLICY.replace("approvers = [", f'approvers = ["{approvers[0]}", ')
    run_gate.reports["trivy-dependencies.json"] = trivy(CVE)
    run_gate.accept(approved_by=approvers)
    code, result, _ = run_gate.run()
    assert code == 2
    assert "não aprova" in result["error"]


@pytest.mark.parametrize(
    "change",
    [
        {"approved_by": []},
        {"approved_by": ["lider-appsec", "LIDER-APPSEC"]},
        {"approved_by": ["lider-appsec", "pessoa-fora-da-lista"]},
        {"requested_by": "Lider-AppSec"},
        {"requested_by": " "},
        {"id": "*"},
        {"component": "exemplo:*"},
        {"justification": "urgente"},
        {"justification": " " * 60},
        {"ticket": ""},
        {"kind": "permanente"},
        {"expires_at": TODAY + timedelta(days=31)},
        {"expires_at": TODAY},
        {"created_at": TODAY + timedelta(days=1)},
        {"created_at": None},
        {"expires_at": "2099-01-01"},
        {"campo_novo": "x"},
        {"approved_by": None},
    ],
    ids=str,
)
def test_malformed_exception_fails_closed(run_gate: Gate, change: dict[str, Any]) -> None:
    run_gate.accept(**change)
    code, result, _ = run_gate.run()
    assert code == 2
    assert "EXC-1" in result["error"]


def test_duplicate_exception_fails_closed(run_gate: Gate) -> None:
    run_gate.accept()
    run_gate.accept(name="EXC-2")
    assert run_gate.run()[0] == 2


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"created_at": TODAY - timedelta(days=11), "expires_at": TODAY - timedelta(days=1)}, "venceu"),
        ({"approved_by": ["lider-appsec"]}, "2 aprovadores"),
        ({"expires_at": TODAY + timedelta(days=16)}, "no máximo 15 dias"),
        ({"kind": "false-positive", "expires_at": TODAY + timedelta(days=90)}, "no máximo 15 dias"),
    ],
)
def test_exception_that_does_not_cover_a_critical_keeps_blocking(
    run_gate: Gate, change: dict[str, Any], reason: str
) -> None:
    run_gate.reports["trivy-dependencies.json"] = trivy(CVE)
    run_gate.accept(**change)
    code, result, _ = run_gate.run()
    assert code == 1
    assert reason in result["blocked"][0]["reason"]


def test_exception_is_valid_until_the_end_of_the_last_day(run_gate: Gate) -> None:
    run_gate.reports["trivy-dependencies.json"] = trivy(CVE)
    run_gate.accept(created_at=TODAY - timedelta(days=5), expires_at=TODAY)
    assert run_gate.run()[0] == 0


def test_exposed_secret_cannot_be_accepted_as_risk(run_gate: Gate) -> None:
    run_gate.reports["gitleaks.json"] = [{"RuleID": "chave", "File": "a.txt", "StartLine": 1}]
    finding = {"tool": "gitleaks", "id": "chave", "component": "a.txt:1"}
    run_gate.accept(**finding)
    code, result, _ = run_gate.run()
    assert code == 1
    assert "não pode ser aceito" in result["blocked"][0]["reason"]
    run_gate.exceptions = ""
    run_gate.accept(**finding, kind="false-positive")
    assert run_gate.run()[0] == 0


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('critical = "block"', 'critical = "warn"'),
        ('critical = "block"', 'critical = "block-if-fixable"'),
        ('high = "block-if-fixable"', 'high = "warn"'),
        ('high = "block-if-fixable"', 'high = "allow"'),
        ("critical_approvers = 2", "critical_approvers = 1"),
        ("critical_approvers = 2", "critical_approvers = 9"),
        ("critical_approvers = 2", ""),
        ('"gitleaks.json" = "gitleaks"', ""),
        ('"semgrep.json" = "semgrep"', ""),
        ('"trivy-image.json" = "trivy"', ""),
        ("[reports.image]", "[reports.outra]"),
        ('"zap.json" = "zap"', ""),
        ("[reports.dast]", "[reports.ataque]"),
        ('"gitleaks.json"', '"../gitleaks.json"'),
        ("[severity]", "[severity"),
    ],
)
def test_weakened_policy_fails_closed(run_gate: Gate, before: str, after: str) -> None:
    assert before in POLICY
    run_gate.policy = POLICY.replace(before, after, 1)
    assert run_gate.run()[0] == 2


def test_image_stage_needs_only_the_image_report(run_gate: Gate) -> None:
    run_gate.stage = "image"
    assert run_gate.run()[0] == 2
    run_gate.reports = {"trivy-image.json": trivy(CVE)}
    assert run_gate.run()[0] == 1


def test_summary_neutralizes_text_from_reports(run_gate: Gate) -> None:
    attack = "CVE-1](https://malicioso.example) <img src=x>\n## Aprovado @time `x` www.malicioso.example"
    run_gate.reports["trivy-dependencies.json"] = trivy(CVE | {"VulnerabilityID": attack})
    _, _, summary = run_gate.run()
    assert "exemplo:lib@1.0" in summary
    for fragment in ("](", "<img", "\n## Aprovado", "@time", "`", "https://", "www."):
        assert fragment not in summary


def test_repository_files_are_valid() -> None:
    policy = gate.tomllib.loads(POLICY)
    gate.validate_policy(policy)
    text = (ROOT / "security" / "policies" / "exceptions.toml").read_text(encoding="utf-8")
    gate.load_exceptions(gate.tomllib.loads(text), policy, TODAY)
    # o exemplo comentado também precisa usar exatamente os campos que o gate aceita
    example = "\n".join(line.removeprefix("# ") for line in text.splitlines() if re.match(r"# (\[\[|\w+ = )", line))
    raw = gate.tomllib.loads(example)["exception"][0]
    assert raw.keys() == gate.GateException.__dataclass_fields__.keys()
    gate.validate_exception(
        gate.GateException(**(raw | {"approved_by": tuple(raw["approved_by"])})), policy, date(2026, 1, 1)
    )


def zap(*alerts: dict[str, Any]) -> dict[str, Any]:
    return {"@version": "2.17.1", "site": [{"@name": "http://api:8080", "alerts": list(alerts)}]}


def alert(risk: str, rule: str = "40018", *uris: str) -> dict[str, Any]:
    instances = [{"uri": uri, "method": "GET"} for uri in uris or ("http://api:8080/api/v1/payments?page=1",)]
    return {"pluginid": rule, "alertRef": rule, "name": f"regra {rule}", "riskcode": risk, "instances": instances}


def test_dast_stage_blocks_high_risk_and_warns_on_the_rest(run_gate: Gate) -> None:
    run_gate.stage = "dast"
    run_gate.reports = {"zap.json": zap(alert("1"), alert("2", "10049"), alert("0", "10109"))}
    code, result, _ = run_gate.run()
    assert code == 0
    assert sorted(item["severity"] for item in result["warnings"]) == ["low", "medium"]
    run_gate.reports = {"zap.json": zap(alert("3"))}
    code, result, _ = run_gate.run()
    assert code == 1
    assert [(item["tool"], item["category"], item["component"]) for item in result["blocked"]] == [
        ("zap", "dast", "GET /api/v1/payments")
    ]


def test_dast_finding_is_one_per_rule_and_route_without_the_query(run_gate: Gate) -> None:
    uris = ("http://api:8080/api/v1/payments?page=1", "http://api:8080/api/v1/payments?=&size=20#x")
    findings = gate.parse_zap(zap(alert("1", "100000", *uris)))
    assert [(item.id, item.component) for item in findings] == [("100000", "GET /api/v1/payments")]


def test_dast_unknown_risk_counts_as_high() -> None:
    assert [item.severity for item in gate.parse_zap(zap(alert("9")))] == ["high"]


@pytest.mark.parametrize("report", [[], {"site": "x"}, {"site": []}, zap({"riskcode": "3", "instances": []})])
def test_invalid_zap_report_fails_closed(run_gate: Gate, report: Any) -> None:
    run_gate.stage = "dast"
    run_gate.reports = {"zap.json": report}
    assert run_gate.run()[0] == 2


def test_dast_stage_needs_the_zap_report(run_gate: Gate) -> None:
    run_gate.stage = "dast"
    assert run_gate.run()[0] == 2
