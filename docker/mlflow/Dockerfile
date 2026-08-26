# Self-hosted MLflow tracking server and model registry — ROADMAP.md P12.4 T5.
#
# TECH_STACK.md 3 ratifies "Self-hosted MLflow with aliases; registry on our
# Postgres" as Primary and Production Approved, so this image implements an
# existing decision rather than taking a new one. No ADR is required and none is
# authored here.
#
# WHY A CUSTOM IMAGE, on the ADR-0017 precedent.
#
# The official image ships no PostgreSQL driver, so `mlflow server
# --backend-store-uri postgresql://...` fails at startup with a bare
# ModuleNotFoundError. The driver is a package install on top of a pinned
# official image -- the same shape as docker/postgres, and for the same reason:
# the capability is ratified, only the packaging is missing.
#
# VERSIONS ARE PINNED EXACTLY, both of them. The server tag and the driver move
# independently, and a server that silently changed minor version underneath a
# pinned client is the drift TECH_STACK.md 9 pins exist to prevent. The Python
# client floor in pyproject.toml is held to the same 2.22 line.
FROM ghcr.io/mlflow/mlflow:v2.22.1

ARG PSYCOPG2_VERSION=2.9.10

RUN pip install --no-cache-dir "psycopg2-binary==${PSYCOPG2_VERSION}"
