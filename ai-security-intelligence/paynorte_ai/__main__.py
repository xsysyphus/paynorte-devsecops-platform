"""Inicia o serviço: python -m paynorte_ai"""

import os

import uvicorn

from paynorte_ai.api.app import create_app
from paynorte_ai.config import Settings

if __name__ == "__main__":
    uvicorn.run(
        # os valores obrigatórios vêm das variáveis de ambiente
        create_app(Settings()),
        host=os.environ.get("PAYNORTE_AI_HOST", "127.0.0.1"),
        port=8090,
        server_header=False,
        timeout_graceful_shutdown=30,
    )
