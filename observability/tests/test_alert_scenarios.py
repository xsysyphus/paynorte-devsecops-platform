"""Cenários dos alertas com os mesmos rótulos do cluster: namespace, pod e duas réplicas.

Os testes em prometheus/tests conferem o texto e os valores. Estes pegam outro tipo de erro: regra que só funciona
sem os rótulos reais, porque o Prometheus não consegue combinar séries com rótulos diferentes.
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = [str(path) for path in sorted((ROOT / "prometheus" / "rules").glob("*.yaml"))]
APP = {"application": "payments-api", "namespace": "paynorte-dev"}
CONTAINER = {"namespace": "paynorte-dev", "pod": "api-a", "container": "payments-api"}


def series(metric, values, /, **labels):
    text = ",".join(f'{key}="{value}"' for key, value in labels.items())
    return {"series": f"{metric}{{{text}}}", "values": values}


def pods(metric, values, /, **labels):
    """A mesma métrica em duas réplicas."""
    return [series(metric, values, pod=pod, **APP, **labels) for pod in ("api-a", "api-b")]


def http(status, values):
    labels = {"method": "GET", "uri": "/api/v1/payments", "outcome": "X"}
    return pods("http_server_requests_seconds_count", values, status=status, **labels)


def lookups(outcome, values):
    return pods("pix_key_lookups_total", values, outcome=outcome)


def up(*values):
    return [
        series("up", value, job="payments-api", namespace="paynorte-dev", pod=f"api-{index}")
        for index, value in enumerate(values)
    ]


def latency(fast, total):
    labels = {"method": "GET", "uri": "/api/v1/payments", "status": "200", "outcome": "SUCCESS"}
    buckets = (("0.1", fast), ("0.5", fast), ("1.0", total), ("+Inf", total))
    found = [
        item for le, value in buckets for item in pods("http_server_requests_seconds_bucket", value, le=le, **labels)
    ]
    return found + pods("http_server_requests_seconds_count", total, **labels)


def oom(restarts):
    reason = series("kube_pod_container_status_last_terminated_reason", "1x60", reason="OOMKilled", **CONTAINER)
    return [reason, series("kube_pod_container_status_restarts_total", restarts, **CONTAINER)]


def memory(used):
    limit = series(
        "kube_pod_container_resource_limits", "1000x40", resource="memory", unit="bytes", node="n", **CONTAINER
    )
    return [series("container_memory_working_set_bytes", used, id="/x", image="i", name="n", **CONTAINER), limit]


def throttling(throttled):
    return [
        series("container_cpu_cfs_throttled_periods_total", throttled, id="/x", **CONTAINER),
        series("container_cpu_cfs_periods_total", "0+600x40", id="/x", **CONTAINER),
    ]


def replicas(available):
    labels = {"namespace": "paynorte-dev", "deployment": "payments-api"}
    return [
        series("kube_deployment_status_replicas_available", available, **labels),
        series("kube_deployment_spec_replicas", "2x40", **labels),
    ]


def kyverno(available):
    labels = {"namespace": "kyverno", "deployment": "kyverno-admission-controller"}
    return [series("kube_deployment_status_replicas_available", available, **labels)]


def hikari(active):
    return pods("hikaricp_connections_active", active, pool="p") + pods("hikaricp_connections_max", "10x40", pool="p")


def auth(reason, values):
    return pods("security_auth_failures_total", values, reason=reason)


def suspicious(values):
    return pods("security_suspicious_events_total", values, type="pix_enumeration")


# alerta, situação, séries, minuto avaliado e se deve disparar
SCENARIOS = [
    ("APIForaDoAr", "todas as réplicas fora", up("0x40", "0x40"), 30, True),
    ("APIForaDoAr", "métrica ausente", [series("outra", "1x40")], 30, True),
    ("APIForaDoAr", "no ar e sem tráfego", up("1x40", "1x40"), 30, False),
    ("APIForaDoAr", "uma de duas réplicas fora", up("1x40", "0x40"), 30, False),
    ("Erro5xxElevado", "100% de erro", http("500", "0+60x40"), 30, True),
    ("Erro5xxElevado", "100% de erro com pouco tráfego", http("500", "0+6x40"), 30, True),
    ("Erro5xxElevado", "0,1% de erro", http("200", "0+5994x40") + http("500", "0+6x40"), 30, False),
    ("Erro5xxElevado", "sem tráfego", http("200", "0x40") + http("500", "0x40"), 30, False),
    ("SLOBurnRateCritico", "5% de erro por 2 horas", http("200", "0+570x130") + http("500", "0+30x130"), 125, True),
    (
        "SLOBurnRateCritico",
        "pico de 3 minutos",
        http("200", "0+600x140") + http("500", "0x118 30+30x3 120x20"),
        123,
        False,
    ),
    ("SLOBurnRateCritico", "sem tráfego", http("200", "0x140") + http("500", "0x140"), 125, False),
    ("SLOBurnRateAviso", "1% de erro por 8 horas", http("200", "0+594x490") + http("500", "0+6x490"), 480, True),
    ("SLOBurnRateAviso", "0,1% de erro", http("200", "0+5994x490") + http("500", "0+6x490"), 480, False),
    ("LatenciaP95Alta", "metade acima de 500 ms", latency("0+30x40", "0+60x40"), 30, True),
    ("LatenciaP95Alta", "quase tudo rápido", latency("0+59x40", "0+60x40"), 30, False),
    ("HikariPoolSaturado", "10 de 10 conexões", hikari("10x40"), 30, True),
    ("HikariPoolSaturado", "5 de 10 conexões", hikari("5x40"), 30, False),
    ("EnumeracaoPix", "90% não encontradas", lookups("found", "0+60x40") + lookups("not_found", "0+540x40"), 30, True),
    (
        "EnumeracaoPix",
        "20% não encontradas",
        lookups("found", "0+480x40") + lookups("not_found", "0+120x40"),
        30,
        False,
    ),
    ("EnumeracaoPix", "sem consultas", lookups("found", "0x40") + lookups("not_found", "0x40"), 30, False),
    ("TaxaBloqueioElevada", "50% bloqueadas", lookups("found", "0+60x40") + lookups("blocked", "0+60x40"), 30, True),
    ("TaxaBloqueioElevada", "1% bloqueadas", lookups("found", "0+99x40") + lookups("blocked", "0+1x40"), 30, False),
    ("VarreduraPixBloqueada", "uma recusa nas duas réplicas", suspicious("0x25 1x15"), 27, True),
    ("VarreduraPixBloqueada", "recusa antiga", suspicious("0x10 1x30"), 30, False),
    ("VarreduraPixBloqueada", "nenhuma recusa", suspicious("0x40"), 30, False),
    # cada réplica fica abaixo do limite, e a soma das duas fica acima
    ("FalhasAutenticacaoInvalid", "ataque dividido", auth("invalid", "0+20x40"), 30, True),
    ("FalhasAutenticacaoInvalid", "poucas falhas", auth("invalid", "0+5x40"), 30, False),
    ("FalhasAutenticacaoForbidden", "ataque dividido", auth("forbidden", "0+4x40"), 30, True),
    ("FalhasAutenticacaoForbidden", "poucas falhas", auth("forbidden", "0+1x40"), 30, False),
    ("FalhasAutenticacaoMissing", "ataque dividido", auth("missing", "0+8x40"), 30, True),
    ("FalhasAutenticacaoMissing", "poucas falhas", auth("missing", "0+2x40"), 30, False),
    ("OOMKilled", "reinício novo", oom("3x27 4x30"), 30, True),
    ("OOMKilled", "falha antiga, sem novo reinício", oom("3x60"), 50, False),
    ("MemoriaContainerAlta", "95% do limite", memory("950x40"), 30, True),
    ("MemoriaContainerAlta", "50% do limite", memory("500x40"), 30, False),
    ("CPUThrottlingAlto", "50% dos períodos", throttling("0+300x40"), 30, True),
    ("CPUThrottlingAlto", "5% dos períodos", throttling("0+30x40"), 30, False),
    ("ReplicasAbaixoEsperado", "1 de 2", replicas("1x40"), 30, True),
    ("ReplicasAbaixoEsperado", "2 de 2", replicas("2x40"), 30, False),
    ("KyvernoForaDoAr", "0 réplica", kyverno("0x40"), 30, True),
    ("KyvernoForaDoAr", "1 réplica", kyverno("1x40"), 30, False),
]


def fires(alert, input_series, minute):
    """Diz se o alerta dispara. Espera uma lista vazia: se o promtool falhar e mostrar o alerta, ele disparou."""
    check = {"eval_time": f"{minute}m", "alertname": alert, "exp_alerts": []}
    test = {"interval": "1m", "input_series": input_series, "alert_rule_test": [check]}
    content = {"rule_files": RULES, "evaluation_interval": "1m", "tests": [test]}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "test.json"
        path.write_text(json.dumps(content), encoding="utf-8")
        result = subprocess.run(["promtool", "test", "rules", str(path)], capture_output=True, text=True, check=False)
    output = result.stdout + result.stderr
    if result.returncode != 0 and f'alertname="{alert}"' not in output:
        raise AssertionError(f"o promtool falhou: {output[-600:]}")
    return result.returncode != 0


class AlertScenarios(unittest.TestCase):
    def test_scenarios(self):
        for alert, situation, input_series, minute, expected in SCENARIOS:
            with self.subTest(alerta=alert, situação=situation):
                self.assertEqual(fires(alert, input_series, minute), expected)

    def test_every_alert_has_a_firing_and_a_quiet_scenario(self):
        text = "".join(Path(path).read_text(encoding="utf-8") for path in RULES)
        alerts = {line.split("alert:")[1].strip() for line in text.splitlines() if "- alert:" in line}
        for expected in (True, False):
            self.assertEqual({item[0] for item in SCENARIOS if item[4] is expected}, alerts)


if __name__ == "__main__":
    unittest.main()
