# PostgreSQL 17 with Apache AGE and pgvector — ADR-0017.
#
# ADR-0017 dissolved a three-way collision: no published PG17 image carries both
# AGE and pgvector, but both are PGDG *apt packages*, and the official postgres
# image already has the PGDG repository configured. So this is a package install,
# not a source build, and it needs no constitutional amendment.
#
# AGE IS INSTALLED BUT NOT LOAD-BEARING. ADR-0017 ratified the graph projection
# in SQL: a recursive CTE measured 0.95 ms median at 100k nodes / 1M edges
# against AGE's 39.27 ms at one hundredth the scale — roughly 40x slower. AGE is
# here for Cypher exploration only. Nothing in the platform may depend on it.
#
# Versions are PINNED EXACTLY. `postgresql-17-age` is `1.7.0~rc0`, a release
# candidate, and that is the rider ADR-0022 attached to the ratification: an
# unpinned install would silently move off the version the decision was taken
# against.
FROM postgres:17.2-bookworm

ARG AGE_VERSION=1.7.0~rc0-1.pgdg12+1
ARG PGVECTOR_VERSION=0.8.6-1.pgdg12+1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        "postgresql-17-age=${AGE_VERSION}" \
        "postgresql-17-pgvector=${PGVECTOR_VERSION}" \
    && rm -rf /var/lib/apt/lists/*

# ROADMAP.md P12.4 T5: the MLflow registry's own database, created on a fresh
# volume only. See docker/postgres/initdb/01-mlflow-database.sql for why it is a
# separate database rather than a schema in `qrp`.
COPY initdb/ /docker-entrypoint-initdb.d/
