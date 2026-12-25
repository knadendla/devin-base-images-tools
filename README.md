# Development and testing images

Seven independent images: six tools images built from Red Hat UBI 9 and one
testing image based on the official Playwright Ubuntu 24.04 image. Build each once,
then reuse it across projects or transfer it for offline use. Image startup runs
Bash, not a tool installer. The images share base layers, but no language image
inherits another language image.

| Build target | Default image | Installed tools |
| --- | --- | --- |
| `java` | `ghcr.io/knadendla/devin-base-images-tools/java:ubi9-2026-12-25` | OpenJDK 17/21/25; Oracle GraalVM 21/25; Maven 3.9.1 and latest 3.9; Gradle 8.14.3/9.9.4 |
| `python` | `ghcr.io/knadendla/devin-base-images-tools/python:ubi9-2026-12-25` | Python 3.13/3.14/3.15 |
| `node` | `ghcr.io/knadendla/devin-base-images-tools/node:ubi9-2026-12-25` | Node.js 20/22/26 with npm; Corepack 0.34.7; cached Yarn 4.11.0 |
| `go` | `ghcr.io/knadendla/devin-base-images-tools/go:ubi9-2026-12-25` | Go 1.25/1.27.5 |
| `dotnet` | `ghcr.io/knadendla/devin-base-images-tools/dotnet:ubi9-2026-12-25` | .NET SDK 11.0.101 |
| `platform` | `ghcr.io/knadendla/devin-base-images-tools/platform:ubi9-2026-12-25` | AWS CLI 2; Terraform 1.14; Helm 3.19; kubectl 1.34; jq 1.8.1 |
| `testing` | `ghcr.io/knadendla/devin-base-images-tools/testing:playwright-1.65.2-noble` | Playwright 1.65.2; Chromium/Firefox/WebKit; HTTP API tests; Node.js 22; npm/Yarn; curl/jq |

Every image includes mise, Git and Python 3.12 for the verifier. Java,
Python, Node.js and Go also share a compiler layer; .NET and platform clients do not.
The testing image uses Playwright's Ubuntu browser dependencies instead of that layer.
Multiple SDK versions still take space within their respective image. Measure
the completed images before deciding whether to remove older versions.

## Files

```text
Dockerfile                         six UBI 9 targets plus the Ubuntu testing target
docker-bake.hcl                    image names, tags, architecture and build groups
.dockerignore                     only build inputs enter the build context
.devin/
  global.yaml                     manual blueprint loading all seven images
  java.yaml                       manual Java blueprint template
  python.yaml                     manual Python blueprint template
  node.yaml                       manual Node/npm/Yarn blueprint template
  go.yaml                         manual Go blueprint template
  dotnet.yaml                     manual .NET blueprint template
  platform.yaml                   manual platform blueprint template
  testing.yaml                    manual browser/API testing blueprint template
  java/mise.toml                   Java image's tool versions
  python/mise.toml                 Python image's tool versions
  node/mise.toml                   Node image's tool versions
  go/mise.toml                     Go image's tool versions
  dotnet/mise.toml                 .NET image's tool versions
  platform/mise.toml               Platform image's tool versions
  testing/mise.toml                Playwright, Node.js and API utility versions
  testing/smoke.cjs                offline browser and HTTP API self-check
  install-tools.sh                installs only the selected image's manifest
  verify_tools.py                 real tool checks, with auto-install disabled
  test_verify_tools.py            local verifier tests
```

Edit `.devin/<group>/mise.toml` for that image's versions. The first requested
version is the default. Prefixes such as `3.14` resolve to the latest matching
patch at preparation time; the resulting image keeps those installations.
Resolved versions are recorded at `/opt/devin-tools/<group>/installed-tools.json`.
Use a new image tag when updating a published tool baseline.

## Build and publish with GitHub Actions

