# linux_host in a restricted network

Use this when the server has no direct internet access and reaches it only through an outbound HTTP(S) proxy, internal mirrors, or both. Without a `proxy` or `mirrors` block in the config, the deploy and the sync behave exactly as before.

This is not an air-gapped setup. The server still needs the OpenFreeMap tile and asset hosts, through the proxy. A fully offline installation is not covered.

## Configure the proxy once

The `proxy` block is the only place a proxy is defined. The deploy derives every other proxy setting from it.

```jsonc
// config/linux_host/<name>.jsonc
"proxy": {
  "http": "http://proxy.example.internal:3128",
  "https": "http://proxy.example.internal:3128",
  "no_proxy": "localhost,127.0.0.1,.example.internal",
},
```

- `http` and `https` are proxy URLs. HTTPS requests use `CONNECT` through the proxy, which is the normal setup. `curl` uses the `https` value for every request. `wget` and the environment variables pick the value by scheme.
- `no_proxy` lists hosts, domains and CIDR ranges that bypass the proxy. Include `localhost`, `127.0.0.1` and any internal mirror hosts that are reached directly.
  - curl, aria2 and uv understand all three forms. wget ignores CIDR ranges.
  - apt has no `no_proxy` setting. The deploy writes a `DIRECT` entry for every plain host name in `no_proxy` and for every mirror host that `no_proxy` covers. Domain suffixes such as `.example.internal` and CIDR ranges do not reach apt for other hosts, for example your own Ubuntu archive mirror. Add that host name to `no_proxy` as a plain name.
- Do not put credentials in the URL. The URL is written to `/etc/cron.d/ofm_linux_host` and to several files on the server. Use an IP-based allowlist on the proxy.

Optional mirrors replace the upstream download sources. Omitted keys keep the upstream URL:

```jsonc
"mirrors": {
  "nginx_key": "https://mirror.example.internal/nginx/nginx_signing.key",
  "nginx_repo": "https://mirror.example.internal/nginx/mainline/ubuntu",
  "uv_index": "https://mirror.example.internal/pypi/simple",
  "python_install_mirror": "https://mirror.example.internal/python-build-standalone",
  "uv_install": "https://mirror.example.internal/uv/install.sh",
},
```

Mirrors work without a proxy too. They change only the nginx and uv sources and the uv configuration file.

With `uv_index`, uv resolves the packages against the mirror instead of using the pinned downloads from `uv.lock`, and rewrites `uv.lock` on the server. Use a mirror that proxies PyPI, so the same versions are available.

## Allowlist

The deploy checks these URLs through the proxy before it changes anything on a server. Allow them on the proxy, or point the matching `mirrors` key at a mirror that is allowed.

| Purpose                                                 | URL                                                                    | Replaced by               |
| ------------------------------------------------------- | ---------------------------------------------------------------------- | ------------------------- |
| Tile image index (sync)                                 | `https://btrfs.openfreemap.com/files.txt`                              | none                      |
| Deployed versions, fonts, styles, sprites (sync)        | `https://assets.openfreemap.com/`                                      | none                      |
| nginx signing key and apt repository                    | `https://nginx.org/`                                                   | `nginx_key`, `nginx_repo` |
| uv installer script (only if uv is not installed yet)   | `https://astral.sh/uv/install.sh`                                      | `uv_install`              |
| uv binary (only if uv is not installed yet)             | `https://github.com/`, `https://release-assets.githubusercontent.com/` | none                      |
| PyPI packages for `uv sync`                             | `https://pypi.org/simple/`, `https://files.pythonhosted.org/`          | `uv_index`                |
| Python interpreter downloads for uv                     | `https://github.com/`, `https://release-assets.githubusercontent.com/` | `python_install_mirror`   |
| Telegram notifications, only if `telegram_token` is set | `https://api.telegram.org/`                                            | none                      |

The check downloads the first byte of a real file where it can and follows redirects: a package file from `uv.lock`, the latest python-build-standalone `SHA256SUMS` and the latest uv binary for the server's architecture. GitHub release downloads redirect to `release-assets.githubusercontent.com`, so both hosts must be allowed.

Ubuntu packages come from `archive.ubuntu.com` and `security.ubuntu.com`. The preflight check does not test them, but `apt` needs them. Allow them, or point apt at your mirror on the server yourself.

### Let's Encrypt

nginx requests Let's Encrypt certificates itself, with its ACME module, and does not use the proxy. With a `letsencrypt` domain, the server needs direct access to `acme-v02.api.letsencrypt.org`, and Let's Encrypt must reach the server on port 80. The deploy prints a warning when a proxy and a `letsencrypt` domain are both set. Behind a proxy, an uploaded certificate (`"type": "upload"`) is usually the better choice.

## What the deploy writes

Written only when `proxy` is set, all as root and mode `0644`:

| File                              | Used by                                                         |
| --------------------------------- | --------------------------------------------------------------- |
| `/root/.curlrc`                   | `curl` run through sudo (ensure_uv, rclone, nginx key download) |
| `/root/.wgetrc`                   | `wget` (borg install)                                           |
| `/root/.aria2/aria2.conf`         | `aria2c` for the large sync downloads                           |
| `/etc/ofm/proxy.env`              | `HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY` and lowercase variants  |
| `/etc/profile.d/ofm-proxy.sh`     | Login shells, including `uv sync` as the `ofm` user             |
| `/etc/apt/apt.conf.d/95ofm-proxy` | `apt-get`                                                       |
| `/etc/cron.d/ofm_linux_host`      | The sync command gets the proxy variables inline                |

