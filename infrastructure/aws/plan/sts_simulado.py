"""STS simulado para o terraform plan do CI.

O plan usa o Terraform e o provider da AWS de verdade. Sem conta, a única chamada que ele faz, GetCallerIdentity, é respondida
aqui com a conta fictícia do ambiente. Qualquer outra chamada é registrada e recusada: o plan nunca usa uma resposta inventada.

Uso: CONTA_SIMULADA=111111111111 python3 sts_simulado.py 4599
"""

from __future__ import annotations

import os
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

RESPOSTA = (
    '<GetCallerIdentityResponse xmlns="https://sts.amazonaws.com/doc/2011-06-15/"><GetCallerIdentityResult>'
    "<Arn>arn:aws:iam::{conta}:user/plan-simulado</Arn><UserId>AIDAPLANSIMULADO</UserId><Account>{conta}</Account>"
    "</GetCallerIdentityResult><ResponseMetadata><RequestId>00000000-0000-0000-0000-000000000000</RequestId>"
    "</ResponseMetadata></GetCallerIdentityResponse>"
)


class StsSimulado(BaseHTTPRequestHandler):
    conta = ""

    def do_POST(self) -> None:
        tamanho = int(self.headers.get("Content-Length", "0"))
        acao = urllib.parse.parse_qs(self.rfile.read(tamanho).decode()).get("Action", ["?"])[0]
        print(f"STS simulado: {acao}", file=sys.stderr, flush=True)
        if acao != "GetCallerIdentity":
            self.send_response(400)
            self.end_headers()
            return
        corpo = RESPOSTA.format(conta=self.conta).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/xml")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_: object) -> None:
        """Cada chamada já é registrada em do_POST."""


def main() -> None:
    conta = os.environ.get("CONTA_SIMULADA", "")
    if not (conta.isdigit() and len(conta) == 12):
        sys.exit("CONTA_SIMULADA precisa ter 12 dígitos")
    StsSimulado.conta = conta
    # só na interface local: nada de fora do runner alcança o simulador
    HTTPServer(("127.0.0.1", int(sys.argv[1])), StsSimulado).serve_forever()


if __name__ == "__main__":
    main()
