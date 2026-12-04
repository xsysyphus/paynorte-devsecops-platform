# syntax=docker/dockerfile:1.17
FROM ghcr.io/astral-sh/uv:0.13.8@sha256:5cc1805e2426484abca4ad46ea783bab281fdb225fd82d8ce6d66a81254bac85 AS uv

# Chainguard: reconstruída todo dia, sem vulnerabilidade conhecida na varredura. A -dev só serve para instalar.
FROM cgr.dev/chainguard/python:latest-dev@sha256:be3186ca62d4036a6cdcecb13150314783c36655b14579d96edb30c930d8c0cf AS build
USER root
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
# --frozen instala exatamente o uv.lock, com os hashes conferidos. --no-build recusa código de instalação de terceiros.
RUN uv export --frozen --no-dev --no-emit-project --quiet --output-file requirements.txt \
  && uv pip install --quiet --python /usr/bin/python3 --target /deps --require-hashes --no-build -r requirements.txt

# Mesma imagem da etapa anterior, sem shell nem gerenciador de pacotes.
FROM cgr.dev/chainguard/python:latest@sha256:9e1ced6245829bfad6afeff01bdeda27fef74a98881ef638ca7d5a84daf53b68
WORKDIR /app
COPY --from=build /deps /deps
COPY paynorte_ai paynorte_ai
ENV PYTHONPATH=/app:/deps PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PAYNORTE_AI_HOST=0.0.0.0 PAYNORTE_AI_DATABASE=/data/analyses.db PAYNORTE_AI_IDENTITY=workload-identity
USER 65532:65532
EXPOSE 8090 8091
ENTRYPOINT ["python3", "-m", "paynorte_ai"]
