# OpenFreeMap agent notes

## Project shape

This is a single Python uv project. The `website/` directory contains public product documentation, legal text, and debug examples.

Python packages:

- `shared_lib/` — shared Python code.
  - `shared_lib/utils/get_version.py` — shared deployed/version helpers.
  - `shared_lib/deploy_shared/` and `shared_lib/ssh_lib/` — deployment and SSH server setup helpers.
- `linux_host/` — linux_host runtime code.
  - Script: `linux_host/scripts/linux_host.py`
  - Runtime library: `linux_host/linux_host_lib/`
  - Cron file: `linux_host/cron.d/ofm_linux_host`
- `tilegen/` — tilegen runtime code.
  - Script: `tilegen/scripts/tilegen.py`
  - Runtime library: `tilegen/tilegen_lib/`
  - Cron file: `tilegen/cron.d/ofm_tilegen`
- Deploy scripts:
  - `linux_host/deploy_linux_host.py`
  - `tilegen/deploy_tilegen.py`
  - `tilegen/upload_planetiler.py` — copies the pinned Planetiler CI jar to the assets bucket; run it after changing `PLANETILER_COMMIT`

Public website prose lives in `website/content/`, and debug examples live in `website/public/debug/`.

## Python workflow

Use uv for all Python work.

Common commands:

```bash
uv sync

./linux_host/scripts/linux_host.py --help
./linux_host/deploy_linux_host.py --help

./tilegen/scripts/tilegen.py --help
./tilegen/deploy_tilegen.py --help
```

Packaging is defined in `pyproject.toml` and uses `uv_build`. Keep it that way.

Runtime dependencies belong in `[project].dependencies`; local development tools belong in `[dependency-groups].dev`.

## Deployment model

Deployment uploads the full source tree to the server and syncs a uv environment there.

Remote layout:

- `/data/ofm/src` — uploaded source tree and uv project root.
- `/data/ofm/config/linux_host` — selected linux_host runtime config.
- `/data/ofm/config/tilegen` — selected tilegen runtime config.
- `/data/ofm/linux_host` — linux_host runtime data, logs, assets and runs.
- `/data/ofm/tilegen` — tilegen runtime data, logs, runs and Planetiler.

Do not implement partial-package or multi-repo deployment logic. Keep deployment simple: upload full source, then run uv from `/data/ofm/src`.

Remote runtime commands should use the executable uv-shebang scripts, for example:

```bash
cd /data/ofm/src && sudo env PYTHONUNBUFFERED=1 ./linux_host/scripts/linux_host.py sync
cd /data/ofm/src && PYTHONUNBUFFERED=1 ./tilegen/scripts/tilegen.py make-tiles planet
```

Never `>>` into `/data/ofm/tilegen/logs` from the root SSH shell: it creates root-owned log files, and cron (as `ofm`) then can't start the job. Use `sudo -u ofm bash -c '... >> log 2>&1'`.

## Code style

- Prefer simple, direct code over abstractions.

- Keep shared code in `shared_lib/`; do not duplicate helpers across `linux_host` and `tilegen`.
- Keep runtime package config local to each runtime package:
  - `linux_host/linux_host_lib/linux_host_config.py` reads `config/linux_host` locally and `/data/ofm/config/linux_host` remotely
  - `tilegen/tilegen_lib/tilegen_config.py` reads `config/tilegen` locally and `/data/ofm/config/tilegen` remotely
  - deployment config and deployment helpers live in the runtime-specific deploy packages:
    - `linux_host/deploy_linux_host/`
    - `tilegen/deploy_tilegen/`
  - shared deployment helpers stay in `shared_lib/deploy_shared/`.
- Use Click for CLIs.
- Use ./lint.sh for linting and formatting.
