# syntax=docker/dockerfile:1
# Size budget: each image stays under 500 MB uncompressed (target 250 MB).
# - Minimized Ubuntu 24.04 base; one tool version per image; no Python.
# - Tools are installed by mise in a builder stage. Runtime images copy only the
#   installed tools; a small script stands in for `mise exec`/`mise which`
#   (the mise binary alone is ~150 MB). curl, xz and unzip stay in the builder.
# - Only the Go image has a C compiler (cgo); LTO and sanitizer files are removed.
# - verify-tools.sh checks every image offline before it can be published.

FROM ubuntu:24.04 AS os
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/* /var/log/* \
    && userdel --remove ubuntu \
    && mkdir -p /workspace /opt/devin-tools

# ---------- builders (never shipped) ----------
FROM os AS builder
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl xz-utils unzip \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 --shell /bin/bash developer \
    && chown developer:developer /opt/devin-tools
USER developer
ENV HOME=/home/developer
ENV PATH="/home/developer/.local/bin:${PATH}" MISE_AUTO_INSTALL=false
RUN curl --fail --silent --show-error --location https://mise.run | MISE_VERSION=2026.11.8 sh
COPY --chown=developer:developer .devin/install-tools.sh .devin/verify-tools.sh /opt/devin-tools/
COPY --chown=developer:developer --chmod=755 .devin/mise-runtime.sh /opt/devin-tools/runtime/mise

FROM builder AS java-tools
COPY --chown=developer:developer .devin/java/mise.toml /opt/devin-tools/java/mise.toml
WORKDIR /opt/devin-tools/java
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh

FROM builder AS python-tools
COPY --chown=developer:developer .devin/python/mise.toml /opt/devin-tools/python/mise.toml
WORKDIR /opt/devin-tools/python
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh

FROM builder AS node-tools
COPY --chown=developer:developer .devin/node/mise.toml /opt/devin-tools/node/mise.toml
WORKDIR /opt/devin-tools/node
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh

FROM builder AS go-tools
COPY --chown=developer:developer .devin/go/mise.toml /opt/devin-tools/go/mise.toml
WORKDIR /opt/devin-tools/go
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh

FROM builder AS dotnet-tools
COPY --chown=developer:developer .devin/dotnet/mise.toml /opt/devin-tools/dotnet/mise.toml
WORKDIR /opt/devin-tools/dotnet
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh

FROM builder AS platform-tools
COPY --chown=developer:developer .devin/platform/mise.toml /opt/devin-tools/platform/mise.toml
WORKDIR /opt/devin-tools/platform
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh

FROM os AS testing-builder
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl xz-utils \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 --shell /bin/bash pwuser \
    && chown pwuser:pwuser /opt/devin-tools
USER pwuser
ENV HOME=/home/pwuser
ENV PATH="/home/pwuser/.local/bin:${PATH}" MISE_AUTO_INSTALL=false PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
RUN curl --fail --silent --show-error --location https://mise.run | MISE_VERSION=2026.11.8 sh
COPY --chown=pwuser:pwuser .devin/install-tools.sh .devin/verify-tools.sh /opt/devin-tools/
COPY --chown=pwuser:pwuser --chmod=755 .devin/mise-runtime.sh /opt/devin-tools/runtime/mise
COPY --chown=pwuser:pwuser .devin/testing/mise.toml .devin/testing/smoke.cjs /opt/devin-tools/testing/
WORKDIR /opt/devin-tools/testing
RUN --mount=type=secret,id=org_token,env=ORG_TOKEN bash ../install-tools.sh

# ---------- runtime images ----------
FROM os AS runtime
# Mode 755: developer-tools runs as the caller's UID, which must reach the tools.
RUN useradd --create-home --uid 1000 --shell /bin/bash developer \
    && chmod 755 /home/developer \
    && chown developer:developer /workspace /opt/devin-tools
ENV HOME=/home/developer
ENV PATH="/opt/devin-tools/runtime:/opt/devin-tools/bin:${PATH}" \
    MISE_AUTO_INSTALL=false \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1
CMD ["bash"]

FROM runtime AS java
COPY --from=java-tools --chown=developer:developer /home/developer/.local/share/mise /home/developer/.local/share/mise
COPY --from=java-tools --chown=developer:developer /opt/devin-tools /opt/devin-tools
USER developer
RUN --network=none bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/java/mise.toml
WORKDIR /workspace

FROM runtime AS python
COPY --from=python-tools --chown=developer:developer /home/developer/.local/share/mise /home/developer/.local/share/mise
COPY --from=python-tools --chown=developer:developer /opt/devin-tools /opt/devin-tools
USER developer
RUN --network=none bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/python/mise.toml
WORKDIR /workspace

FROM runtime AS node
COPY --from=node-tools --chown=developer:developer /home/developer/.local/share/mise /home/developer/.local/share/mise
COPY --from=node-tools --chown=developer:developer /home/developer/.cache/node /home/developer/.cache/node
COPY --from=node-tools --chown=developer:developer /opt/devin-tools /opt/devin-tools
USER developer
RUN --network=none bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/node/mise.toml
WORKDIR /workspace

# cgo (for example go-sqlite3) needs gcc; LTO and sanitizer files are not needed.
FROM runtime AS go
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/* /var/log/* \
    && rm -f /usr/libexec/gcc/*/*/lto1 /usr/bin/*-lto-dump-* /usr/bin/*-ld.gold /usr/bin/*-dwp \
       /usr/lib/*-linux-gnu/lib{asan,tsan,ubsan,lsan,hwasan}.so.* \
       /usr/lib/gcc/*/*/lib{asan,tsan,ubsan,lsan,hwasan}*
