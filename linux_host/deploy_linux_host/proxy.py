"""Renders the proxy and mirror settings for the server.

Everything here is pure: no network access and no server access. The single source
of truth is the `proxy` block in config.jsonc; every other setting is derived from it.
"""

import ipaddress
import shlex
import tomllib
from dataclasses import dataclass
from urllib.parse import urlsplit

from linux_host.linux_host_lib.network_config import MirrorsConfig, ProxyConfig
from shared_lib.ssh_lib.devops import UV_INSTALL_URL
from shared_lib.ssh_lib.nginx import NGINX_KEY_URL, NGINX_REPO_URL


PROXY_ENV_PATH = '/etc/ofm/proxy.env'
PROFILE_PATH = '/etc/profile.d/ofm-proxy.sh'
APT_PROXY_PATH = '/etc/apt/apt.conf.d/95ofm-proxy'
UV_CONFIG_PATH = '/etc/uv/uv.toml'

# Written only when a proxy or mirror is configured. Every deploy removes the ones that
# carry FILE_MARKER first, so a host whose config drops the proxy stops using it. Files
# without the marker were written by someone else and are never deleted.
MANAGED_PATHS = (
    '/root/.curlrc',
    '/root/.wgetrc',
    '/root/.aria2/aria2.conf',
    PROXY_ENV_PATH,
    PROFILE_PATH,
    APT_PROXY_PATH,
    UV_CONFIG_PATH,
)

# The cron line the sync command is inserted into. The marker is the prefix of the
# existing command; the proxy variables go between the marker and the script path.
CRON_SYNC_MARKER = 'sudo env PYTHONUNBUFFERED=1 '

FILE_MARKER = 'Written by the OpenFreeMap linux_host deploy. The next deploy replaces it.'

PYPI_URL = 'https://pypi.org/simple/'
PYPI_FILES_HOST = 'files.pythonhosted.org'
# Release downloads redirect from github.com to release-assets.githubusercontent.com.
# Checking a real asset with -L covers both hosts.
PYTHON_DOWNLOAD_URL = (
    'https://github.com/astral-sh/python-build-standalone/releases/latest/download/SHA256SUMS'
)
UV_BINARY_URL = (
    'https://github.com/astral-sh/uv/releases/latest/download/uv-{arch}-unknown-linux-gnu.tar.gz'
)
TELEGRAM_URL = 'https://api.telegram.org/'
BTRFS_FILES_URL = 'https://btrfs.openfreemap.com/files.txt'
ASSETS_URL = 'https://assets.openfreemap.com/deployed_versions'

PROFILE_SCRIPT = '\n'.join(['set -a', f'. {PROXY_ENV_PATH}', 'set +a'])


@dataclass(frozen=True, slots=True)
class AccessCheck:
    label: str
    url: str
    # Strict checks fail on any HTTP error. Non-strict ones only fail when the
    # connection fails, for endpoints whose root path answers with 404.
    strict: bool


def proxy_env(proxy: ProxyConfig) -> dict[str, str]:
    env = {'HTTP_PROXY': proxy.http, 'HTTPS_PROXY': proxy.https, 'NO_PROXY': proxy.no_proxy}
    # Tools differ: some read only the lowercase variants, so set both spellings.
    return env | {key.lower(): value for key, value in env.items()}


def render_curlrc(proxy: ProxyConfig) -> str:
    return '\n'.join([f'proxy = "{proxy.https}"', f'noproxy = "{proxy.no_proxy}"'])


def render_wgetrc(proxy: ProxyConfig) -> str:
    return '\n'.join(
        [
            'use_proxy = on',
            f'http_proxy = {proxy.http}',
            f'https_proxy = {proxy.https}',
            f'no_proxy = {proxy.no_proxy}',
        ]
    )


def render_aria2_conf(proxy: ProxyConfig) -> str:
    return '\n'.join([f'all-proxy={proxy.https}', f'no-proxy={proxy.no_proxy}'])


def render_proxy_env(proxy: ProxyConfig) -> str:
    return '\n'.join(f'{key}={shlex.quote(value)}' for key, value in proxy_env(proxy).items())


def bypasses_proxy(host: str, no_proxy: str) -> bool:
    """Whether a host matches no_proxy, as curl reads it: names, domain suffixes, IPs, CIDRs."""
    for entry in (part.strip() for part in no_proxy.split(',')):
        if not entry:
            continue
        if entry == '*':
            return True
        try:
            if ipaddress.ip_address(host) in ipaddress.ip_network(entry, strict=False):
                return True
            continue
        except ValueError:
            pass
        domain = entry.lstrip('.').lower()
        if host.lower() == domain or host.lower().endswith('.' + domain):
            return True
    return False


def direct_hosts(proxy: ProxyConfig, mirrors: MirrorsConfig) -> list[str]:
    """Hosts apt must reach without the proxy.

    apt has no no_proxy setting, only per-host DIRECT entries for exact names. These are
    the plain host names in no_proxy plus every mirror host that no_proxy covers.
    """
    hosts: list[str] = []
    for entry in (part.strip() for part in proxy.no_proxy.split(',')):
        if entry and entry != '*' and not entry.startswith('.') and '/' not in entry:
            hosts.append(entry)
    for url in mirror_urls(mirrors):
        host = urlsplit(url).hostname
        if host and bypasses_proxy(host, proxy.no_proxy):
            hosts.append(host)
    return list(dict.fromkeys(hosts))