Repository: [knadendla/devin-base-images-tools](https://github.com/knadendla/devin-base-images-tools).
The workflow is `.github/workflows/images.yml`.

- Pull requests check configuration and build all seven images, without publishing.
- Changes to build inputs on `main` build and publish all seven images.
- Actions > Tool images > Run workflow lets you select one image or all seven.
  Manual runs publish only when run from the repository's default branch.
- Each image uses a separate GitHub Actions cache scope. Unchanged installation
  layers are reused. The image is loaded and verified without networking before publishing.
- Trivy reports fixable CVEs. As in the other demo projects, set the repository
  variable `CVE_FAIL_SEVERITY` to `CRITICAL,HIGH` to block publication on those findings.
  With that variable unset, the scan reports findings without blocking on severity.

Images publish under `ghcr.io/knadendla/devin-base-images-tools/<group>` with:

- A unique `sha-<commit>-<run-id>-<attempt>` tag retained for that build.
- The baseline alias from `docker-bake.hcl`: `ubi9-2026-12-25` for the six UBI 9
  images, and `playwright-1.65.2-noble` for testing.
  This alias moves when a new build publishes; use a digest to freeze an environment.

Every published image's job summary gives the exact digest reference to set in
Devin, for example `DEVIN_JAVA_IMAGE=ghcr.io/.../java@sha256:...`, plus its size.
The built-in `GITHUB_TOKEN` authenticates publication with `packages: write`;
no personal token is required for publishing from this repository. Package visibility
and access follow GitHub's settings; private images need read credentials in Devin.
See [GitHub's GHCR workflow](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images).

If private ZIP distributions are added later, store `ORG_TOKEN` in the repository's
Actions secrets. It is passed only through the BuildKit secret mount, and never
passed to pull-request builds. No custom artifact is configured yet.

After these files are pushed, enable Actions and run the workflow. Organization
policies must permit GHCR package creation. This configuration does not create
GitHub repository protections or configure Devin's read credentials.

## Build locally

Run from this folder with Docker Engine/Desktop and Buildx available:

```bash
# Build one image.
docker buildx bake java --load

# Build all seven independent images.
docker buildx bake --load

# Print the build plan without building or accessing the daemon.
docker buildx bake --print
```

Default architecture is `linux/amd64`. For an ARM target:

```bash
docker buildx bake java --set 'java.platforms=linux/arm64' --load
```

Each image installs only its own manifest. Docker reuses unchanged base layers
and tool installation layers. Each target ends with the real verifier running
with `--network=none`, so an uncached tool or Yarn version fails the build.
Application source is not part of these images.

Check and use the resulting Java image:

```bash
docker run --rm --network none ghcr.io/knadendla/devin-base-images-tools/java:ubi9-2026-12-25 \
  python3.12 /opt/devin-tools/verify_tools.py /opt/devin-tools/java/mise.toml

docker run --rm --network none \
  --mount type=bind,source="$PWD",target=/workspace \
  ghcr.io/knadendla/devin-base-images-tools/java:ubi9-2026-12-25 \
  mise exec java@openjdk-21 -- java -version

docker image ls --filter 'reference=ghcr.io/knadendla/devin-base-images-tools/*'
docker system df -v
```

UBI images run as non-root UID 1000; testing runs as the official image's `pwuser`.
Bind-mounted projects must permit the selected image's user to write build outputs.
Do not mount over `/home/developer` or `/home/pwuser`, which contain the
preinstalled tools. Gradle 8.14.3 must select Java 21 instead of Java 25.

## Browser and API testing profile

The testing profile pins Playwright 1.65.2 to match `demo-verification-suite`.
Its official Ubuntu base already contains Chromium, Firefox, WebKit, ffmpeg and
browser system dependencies. The package and browser versions must match; change
the base tag, testing manifest and image tag together when upgrading.
See [Playwright Docker support](https://playwright.dev/docs/docker).

```bash
docker buildx bake testing --load
docker run --rm --init --shm-size=1g --network none \
  ghcr.io/knadendla/devin-base-images-tools/testing:playwright-1.65.2-noble \
  python3.12 /opt/devin-tools/verify_tools.py /opt/devin-tools/testing/mise.toml
```

That check launches all three browsers, verifies a page interaction, and uses
Playwright's API client against a temporary loopback HTTP server. It needs no
external service or internet. Browsers are preinstalled; there is no browser
download at container startup.

For a real test project, prepare its local dependencies once while connected,
using this image and the project's lockfile. Keep `@playwright/test` at 1.65.2.
Then run its local test script, rather than mixing a global runner with a second
project-local Playwright installation. For `demo-verification-suite/env-tests`,
run from that directory after setting `APP_URL` to the application under test:

```bash
docker run --rm --init --shm-size=1g \
  --mount type=bind,source="$PWD",target=/workspace \
  --env APP_URL \
  ghcr.io/knadendla/devin-base-images-tools/testing:playwright-1.65.2-noble \
  mise exec -- npm ci

docker run --rm --init --shm-size=1g \
  --mount type=bind,source="$PWD",target=/workspace \
  --env APP_URL \
  ghcr.io/knadendla/devin-base-images-tools/testing:playwright-1.65.2-noble \
  mise exec -- npm test -- --project=api
```

Use `--project=ui` for that suite's browser tests. Its existing config writes HTML,
JUnit, JSON, screenshots, video and traces under the mounted `results/` directory.
Playwright supports both browser and direct HTTP API tests; curl and jq provide
simple command-line API checks. API credentials are injected at runtime.

The application URL must be reachable from the container. For local Docker apps,
join their Docker network and use the service name; container `localhost` is not
the host. Real application tests need access to that application even when public
internet is unavailable. Use `--network none` for the self-contained smoke check,
not tests against a separate running application.

## Transfer an image for offline use

Save on the connected builder, transfer the archive, then load it on the target:

```bash
docker save ghcr.io/knadendla/devin-base-images-tools/java:ubi9-2026-12-25 | gzip > java-image.tar.gz

# On the target machine:
docker load --input java-image.tar.gz
docker run --rm --network none ghcr.io/knadendla/devin-base-images-tools/java:ubi9-2026-12-25 \
  mise exec java@openjdk-21 -- java -version
```

Use `python-image.tar.gz`, `node-image.tar.gz`, `go-image.tar.gz`, `dotnet-image.tar.gz`,
`platform-image.tar.gz` or `testing-image.tar.gz` for the corresponding images. Transfer only what
the project needs. With no connected builder or supplied image archive, missing
tools cannot be downloaded in a fully offline environment.

## Choose a Devin blueprint template

The tools run in containers inside Devin. They do not replace Devin's VM base
image, and they are not installed on the host. Choose one of the seven individual
templates in `.devin/`: `java.yaml`, `python.yaml`, `node.yaml`, `go.yaml`,
`dotnet.yaml`, `platform.yaml` and `testing.yaml`. Use `global.yaml` for all seven.
The global template loads the same seven images and uses the same per-image
overrides and archive attachments; it does not create a combined Docker image.
Every image includes Git.

For manual organization setup:

1. Open the template for the technology you need, for example `.devin/java.yaml`,
   or `.devin/global.yaml` for everything.
2. In Devin, open Settings > Environment > Blueprints > Organization blueprint.
3. Paste that template into the editor, merging with any existing organization
   setup. For several images, combine the selected `initialize` commands and
   `knowledge` entries into that single organization blueprint.
4. Configure Docker authentication separately if GHCR packages are private.
5. Save and build the snapshot, then start a new session to verify the image.

These are manual templates, not automatically discovered Git-backed blueprints.
The previous root `includes` blueprint and nested workspace blueprints have been
removed. If this tools repository was already registered in Git-backed mode,
switch that configuration to Database/manual mode before using a named template.
For Git-backed setup in an application repository, copy the selected template's
contents to that application's `.devin/blueprint.yaml` and sync that repository.
Do not rename a template in this catalog just to select it, because it would
also remove that technology's named template from the catalog.
See [Devin Git-backed discovery rules](https://docs.devin.ai/onboard-devin/environment/git-backed-blueprints#monorepos-and-workspaces).

The selected template loads an attached image archive, reuses an existing local
image, or pulls the configured image if missing. It verifies that image with
networking disabled. No SDK download or Docker image build happens in the template.

For offline snapshot preparation, upload the matching `java-image.tar.gz` file
in the selected blueprint editor's file attachments. The Java template reads
`FILE_JAVA_IMAGE_TAR_GZ`. Other groups use equivalent variables, such as
`FILE_NODE_IMAGE_TAR_GZ` or `FILE_GO_IMAGE_TAR_GZ`. The archive must contain the exact image reference
the template requests.

For an internal registry, publish the completed image there through your normal
release process and set `DEVIN_JAVA_IMAGE` to its approved reference, for example
`registry.example.com/team/devin-tools-java:ubi9-2026-12-25`. Other groups use
`DEVIN_PYTHON_IMAGE`, `DEVIN_NODE_IMAGE`, `DEVIN_GO_IMAGE`, `DEVIN_DOTNET_IMAGE` and
`DEVIN_PLATFORM_IMAGE`. Testing uses `DEVIN_TESTING_IMAGE` and
`FILE_TESTING_IMAGE_TAR_GZ` for an attached `testing-image.tar.gz` archive.
Authenticate Docker separately using injected credentials.
The GitHub Actions workflow publishes to GHCR; external registry credentials are not configured by this setup.

All selected images still occupy disk space in Devin's single Linux snapshot.
Selecting all seven does not shrink that snapshot; choose the required groups.
The testing image also stores three browser engines, so omit it when browsers are not needed.
The existing application blueprints still use host toolchains. Update their
commands to run in the selected containers before switching those applications;
this project does not modify the three application repositories.

## Private distributions and secrets

Organization ZIP distributions can be declared in the appropriate `mise.toml`
using the [mise HTTP backend](https://mise.jdx.dev/dev-tools/backends/http.html),
with a pinned URL/version/checksum. Add an appropriate smoke check to the verifier
when the actual tool is known. No custom artifact URL is configured yet.

The image install steps accept an optional BuildKit secret named `org_token`,
exposed as `ORG_TOKEN` only during installation. Once your secret manager has
injected it into the builder's environment, a private-artifact build can use:

```bash
docker buildx build --target java --platform linux/amd64 \
  --secret id=org_token,env=ORG_TOKEN \
  --tag ghcr.io/knadendla/devin-base-images-tools/java:ubi9-2026-12-25 --load .
```

Keep credentials out of Docker `ARG`/`ENV`, committed files and generated config
files saved into layers. Use templated secret references in mise, with an empty
default so already-installed tools can be used when the token is absent. Runtime
cloud/package credentials must also be injected separately.

## Offline application dependencies

These images contain SDKs and tools, not every project's dependencies. Prepare
Maven/Gradle packages and wrapper distributions, Node lockfile dependencies,
Python wheels, Go modules, NuGet packages, Terraform providers/modules and Helm
charts before disconnecting. Keep those caches accessible at the paths used by
the container's build user. Test the real project with networking disabled.

Upstream `openjdk-*` builds stop receiving updates after their release window;
switch the vendor if continuing patches are needed. GraalVM here is the Oracle
distribution. See [mise Java](https://mise.jdx.dev/lang/java.html).

## Local configuration checks

```bash
python3 -m unittest discover -s .devin -p 'test_*.py' -v
bash -n .devin/install-tools.sh
docker buildx bake --print
```

Unit checks require Python 3.11+. Only a successful image build and its network-
disabled verifier check the actual downloaded tools. Image sizes and platform
compatibility remain unverified until that build succeeds.