ENV GOFLAGS=-buildvcs=false
COPY --from=go-tools --chown=developer:developer /home/developer/.local/share/mise /home/developer/.local/share/mise
COPY --from=go-tools --chown=developer:developer /opt/devin-tools /opt/devin-tools
USER developer
RUN --network=none bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/go/mise.toml
WORKDIR /workspace

# .NET needs ICU at runtime.
FROM runtime AS dotnet
RUN apt-get update \
    && apt-get install -y --no-install-recommends libicu74 \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/* /var/log/*
COPY --from=dotnet-tools --chown=developer:developer /home/developer/.local/share/mise /home/developer/.local/share/mise
COPY --from=dotnet-tools --chown=developer:developer /opt/devin-tools /opt/devin-tools
USER developer
RUN --network=none bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/dotnet/mise.toml
WORKDIR /workspace

FROM runtime AS platform
COPY --from=platform-tools --chown=developer:developer /home/developer/.local/share/mise /home/developer/.local/share/mise
COPY --from=platform-tools --chown=developer:developer /opt/devin-tools /opt/devin-tools
USER developer
RUN --network=none bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/platform/mise.toml
WORKDIR /workspace

# Playwright with Chromium's headless shell only; the env-tests use only Chromium.
FROM os AS testing
# Mode 755: run-in-image.sh runs as the caller's UID, which must reach node.
RUN useradd --create-home --uid 1000 --shell /bin/bash pwuser \
    && chmod 755 /home/pwuser \
    && chown pwuser:pwuser /workspace /opt/devin-tools
COPY --from=testing-builder --chown=pwuser:pwuser /home/pwuser/.local/share/mise /home/pwuser/.local/share/mise
COPY --from=testing-builder --chown=pwuser:pwuser /home/pwuser/.cache/node /home/pwuser/.cache/node
COPY --from=testing-builder --chown=pwuser:pwuser /opt/devin-tools /opt/devin-tools
ENV HOME=/home/pwuser
# node/npm/npx come first on PATH, so `docker run ... npm ci` works with any HOME.
ENV PATH="/opt/devin-tools/testing/node/bin:/opt/devin-tools/runtime:/opt/devin-tools/bin:${PATH}" \
    MISE_AUTO_INSTALL=false \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# Headless Chromium renders with its bundled SwiftShader, so Mesa's GPU drivers
# (LLVM, ~180 MB) are never loaded; CJK and emoji fonts (~85 MB) are not needed by
# the env-tests; libxml2/ICU (~38 MB) are bundled inside Chromium. dpkg reports
# these as missing if apt installs more packages later.
RUN playwright=$(. /opt/devin-tools/env.sh && command -v playwright) \
    && "$playwright" install --with-deps --only-shell chromium \
    && chmod -R a+rX /ms-playwright \
    && dpkg-query -W -f '${Package}\n' 'libllvm*' 'mesa-libgallium' 'mesa-vulkan-drivers' 'libgl1-mesa-dri' \
         fonts-unifont fonts-wqy-zenhei fonts-freefont-ttf fonts-ipafont-gothic fonts-noto-color-emoji \
         fonts-tlwg-loma-otf libxml2 'libicu*' 2>/dev/null \
       | xargs --no-run-if-empty dpkg --purge --force-depends \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/* /var/log/* /root/.cache /tmp/*
USER pwuser
RUN --network=none bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/testing/mise.toml
WORKDIR /workspace
CMD ["bash"]
