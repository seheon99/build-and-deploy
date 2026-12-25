# Build and Deploy

Two GitHub Actions for one Docker Compose service:

- `build` builds an image, publishes it to GHCR and returns its digest.
- `deploy` connects to your server through Tailscale, starts that exact image and waits until it is healthy.

## Example

Pull requests only build the image. Pushes to `main` publish and deploy it.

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
          push: ${{ github.event_name == 'push' }}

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

Give each app its own concurrency group. `queue: max` makes deployments wait their turn instead of being cancelled.

## Build

| Input | Required | Default | Description |
| --- | :---: | --- | --- |
| `image` | Yes | | Lowercase GHCR repository, without a tag or digest |
| `context` | No | `.` | Docker build context |
| `build-args` | No | | Build arguments, one `KEY=VALUE` per line |
| `push` | No | `true` | Publish the image |

| Output | Description |
| --- | --- |
| `image` | Published image as `repository@sha256:...`, or empty when `push` is `false` |

Images are tagged with the commit SHA only.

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

The server needs:

- Bash and Docker Compose
- a connection to your tailnet
- an SSH account that can run Docker Compose and write `.env`, with SSH on port 22

New GHCR packages start private. Log in to GHCR on the server as the SSH user, or make the package public.

`compose.yaml`:

```yaml
services:
  app:
    image: ghcr.io/your-org/your-app@${APP_IMAGE_DIGEST}
    healthcheck:
      test: ["CMD", "wget", "-qO-", "http://localhost:8080/health"]
      interval: 5s
      retries: 10
```

`.env`:

```dotenv
APP_IMAGE_DIGEST=
```

The variable is the service name in upper case, with hyphens as underscores, followed by `_IMAGE_DIGEST`. It must exist before the first deployment and may be empty.

Add a healthcheck that suits your app to every service you deploy. Without one, the job succeeds as soon as the container is running, even if the app does not work.

### Host key

Read the public host key on the server itself, for example from its console:

```sh
cat /etc/ssh/ssh_host_ed25519_key.pub
```

Put the `ssh-host` value in front of it, and use the result as `ssh-known-hosts`:

```text
your-server ssh-ed25519 AAAA...
```

Do not use `ssh-keyscan` from another machine: it accepts whichever server answers.

## Tailscale setup

Your tailnet needs:

- the tag `tag:ci-deploy`, with access to the server's port 22
- a federated identity that trusts your GitHub repository, with that tag and the **Auth Keys > Write** scope

Its client ID and audience are the two `tailscale-` inputs. The deploy job also needs `id-token: write`, as in the example. See the [Tailscale guide for GitHub Actions](https://tailscale.com/docs/integrations/github/github-action).

## Going back to an earlier release

There is no automatic rollback. If the pull fails, or the new image does not start or become healthy, the job fails and `.env` keeps the new digest. Fix the cause and re-run the job, or go back.

To go back, open the workflow run of the earlier release and re-run its `deploy` job. It deploys that release's image without a new build. GitHub allows this for 30 days after the run.

## Migrating from v1

Existing v1 tags keep working. To move to v2:

- **Root action:** `seheon99/build-and-deploy@v1` has no v2 version. Use `build` and `deploy` in two jobs, as in the example.
- **Permissions:** move `id-token: write` from the build job to the deploy job. Images are no longer signed.
- **Image tags:** images no longer get a branch tag, only the commit SHA.
- **Compose:** use `image: <repository>@${<SERVICE>_IMAGE_DIGEST}`. v2 no longer writes `<SERVICE>_IMAGE`.
- **New deploy inputs:** `ssh-known-hosts`, `tailscale-client-id` and `tailscale-audience`.

| v1 build | v2 |
| --- | --- |
| `registry` | `image` |
| `dockerfile` | Removed; uses `Dockerfile` in `context` |
| `skip-checkout` | Removed; run `actions/checkout` yourself |
| `dry-run: true` | `push: false` |
| `digest` output | Removed; part of the `image` output |

| v1 deploy | v2 |
| --- | --- |
| `registry` and `digest` | `image` |
| `service-name` | `service` |
| `working-directory` | `remote-path`, which must be absolute |
| `compose-file` | Removed; uses `compose.yaml` in `remote-path` |
| `env-file` | Removed; uses `.env` in `remote-path` |
| `ssh-host` | Same name, but now the server's tailnet name |
| `ssh-port` | Removed; uses port 22 |
| `dry-run` | Removed; skip the job instead |