def mirror_urls(mirrors: MirrorsConfig) -> list[str]:
    urls = [
        mirrors.nginx_key,
        mirrors.nginx_repo,
        mirrors.uv_index,
        mirrors.python_install_mirror,
        mirrors.uv_install,
    ]
    return [url for url in urls if url is not None]


def render_apt_proxy(proxy: ProxyConfig, mirrors: MirrorsConfig) -> str:
    lines = [
        f'Acquire::http::Proxy "{proxy.http}";',
        f'Acquire::https::Proxy "{proxy.https}";',
    ]
    for host in direct_hosts(proxy, mirrors):
        lines += [
            f'Acquire::http::Proxy::{host} "DIRECT";',
            f'Acquire::https::Proxy::{host} "DIRECT";',
        ]
    return '\n'.join(lines)


def render_uv_config(mirrors: MirrorsConfig) -> str | None:
    lines: list[str] = []
    # Top-level keys must come before the [[index]] table, or TOML puts them in it.
    if mirrors.python_install_mirror is not None:
        lines.append(f'python-install-mirror = "{mirrors.python_install_mirror}"')
    if mirrors.uv_index is not None:
        if lines:
            lines.append('')
        lines += ['[[index]]', f'url = "{mirrors.uv_index}"', 'default = true']
    if not lines:
        return None
    return '\n'.join(lines)


def render_server_files(proxy: ProxyConfig | None, mirrors: MirrorsConfig) -> dict[str, str]:
    """Return the files to write on the server, keyed by remote path.

    Every file starts with FILE_MARKER, so the next deploy can tell its own files apart.
    """
    files: dict[str, str] = {}
    if proxy is not None:
        files['/root/.curlrc'] = render_curlrc(proxy)
        files['/root/.wgetrc'] = render_wgetrc(proxy)
        files['/root/.aria2/aria2.conf'] = render_aria2_conf(proxy)
        files[PROXY_ENV_PATH] = render_proxy_env(proxy)
        files[PROFILE_PATH] = PROFILE_SCRIPT
        files[APT_PROXY_PATH] = render_apt_proxy(proxy, mirrors)
    uv_config = render_uv_config(mirrors)
    if uv_config is not None:
        files[UV_CONFIG_PATH] = uv_config
    return {
        path: f'{"//" if path == APT_PROXY_PATH else "#"} {FILE_MARKER}\n{content}'
        for path, content in files.items()
    }


def render_cron_file(template: str, proxy: ProxyConfig | None) -> str:
    """Return the cron file with the proxy variables set for the sync command."""
    if proxy is None:
        return template
    if CRON_SYNC_MARKER not in template:
        raise ValueError('cron template does not contain the sync command marker')

    assignments = []
    for key, value in proxy_env(proxy).items():
        # cron treats an unescaped % as a newline, so escape it before quoting.
        assignments.append(f'{key}={shlex.quote(value.replace("%", "\\%"))}')
    return template.replace(CRON_SYNC_MARKER, CRON_SYNC_MARKER + ' '.join(assignments) + ' ', 1)


def locked_pypi_file_url(uv_lock: str) -> str | None:
    """A package file URL from uv.lock, to check the host uv downloads from."""
    for package in tomllib.loads(uv_lock).get('package', []):
        for dist in [package.get('sdist', {}), *package.get('wheels', [])]:
            url = dist.get('url', '')
            if urlsplit(url).hostname == PYPI_FILES_HOST:
                return url
    return None


def access_checks(
    areas: tuple[str, ...] | list[str],
    mirrors: MirrorsConfig,
    *,
    codename: str,
    arch: str,
    uv_installed: bool,
    pypi_file_url: str | None,
    telegram_configured: bool,
) -> list[AccessCheck]:
    """URLs the server must reach through the proxy before any change is made.

    Downloads are checked with a real file where possible, because index pages and
    download hosts differ (PyPI and files.pythonhosted.org, github.com and its CDN).
    """
    nginx_repo = (mirrors.nginx_repo or NGINX_REPO_URL).rstrip('/')
    uv_index = (mirrors.uv_index or PYPI_URL).rstrip('/')
    checks = [AccessCheck('btrfs image index', BTRFS_FILES_URL, strict=True)]
    checks += [
        AccessCheck(f'deployed version {area}', f'{ASSETS_URL}/{area}.txt', strict=True)
        for area in areas
    ]
    checks += [
        AccessCheck('nginx signing key', mirrors.nginx_key or NGINX_KEY_URL, strict=True),
        AccessCheck('nginx apt repository', f'{nginx_repo}/dists/{codename}/Release', strict=True),
        AccessCheck('PyPI index', uv_index, strict=True),
    ]
    # With a uv_index mirror, uv downloads the files from the mirror, not from PyPI.
    if mirrors.uv_index is None and pypi_file_url is not None:
        checks.append(AccessCheck('PyPI package download', pypi_file_url, strict=True))
    checks.append(
        AccessCheck(
            'Python downloads', mirrors.python_install_mirror or PYTHON_DOWNLOAD_URL, strict=True
        )
    )
    # The uv installer runs only when uv is missing. Its script downloads the binary
    # from GitHub even when uv_install points at a mirror.
    if not uv_installed:
        checks += [
            AccessCheck('uv installer', mirrors.uv_install or UV_INSTALL_URL, strict=True),
            AccessCheck('uv binary download', UV_BINARY_URL.format(arch=arch), strict=True),
        ]
    if telegram_configured:
        checks.append(AccessCheck('Telegram API', TELEGRAM_URL, strict=False))
    return checks
