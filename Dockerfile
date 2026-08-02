# Development image: Python 3.12 + Rust + uv (TECH_STACK.md 3.19, 3.26).
#
# This is the dev/CI-parity image. It is NOT a production runtime image — the Five
# Planes get separate process groups with scoped service accounts in later phases
# (ARCHITECTURE.md 18.2).

FROM python:3.12-slim-bookworm

# TECH_STACK.md 3.1 / 9: PyO3 0.29+ requires Rust >= 1.83.
ARG RUST_VERSION=1.83.0
ARG UV_VERSION=0.5.11

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CARGO_HOME=/usr/local/cargo \
    RUSTUP_HOME=/usr/local/rustup \
    PATH=/usr/local/cargo/bin:$PATH \
    UV_LINK_MODE=copy

# build-essential is required to link the PyO3 cdylib; git is required by
# pre-commit hook installation.
RUN apt-get update \
    && apt-get install --no-install-recommends --yes \
        build-essential \
        ca-certificates \
        curl \
        git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /uvx /usr/local/bin/

RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
        | sh -s -- -y --profile minimal --default-toolchain "${RUST_VERSION}" \
        --component rustfmt --component clippy \
    && rustc --version \
    && cargo --version

WORKDIR /workspace

# Dependency manifests first so the resolved environment is cached independently
# of source changes.
COPY pyproject.toml uv.lock ./
COPY rust/ ./rust/
RUN uv sync --locked --no-install-project

COPY . .

# maturin builds the placeholder extension in-place so `import qrp` works with the
# compiled module present (ROADMAP.md P0 M0.1 acceptance criterion).
RUN uv sync --locked

CMD ["bash"]
