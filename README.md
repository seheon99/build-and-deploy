# Docker Service CD

Build and sign Docker images in GHCR, then deploy them via Docker Compose over SSH.

## Usage

```yaml
name: Build and deploy
on:
  push:
    branches: [main]

jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
      id-token: write
    outputs:
      image: ${{ steps.build.outputs.image }}
    steps:
      - uses: seheon99/build-and-deploy/build@v1.5.0
        id: build
        with:
          registry: ghcr.io/your-org/your-app

  deploy:
    needs: build
    runs-on: ubuntu-latest
    permissions: {}
    steps:
      - uses: seheon99/build-and-deploy/deploy@v1.5.0
        with:
          image: ${{ needs.build.outputs.image }}
          service-name: app
          ssh-host: ${{ secrets.SSH_HOST }}
          ssh-user: ${{ secrets.SSH_USER }}
          ssh-key: ${{ secrets.SSH_KEY }}
          working-directory: /srv/app
```

Build outputs `image` (`repository@sha256:…`) and `digest` (`sha256:…`).
Retry the deploy job without rebuilding, or deploy a previously published digest.
Pin actions to a reviewed commit SHA in production.

## Inputs

### Build

| Input | Required | Default | Description |
| --- | :---: | --- | --- |
| `registry` | Yes | | Image repository |
| `context` | No | `.` | Docker build context |
| `dockerfile` | No | `{context}/Dockerfile` | Dockerfile path |
| `build-args` | No | | Build arguments, one `KEY=VALUE` per line |
| `skip-checkout` | No | `false` | Skip repository checkout |
| `dry-run` | No | `false` | Build without pushing or signing |

### Deploy

| Input | Required | Default | Description |
| --- | :---: | --- | --- |
| `image` | Conditional | | Full image reference (`repository@sha256:…`) |
| `registry` | Conditional | | Image repository |
| `digest` | Conditional | | Published SHA-256 digest |
| `service-name` | Single service | | Docker Compose service name |
| `project` | No | `false` | Enable project deployment |
| `images` | No | `{}` | JSON object mapping changed service names to full image references in project mode |
| `compose-source` | No | | Checked-out Compose file to copy to the server in project mode |
| `jobs` | No | | Whitespace-separated one-off Compose services, in execution order |
| `ssh-host` | Yes | | SSH host |
| `ssh-user` | Yes | | SSH username |
| `ssh-key` | Yes | | SSH private key |
| `ssh-port` | No | `22` | SSH port |
| `working-directory` | No | `.` | Remote deployment directory |
| `compose-file` | Project only | Auto-discovery in single-service mode | Remote Compose file path |
| `env-file` | No | `.env` | Environment file path |
| `dry-run` | No | `false` | Skip SSH deployment |

In single-service mode, provide either `image` or both `registry` and `digest`.

Required inputs are only enforced when `dry-run` is false.
Build outputs are empty in dry-run mode.

## Server Setup

Install Docker with Compose and authenticate to GHCR for private images.
Create the deployment directory with a Compose file and an environment file.

`compose.yaml`

```yaml
services:
  app:
    image: ghcr.io/your-org/your-app@${APP_IMAGE_DIGEST}
```

`.env`

```dotenv
APP_IMAGE_DIGEST=
```

The digest variable must already exist, even for the first deployment.
The action updates both `APP_IMAGE_DIGEST` and `APP_IMAGE` (the full image reference).
Service names are uppercased, with hyphens converted to underscores and consecutive underscores collapsed.

For custom paths, set `working-directory`, `compose-file`, and `env-file`.
Relative file paths resolve from `working-directory`, which is relative to the SSH login directory unless absolute.

Deployment validates the updated Compose configuration before replacing the environment file, then pulls and starts the target service.
Failures after validation do not roll back the environment file.

## Deploy a Compose project

Project mode takes published image references from any build jobs in the
workflow. The example below deploys either or both images, or only the checked-out
Compose file when both build inputs are false. Use a reviewed ref that includes
project mode.

