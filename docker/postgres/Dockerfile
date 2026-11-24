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

# THE PINS RESOLVE AGAINST PGDG'S ARCHIVE, NOT ONLY ITS LIVE REPOSITORY.
#
# apt.postgresql.org keeps a short window of builds per package and prunes the
# rest. Between the green run of 2026-09-02 and the next push on 2026-11-22 it
# replaced `postgresql-17-pgvector 0.8.6-1.pgdg12+1` with `+2` and later 0.8.7,
# so `apt-get install ...=0.8.6-1.pgdg12+1` failed with "Version ... was not
# found" and took down every CI job that builds this image (run 45047809181).
#
# apt-archive.postgresql.org keeps every build PGDG has ever published, under a
# `<codename>-pgdg-archive` suite, signed by the same key (B97B...CC4CF8) that
# the base image already trusts at /usr/local/share/keyrings/postgres.gpg.asc.
# Adding it as a second source keeps both pins EXACT -- the build ADR-0017
# measured and ADR-0022's rider requires -- instead of moving them to whatever
# the live repository happens to carry this month.
RUN echo "deb [ signed-by=/usr/local/share/keyrings/postgres.gpg.asc ] http://apt-archive.postgresql.org/pub/repos/apt bookworm-pgdg-archive main" \
        > /etc/apt/sources.list.d/pgdg-archive.list

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        "postgresql-17-age=${AGE_VERSION}" \
        "postgresql-17-pgvector=${PGVECTOR_VERSION}" \
    && rm -rf /var/lib/apt/lists/*

# ROADMAP.md P12.4 T5: the MLflow registry's own database, created on a fresh
# volume only. See docker/postgres/initdb/01-mlflow-database.sql for why it is a
# separate database rather than a schema in `qrp`.
COPY initdb/ /docker-entrypoint-initdb.d/