Written when `proxy` or any mirror is set:

| File              | Content                                                          |
| ----------------- | ---------------------------------------------------------------- |
| `/etc/uv/uv.toml` | `python-install-mirror` and the `[[index]]` table for `uv_index` |

Every file except the cron file starts with the comment `Written by the OpenFreeMap linux_host deploy. The next deploy replaces it.` Each deploy first removes the files that carry this comment, so removing the `proxy` block and deploying again restores the direct setup. Files at these paths without the comment were written by someone else: the deploy never deletes them. If it needs to write one of these paths, it moves the existing file to `<path>.before-ofm-<timestamp>` and says so.

The cron file is generated from the repository file `linux_host/cron.d/ofm_linux_host`. Without a proxy it is copied unchanged.

## Check before deploying

Print what would be written. This does not connect to any server:

```bash
./linux_host/deploy_linux_host.py --config <name> --dry-run
```

Check each URL from a machine on the same network as the server, through the proxy:

```bash
curl -fsS -r 0-0 -o /dev/null -x http://proxy.example.internal:3128 https://btrfs.openfreemap.com/files.txt && echo ok
```

`-r 0-0` fetches only the first byte. The deploy uses the same request on the server, with `--noproxy` set from `no_proxy`. The deploy also needs `curl` on the server before the first step, which Ubuntu server images normally include.

Deploy, with the usual command:

```bash
./linux_host/deploy_linux_host.py --config <name>
```

## After the deploy

```bash
ssh <host> 'sudo cat /etc/cron.d/ofm_linux_host'
ssh <host> 'sudo -u ofm bash -lc "env | grep -i proxy"'
ssh <host> 'tail -f /data/ofm/linux_host/logs/linux_host_sync.log'
```

The first command should show the proxy variables in the sync line. The second shows the variables seen by login shells. The third shows the sync progress.

## Failure patterns

| Symptom                                                                                         | Cause and fix                                                                                                                                                                                  |
| ----------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Deploy stops with `The servers cannot reach these URLs through the proxy. Nothing was changed.` | The listed URL is not allowed on the proxy, or the proxy URL is wrong. Allow the URL or set the matching mirror.                                                                               |
| Check reports `curl: (56)` or `407`                                                             | The proxy requires authentication. Credentials in the URL are not recommended, see above. Use an IP-based allowlist.                                                                           |
| Check reports `curl: (60)` or `SSL certificate problem`                                         | A TLS-inspecting proxy presents a corporate CA the server does not trust. Install that CA in the server's system store first. This setup does not do that.                                     |
| Check fails for every URL with `curl: command not found`                                        | Install `curl` on the server before the first deploy.                                                                                                                                          |
| `uv sync` fails with a download error for Python                                                | Python 3.13 is needed, and Ubuntu 24.04 ships 3.12. Set `python_install_mirror`, or install a Python 3.13 binary and point uv at it.                                                           |
| `uv` installer fails while fetching the binary                                                  | The uv install script downloads the binary from GitHub, which `uv_install` does not change. Install uv manually at `/usr/local/bin/uv`; `ensure_uv` skips the installer when that file exists. |
| `apt-get update` fails for nginx with a key or signature error                                  | The `nginx_key` URL is wrong or returns HTML. Check it with `curl -fsS` as above.                                                                                                              |
| Sync log shows connection timeouts or `Could not resolve host`                                  | The cron line has no proxy variables. Check the cron file, and check that `no_proxy` does not cover the upstream hosts.                                                                        |
| `aria2c exit 28` in the sync log                                                                | The aria2 option was rejected by the installed aria2 version. Check the aria2 version and `/root/.aria2/aria2.conf`.                                                                           |

## Assumptions that are not verified

These need a test on a real server before you rely on them.

- aria2: `all-proxy` and `no-proxy` are documented aria2 options. Whether aria2 reads `/root/.aria2/aria2.conf` by default, and whether it reads proxy variables from the environment, was not confirmed. The sync runs with the proxy variables in its environment, and the config file is written as a second channel.
- curl and wget: the `curlrc` and `wgetrc` syntax is standard, but neither file has been tested against a live proxy.
- The Ubuntu archive is not covered by the preflight check. See the failure table.

Checked: uv 0.13 reads `python-install-mirror` and the `[[index]]` table from `/etc/uv/uv.toml` and builds the Python download URLs from the mirror. `apt-config dump` on Debian trixie reads `95ofm-proxy` with the marker comment and the per-host `DIRECT` entries.

## Test on a real server

Run these steps yourself against a test host. The deploy writes to the server, so check the dry-run output first.

1. Create `config/linux_host/proxied.jsonc` from the sample, add the `proxy` block and any mirrors, and set `areas` to `["monaco"]`.
2. Run `./linux_host/deploy_linux_host.py --config proxied --dry-run` and read the files it prints.
3. From a machine on the same network, run the `curl -fsS -r 0-0 ...` command from the check section for every URL in the allowlist. Fix each failure before deploying.
4. Run `./linux_host/deploy_linux_host.py --config proxied --host <host>`. Expect the preflight to pass, then the installs and the sync to run.
5. Run the commands from "After the deploy". Confirm that the sync log shows downloads and that `/data/ofm/linux_host/logs/linux_host_sync.log` has no proxy errors.
6. Remove the `proxy` block, deploy again, and confirm that `/root/.curlrc` and `/etc/uv/uv.toml` are gone.
