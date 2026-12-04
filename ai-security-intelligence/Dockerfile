# syntax=docker/dockerfile:1.17
FROM ghcr.io/astral-sh/uv:0.13.8@sha256:5cc1805e2426484abca4ad46ea783bab281fdb225fd82d8ce6d66a81254bac85 AS uv

# Mesma versão menor do Python da imagem final (3.13): as dependências têm partes compiladas.
FROM docker.io/library/python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
# --frozen instala exatamente o uv.lock, com os hashes conferidos. --no-build recusa código de instalação de terceiros.
RUN uv export --frozen --no-dev --no-emit-project --quiet --output-file requirements.txt \
  && uv pip install --quiet --python /usr/local/bin/python3 --target /deps --require-hashes --no-build -r requirements.txt

FROM gcr.io/distroless/python3-debian13:nonroot@sha256:72de1dda9d4c52c370e2ef2d93c28e3e1a8193c92058b7dfa42bace38a83d114
WORKDIR /app
COPY --from=build /deps /deps
COPY paynorte_ai paynorte_ai
ENV PYTHONPATH=/app:/deps PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PAYNORTE_AI_HOST=0.0.0.0 PAYNORTE_AI_DATABASE=/data/analyses.db PAYNORTE_AI_IDENTITY=workload-identity
USER 65532:65532
EXPOSE 8090 8091
ENTRYPOINT ["python3", "-m", "paynorte_ai"]
