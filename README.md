# Build and Deploy

Build a Docker image, publish it to GHCR, and deploy it to one Docker Compose service through Tailscale. The job succeeds only when the service is healthy.

To move from v1, see [Migrating from v1](docs/migrating-from-v1.md).

## Example

```yaml
name: Build and deploy
on:
  pull_request:
  push:
    branches: [main]

jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    outputs:
      image: ${{ steps.build.outputs.image }}
    steps:
      - uses: actions/checkout@v7
      - uses: seheon99/build-and-deploy/build@v2
        id: build
        with:
          image: ghcr.io/your-org/your-app

  deploy:
    if: github.event_name == 'push'
    needs: build
    runs-on: ubuntu-latest
    permissions:
      id-token: write
    concurrency:
      group: deploy-your-app
      queue: max
    steps:
      - uses: seheon99/build-and-deploy/deploy@v2
        with:
          image: ${{ needs.build.outputs.image }}
          service: app
          remote-path: /path/to/app
          ssh-host: ${{ secrets.SSH_HOST }}
          ssh-user: ${{ secrets.SSH_USER }}
          ssh-key: ${{ secrets.SSH_KEY }}
          ssh-known-hosts: ${{ secrets.SSH_KNOWN_HOSTS }}
          tailscale-client-id: ${{ vars.TAILSCALE_CLIENT_ID }}
          tailscale-audience: ${{ vars.TAILSCALE_AUDIENCE }}
```

## Build

| Input | Required | Default | Description |
| --- | :---: | --- | --- |
| `image` | Yes | | Lowercase GHCR repository, without a tag or digest |
| `context` | No | `.` | Docker build context |
| `build-args` | No | | Build arguments, one `KEY=VALUE` per line |
| `push` | No | `true` | Publish the image outside pull request workflows |

| Output | Description |
| --- | --- |
| `image` | Published image as `repository@sha256:...`, or empty when publishing is skipped |

On `pull_request` and `pull_request_target`, the action builds the image, skips GHCR login and publishing, and returns an empty `image` output even when `push` is `true`.

## Deploy

All inputs are required.

| Input | Description |
| --- | --- |
| `image` | Image to deploy, as `repository@sha256:...` |
| `service` | Compose service name |
| `remote-path` | Absolute directory on the server that holds `compose.yaml` and `.env` |
| `ssh-host` | Server's tailnet name |
| `ssh-user` | SSH user name |
| `ssh-key` | SSH private key, without a passphrase |
| `ssh-known-hosts` | Server's host key line |
| `tailscale-client-id` | Client ID of the Tailscale federated identity |
| `tailscale-audience` | Audience of the Tailscale federated identity |

## Server setup

The server needs Bash, Docker Compose, a connection to your tailnet, and an SSH account that can run Docker Compose and write `.env`.

```yaml
# compose.yaml
services:
  app:
    image: ghcr.io/your-org/your-app@${APP_IMAGE_DIGEST}
    healthcheck:
      test: ["CMD", "wget", "-qO-", "http://localhost:8080/health"]
```

```dotenv
# .env
APP_IMAGE_DIGEST=
```

- `.env` must already contain `<SERVICE>_IMAGE_DIGEST`: the service name in upper case, with hyphens as underscores.
- Without a healthcheck, the job succeeds as soon as the container runs, even if the app does not work.
- New GHCR packages start private. Log in to GHCR on the server as the SSH user, or make the package public.
- For `ssh-known-hosts`, run `cat /etc/ssh/ssh_host_ed25519_key.pub` on the server itself and put the `ssh-host` value in front. SSH on port 22 trusts only the supplied entry. An unknown or changed host key stops deployment before any remote commands run.

## Tailscale setup

Create the tag `tag:ci-deploy` with access to the server's port 22, and a GitHub OIDC federated identity with that tag and the **Auth Keys > Write** scope. Restrict the identity to the branch or GitHub environment that runs the deploy job. Set `tailscale-client-id` and `tailscale-audience` to the identity's client ID and audience. The deploy job requires `id-token: write` and proceeds to SSH only after the Tailscale ping succeeds. See the [official guide](https://tailscale.com/docs/integrations/github/github-action).
