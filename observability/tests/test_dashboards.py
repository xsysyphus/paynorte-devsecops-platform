"""Testes dos dashboards Grafana: JSON válido, uid único, sem sobreposição,
todas as métricas permitidas, todo painel tem título e unidade."""

import json
import os
import unittest

DASHBOARDS_DIR = "grafana/dashboards"

ALLOWED_METRICS = {
    "http_server_requests_seconds_bucket",
    "http_server_requests_seconds_count",
    "http_server_requests_seconds_sum",
    "pix_key_lookups_total",
    "security_auth_failures_total",
    "security_suspicious_events_total",
    "payments_requests_total",
    "jvm_memory_used_bytes",
    "jvm_memory_max_bytes",
    "jvm_gc_pause_seconds_sum",
    "jvm_gc_pause_seconds_count",
    "jvm_threads_live_threads",
    "hikaricp_connections_active",
    "hikaricp_connections_max",
    "hikaricp_connections_pending",
    "up",
    "kube_pod_container_status_restarts_total",
    "kube_pod_container_status_last_terminated_reason",
    "kube_deployment_status_replicas_available",
    "kube_deployment_spec_replicas",
    "kube_pod_container_resource_limits",
    "container_cpu_usage_seconds_total",
    "container_memory_working_set_bytes",
    "container_cpu_cfs_throttled_periods_total",
    "container_cpu_cfs_periods_total",
    "kube_namespace_labels",
}

EXPECTED_UNITS = {
    "reqps",
    "percent",
    "s",
    "short",
    "bytes",
    "cpus",
}


class DashboardValidationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dashboards = {}
        for filename in os.listdir(DASHBOARDS_DIR):
            if filename.endswith(".json"):
                filepath = os.path.join(DASHBOARDS_DIR, filename)
                with open(filepath) as f:
                    cls.dashboards[filename] = json.load(f)

    def test_json_valid(self):
        """Cada arquivo deve conter JSON válido."""
        for name, dash in self.dashboards.items():
            self.assertIsInstance(dash, dict, f"{name} não é um objeto JSON válido")
            self.assertIn("panels", dash, f"{name} não tem 'panels'")
            self.assertIn("uid", dash, f"{name} não tem 'uid'")
            self.assertIn("title", dash, f"{name} não tem 'title'")

    def test_uid_unico(self):
        """Cada dashboard deve ter um uid único."""
        uids = {}
        for name, dash in self.dashboards.items():
            uid = dash["uid"]
            self.assertNotIn(uid, uids, f"UID duplicado '{uid}' em {name} (já usado em {uids.get(uid)})")
            uids[uid] = name

    def test_sem_sobreposicao(self):
        """Nenhum painel pode sobrepor outro no grid."""
        for name, dash in self.dashboards.items():
            positions = {}
            for panel in dash["panels"]:
                g = panel["gridPos"]
                for x in range(g["x"], g["x"] + g["w"]):
                    for y in range(g["y"], g["y"] + g["h"]):
                        pos = (x, y)
                        self.assertNotIn(
                            pos,
                            positions,
                            f"{name}: sobreposição em ({x},{y}) entre "
                            f"'{positions.get(pos)}' e '{panel.get('title', 'sem título')}'",
                        )
                        positions[pos] = panel.get("title", "sem título")

    def test_paineis_titulo_unidade(self):
        """Todo painel deve ter título e unidade configurada."""
        for name, dash in self.dashboards.items():
            for i, panel in enumerate(dash["panels"]):
                self.assertIn("title", panel, f"{name} painel {i}: sem título")
                self.assertIsNotNone(panel.get("title"), f"{name} painel {i}: título é None")
                self.assertIn("fieldConfig", panel, f"{name} painel {i} '{panel.get('title')}': sem fieldConfig")
                defaults = panel["fieldConfig"].get("defaults", {})
                self.assertIn(
                    "unit", defaults, f"{name} painel {i} '{panel['title']}': sem unit em fieldConfig.defaults"
                )

    def test_metricas_permitidas(self):
        """Toda métrica referenciada nos targets deve estar na lista permitida."""
        for name, dash in self.dashboards.items():
            for panel in dash["panels"]:
                for target in panel.get("targets", []):
                    expr = target.get("expr", "")
                    self._check_expr_metrics(expr, name, panel.get("title", "sem título"))

    def _check_expr_metrics(self, expr, dashboard_name, panel_title):
        """Extrai nomes de métricas de uma expressão PromQL e verifica."""
        import re

        # Encontra padrões como metric_name{ ou metric_name
        metric_pattern = re.findall(r"([a-z][a-z0-9_]*)\s*[\{\(]", expr)
        for metric in metric_pattern:
            if metric in ALLOWED_METRICS:
                continue
            # Palavras-chave e funções PromQL que podem parecer métricas
            promql_keywords = {
                "sum",
                "rate",
                "avg",
                "max",
                "min",
                "count",
                "histogram_quantile",
                "by",
                "on",
                "ignoring",
                "offset",
                "abs",
                "absent",
                "ceil",
                "floor",
                "round",
                "scalar",
                "vector",
                "label_replace",
                "label_join",
                "topk",
                "bottomk",
                "increase",
                "changes",
                "delta",
                "idelta",
                "deriv",
                "resets",
                "irate",
            }
            if metric not in promql_keywords:
                self.fail(f"{dashboard_name} painel '{panel_title}': métrica '{metric}' não está na lista permitida")

    def test_numero_paineis(self):
        """Cada dashboard deve ter entre 6 e 12 painéis."""
        for name, dash in self.dashboards.items():
            n = len(dash["panels"])
            self.assertGreaterEqual(n, 6, f"{name}: {n} painéis, mínimo 6")
            self.assertLessEqual(n, 12, f"{name}: {n} painéis, máximo 12")

    def test_schema_version(self):
        """Schema version deve ser 39 ou maior."""
        for name, dash in self.dashboards.items():
            sv = dash.get("schemaVersion", 0)
            self.assertGreaterEqual(sv, 39, f"{name}: schemaVersion {sv} deve ser >= 39")

    def test_datasource_variavel(self):
        """Deve existir variável de datasource do tipo datasource."""
        for name, dash in self.dashboards.items():
            templating = dash.get("templating", {}).get("list", [])
            ds_vars = [v for v in templating if v.get("type") == "datasource"]
            self.assertGreaterEqual(len(ds_vars), 1, f"{name}: sem variável datasource")

    def test_namespace_variavel(self):
        """Deve existir variável de namespace."""
        for name, dash in self.dashboards.items():
            templating = dash.get("templating", {}).get("list", [])
            ns_vars = [v for v in templating if v.get("name") == "namespace"]
            self.assertGreaterEqual(len(ns_vars), 1, f"{name}: sem variável 'namespace'")


if __name__ == "__main__":
    unittest.main()
