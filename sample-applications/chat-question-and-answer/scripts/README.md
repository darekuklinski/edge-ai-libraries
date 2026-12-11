# ChatQnA startup script

The universal launcher supports Debian 12+, Ubuntu 22.04+, Linux Mint 21.3+,
Fedora 40+, RHEL/Rocky Linux 9+, Arch Linux, and Manjaro on x86_64 hosts with
Linux kernel 5.15 or newer. CPU and Intel GPU OVMS profiles are supported; GPU
use also requires a compatible Intel driver and `/dev/dri` render device. NPU
is not implemented.

1. From `sample-applications/chat-question-and-answer`, copy `.env.example` to
   `.env`.
2. Run `./easy-deploy.sh` from the sample directory and choose `deploy` (or run
   `./easy-deploy.sh deploy` directly). The launcher asks for the target device
   and initial admin password if they are not configured. On first setup, the
   admin password is entered twice and provisions the `admin` account; it must
   be 8-128 characters. Redeployment does not change an existing admin password.
   Missing token-encryption and model-service authentication keys are generated
   and saved to `.env` on the first launch.
   After deployment, sign in and use Settings > Hugging Face to save a token for
   gated or private model downloads.

Compose named volumes survive `podman compose down` and `podman system prune
-af`; an existing PostgreSQL volume keeps its admin account and password. The
launcher warns when it finds a prior project database. Only remove the data if
you intend to erase stored accounts, conversations, and documents:

```bash
podman compose down --volumes
```

Use `docker compose down --volumes` if Docker was used.

Run `./easy-deploy.sh backup [backup-directory]` from the sample directory to
back up the running pgvector database. The default destination is `backups/`.
To select a backup interactively, run `./easy-deploy.sh` and choose `backup`.

For a complete development reset of this sample, run
`./easy-deploy.sh cleanup` from the sample directory (or choose `cleanup` in
the interactive menu). It removes the ChatQnA Compose containers, orphans,
named volumes, and service images while preserving `.env`, downloaded model
files, and resources belonging to other projects. Add `--full-clean` to also
remove the configured `MODEL_PATH` (only when it is inside this sample
directory). Use `--dry-run` to review the actions first. This operation
permanently deletes ChatQnA database and object-store data.

For unattended use, set `DEVICE` and `CHATQNA_ADMIN_PASSWORD` in `.env` or the
process environment before running `./easy-deploy.sh deploy`. Set
the token in the UI after deployment if you need gated or private models.
Environment values override `.env`; missing required values cause a
non-interactive run to exit with an error instead of prompting.

The launcher installs missing host utilities. If no usable container runtime
is installed, it installs Podman and the distro's Podman Compose provider. It
does not upgrade the operating system or install GPU drivers. Application
Python dependencies run in the service containers; the launcher does not
depend on the host Python version.

Docker is used when its Compose plugin and daemon are available; otherwise a
working Podman Compose installation is selected. Set `CONTAINER_ENGINE=docker`
or `CONTAINER_ENGINE=podman` in `.env` to choose explicitly. Docker users must
have permission to access the daemon. Podman runs rootless and uses the
`keep-id` user namespace; Docker uses the host user namespace.
For Podman, the launcher prefixes unqualified backend and UI image names with
`localhost/` so Compose uses the locally built images instead of pulling from a
remote registry.

### System maintenance (opt-in, rootless Podman)

Set `SYSTEM_MAINTENANCE_ENABLED=true` in `.env` to start the Admin > System
helper with the launcher. The feature is Podman-only; it uses the rootless
Podman API socket and is not included in Docker deployments. The launcher
starts `podman.socket` if needed, uses the socket under `XDG_RUNTIME_DIR`,
derives the project label and HTTPS origin, and generates a unique
`SYSTEM_MAINTENANCE_TOKEN` if one is not already set. The token is stored in
the mode-600 `.env` file. `SYSTEM_ALLOWED_ORIGIN` can override the exact
browser origin (HTTPS on port 8101), and `SYSTEM_POSTGRES_UI_URL` is an
optional link to an existing independently authenticated PostgreSQL UI.

The helper has no published port, drops all Linux capabilities, runs as the
host user, and receives the Podman socket as a read-only bind mount. Under
SELinux it uses the existing `container_runtime_t` type: the default
`container_t` was denied access to the rootless socket, while the
`container_runtime_t` helper successfully connected. It does not use
`label=disable`, and no custom SELinux policy module is required on the tested
host. The runtime type is broader than `container_t`, so keep the helper
isolated to this one service and do not add host mounts. The helper filters
operations to the configured Compose project, but the socket itself grants
the helper process control over all resources available to that rootless
Podman user. Enable it only when this tradeoff is acceptable, keep the token
private, restrict application access, and use HTTPS. The installer adds
`docker-compose.maintenance.yaml` only when the feature is enabled. To disable
it, set `SYSTEM_MAINTENANCE_ENABLED=false` and rerun the launcher; this removes
the helper from the deployment.

Shutdown stops the application and maintenance helper. Start the stack again
from the host. A restart leaves the maintenance helper running so it can start
the application services again. Components without health checks are reported
as running rather than healthy.

The launcher starts the full Compose stack in detached mode and waits up to 30
minutes for the API and inference services to become healthy. Inspect services
with `podman compose ps` and follow logs with `podman compose logs -f` (use
`docker compose` if Docker was selected). Run commands inside a service with
`podman exec -it <container> <command>` or `docker exec`.
The application is served at `https://<host-ip>:8101`. The launcher generates
a self-signed certificate; trust `certs/chatqna.crt` on the client to remove
the browser warning. The first model download
and conversion may take a long time. Configure proxy and firewall settings
yourself if required.
