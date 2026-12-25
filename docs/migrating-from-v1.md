# Migrating from v1

Existing v1 tags keep working. To move to v2:

- **Root action:** `seheon99/build-and-deploy@v1` has no v2 version. Use `build` and `deploy` in two jobs, as in the [README example](../README.md#example).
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
