"""Todo alerta aponta para um roteiro de resposta que existe neste repositório."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = sorted((ROOT / "observability" / "prometheus" / "rules").glob("*.yaml"))
PREFIX = "https://github.com/xsysyphus/paynorte-devsecops-platform/blob/main/"


class Runbooks(unittest.TestCase):
    def test_every_alert_links_an_existing_runbook(self):
        for path in RULES:
            text = path.read_text(encoding="utf-8")
            alerts = re.findall(r"^\s+- alert: (\S+)", text, flags=re.M)
            links = re.findall(r'^\s+runbook_url: "([^"]+)"', text, flags=re.M)
            with self.subTest(arquivo=path.name):
                self.assertEqual(len(alerts), len(links), "alerta sem roteiro")
            for link in links:
                with self.subTest(arquivo=path.name, roteiro=link):
                    self.assertTrue(link.startswith(PREFIX), "o link precisa abrir no GitHub")
                    self.assertTrue((ROOT / link.removeprefix(PREFIX)).is_file(), "roteiro inexistente")


if __name__ == "__main__":
    unittest.main()
