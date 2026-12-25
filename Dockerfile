# syntax=docker/dockerfile:1
FROM registry.access.redhat.com/ubi9/ubi:latest AS base

SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN dnf install -y --setopt=install_weak_deps=False \
      ca-certificates curl-minimal git gzip tar unzip xz findutils shadow-utils python3.12 \
    && dnf clean all \
    && useradd --create-home --uid 1000 --shell /bin/bash developer \
    && mkdir /workspace \
    && chown developer:developer /workspace

USER developer
ENV HOME=/home/developer
ENV PATH="/home/developer/.local/bin:/home/developer/.local/share/mise/shims:${PATH}" \
    MISE_AUTO_INSTALL=false \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1
RUN curl --fail --silent --show-error --location https://mise.run | MISE_VERSION=2026.11.8 sh
COPY --chown=developer:developer .devin/install-tools.sh .devin/verify_tools.py /opt/devin-tools/
WORKDIR /workspace
CMD ["bash"]

# Native extension and GraalVM builds need a compiler; platform clients do not.
FROM base AS compiler
USER root
RUN dnf install -y --setopt=install_weak_deps=False gcc gcc-c++ make zlib-devel \
    && dnf clean all
USER developer

FROM compiler AS java
COPY --chown=developer:developer .devin/java/mise.toml /opt/devin-tools/java/mise.toml
WORKDIR /opt/devin-tools/java
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh
RUN --network=none python3.12 ../verify_tools.py mise.toml
WORKDIR /workspace

FROM compiler AS python
COPY --chown=developer:developer .devin/python/mise.toml /opt/devin-tools/python/mise.toml
WORKDIR /opt/devin-tools/python
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh
RUN --network=none python3.12 ../verify_tools.py mise.toml
WORKDIR /workspace

FROM compiler AS node
USER root
# Node 26's Linux binary links libatomic.so.1.
RUN dnf install -y --setopt=install_weak_deps=False libatomic \
    && dnf clean all
USER developer
COPY --chown=developer:developer .devin/node/mise.toml /opt/devin-tools/node/mise.toml
WORKDIR /opt/devin-tools/node
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh
RUN --network=none python3.12 ../verify_tools.py mise.toml
WORKDIR /workspace

FROM compiler AS go
COPY --chown=developer:developer .devin/go/mise.toml /opt/devin-tools/go/mise.toml
WORKDIR /opt/devin-tools/go
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh
RUN --network=none python3.12 ../verify_tools.py mise.toml
WORKDIR /workspace

FROM base AS dotnet
USER root
RUN dnf install -y --setopt=install_weak_deps=False libicu openssl-libs zlib \
    && dnf clean all
USER developer
COPY --chown=developer:developer .devin/dotnet/mise.toml /opt/devin-tools/dotnet/mise.toml
WORKDIR /opt/devin-tools/dotnet
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh
RUN --network=none python3.12 ../verify_tools.py mise.toml
WORKDIR /workspace

FROM base AS platform
COPY --chown=developer:developer .devin/platform/mise.toml /opt/devin-tools/platform/mise.toml
WORKDIR /opt/devin-tools/platform
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh
RUN --network=none python3.12 ../verify_tools.py mise.toml
WORKDIR /workspace