```yaml
name: Deploy project
on:
  workflow_dispatch:
    inputs:
      build_api:
        type: boolean
        default: false
      build_web:
        type: boolean
        default: false

concurrency:
  group: production-compose
  cancel-in-progress: false

jobs:
  api:
    if: inputs.build_api
    runs-on: ubuntu-latest
    permissions: {contents: read, packages: write, id-token: write}
    outputs:
      image: ${{ steps.build.outputs.image }}
    steps:
      - uses: seheon99/build-and-deploy/build@main
        id: build
        with:
          registry: ghcr.io/your-org/api
          context: api

  web:
    if: inputs.build_web
    runs-on: ubuntu-latest
    permissions: {contents: read, packages: write, id-token: write}
    outputs:
      image: ${{ steps.build.outputs.image }}
    steps:
      - uses: seheon99/build-and-deploy/build@main
        id: build
        with:
          registry: ghcr.io/your-org/web
          context: web

  deploy:
    needs: [api, web]
    if: >-
      !cancelled() &&
      (needs.api.result == 'success' || needs.api.result == 'skipped') &&
      (needs.web.result == 'success' || needs.web.result == 'skipped')
    runs-on: ubuntu-latest
    permissions: {contents: read}
    steps:
      - uses: actions/checkout@v7
      - id: images
        env:
          API_IMAGE: ${{ needs.api.outputs.image }}
          WEB_IMAGE: ${{ needs.web.outputs.image }}
        run: |
          images=$(jq -cn '{api: env.API_IMAGE, web: env.WEB_IMAGE} | map_values(select(length > 0))')
          printf 'images=%s\n' "$images" >> "$GITHUB_OUTPUT"
      - uses: seheon99/build-and-deploy/deploy@main
        with:
          project: "true"
          images: ${{ steps.images.outputs.images }}
          compose-source: compose.production.yaml
          compose-file: compose.yaml
          jobs: migrate
          working-directory: /srv/app
          ssh-host: ${{ secrets.SSH_HOST }}
          ssh-user: ${{ secrets.SSH_USER }}
          ssh-key: ${{ secrets.SSH_KEY }}
```

The server needs Python 3.8+, a writable deployment directory, and Docker
Compose with support for multiple `--env-file` options and `up --wait`.
Keep ancillary Compose files, bind mounts, and secrets on the server.
Omit `compose-source` to deploy against the existing remote Compose file.
Use a stable Compose project name and a dedicated working directory for each
project. Project deployments sharing a working directory use the same lock.

The action keeps the server's `env-file` intact. It writes only changed image
references to a managed file beside it (`.env.deploy-images` by default) and
loads both for interpolation. For example, set `image: ${API_IMAGE:?required}`
for service `api`, or use the matching repository with `${API_IMAGE_DIGEST:?required}`.
Every service selected for deployment must declare an image and omit `build`.
Seed initial image references in the server env file or supply them on the first
deploy. A service omitted from `images` keeps its previous image variables.
For manual Compose commands after deployment, pass both env files in the same order.

Put each one-off service in a profile that is inactive during normal project
startup (for example, `profiles: [jobs]` for `migrate`). A job can depend on
active services. Set a healthcheck and `depends_on: {db: {condition: service_healthy}}`
to wait for a dependency before the job runs. Jobs run in the listed order
and must exit successfully before the final project startup. Compose then
reconciles active services, removes orphan containers, and waits up to 120 seconds
for services to be running or healthy.

Compose validates the staged configuration and pulls its images before the
action replaces either file. If a job or project startup fails, the action
fails and restores the previous files where possible. Inspect container state
before retrying. Containers already started or removed, changes to volumes,
and effects of jobs such as database migrations require operator recovery.
Make jobs safe to rerun. An abrupt host or process shutdown can leave staged
files and partial changes. The previous files, where present, are backed up
beside their targets under `.compose-deploy-previous-*` during deployment.
