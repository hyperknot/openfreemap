import shlex
import time
from pathlib import Path
from typing import Any

from fabric import Connection

from linux_host.deploy_linux_host.linux_host_deploy_config import linux_host_deploy_config
from linux_host.deploy_linux_host.nginx import configure_nginx
from linux_host.deploy_linux_host.proxy import (
    FILE_MARKER,
    MANAGED_PATHS,
    AccessCheck,
    render_cron_file,
    render_server_files,
)
from linux_host.linux_host_lib.config_loader import (
    read_linux_host_jsonc_config,
    resolve_upload_cert_paths,
)
from linux_host.linux_host_lib.network_config import (
    ProxyConfig,
    parse_mirrors_config,
    parse_proxy_config,
)
from shared_lib.ssh_lib.utils import exists, put, put_str, set_permission


def clean_linux_host(c: Connection, areas: list[str]) -> None:
    # Replicas are rebuilt offline instead of reconciling old and new runtime
    # code. Assets, ACME state, and complete images for configured areas survive.
    c.sudo('rm -f /etc/cron.d/ofm_linux_host')
    c.sudo('rm -f /etc/logrotate.d/openfreemap-nginx')
    # Proxy and mirror files come back only if the config still sets them. Only files
    # this deploy wrote carry the marker; files written by someone else stay.
    for path in MANAGED_PATHS:
        quoted = shlex.quote(path)
        remove = f'grep -qsF {shlex.quote(FILE_MARKER)} {quoted} && rm -f {quoted} || true'
        c.sudo(f'bash -c {shlex.quote(remove)}')
    for signal in ('TERM', 'KILL'):
        command = (
            f"for pid in $(pgrep -f '[l]inux_host.py sync'); do "
            f'pkill -{signal} -P "$pid" || true; done'
        )
        c.sudo(f'bash -c {shlex.quote(command)}', warn=True)
        c.sudo(f"pkill -{signal} -f '[l]inux_host.py sync'", warn=True)
    c.sudo('systemctl stop nginx', warn=True)
    unmounts = "findmnt -rn -o TARGET | grep '^/mnt/ofm/' | sort -r | xargs -r -n1 umount"
    c.sudo(f'bash -c {shlex.quote(unmounts)}')
    c.sudo('rm -rf /mnt/ofm')
    c.sudo('mkdir -p /mnt/ofm')

    versions_dir = f'{linux_host_deploy_config.remote_linux_host_dir}/versions'
    c.sudo(f'mkdir -p {versions_dir}')
    keep_areas = ' '.join(f'! -name {shlex.quote(area)}' for area in areas)
    c.sudo(f'find {versions_dir} -mindepth 1 -maxdepth 1 {keep_areas} -exec rm -rf -- {{}} +')
    c.sudo(
        f'rm -rf {linux_host_deploy_config.remote_linux_host_dir}/runs '
        f'{linux_host_deploy_config.remote_linux_host_dir}/tmp'
    )

    c.sudo(
        f'rm -rf {linux_host_deploy_config.remote_source_dir} '
        f'{linux_host_deploy_config.remote_linux_host_config} '
        f'{linux_host_deploy_config.remote_linux_host_dir}/state '
        f'{linux_host_deploy_config.remote_linux_host_dir}/logs '
        f'{linux_host_deploy_config.remote_linux_host_dir}/logs_nginx '
        '/data/nginx/certs /data/nginx/config /data/nginx/logs /data/nginx/sites'
    )
    c.sudo('rm -f /run/lock/ofm_linux_host.lock')


def prepare_proxy(c: Connection, jsonc_data: dict[str, Any]) -> None:
    # Runs before apt, uv and the downloads, so they all see the same settings.
    proxy = parse_proxy_config(jsonc_data)
    mirrors = parse_mirrors_config(jsonc_data)
    for path, content in render_server_files(proxy, mirrors).items():
        if exists(c, path):
            # Not ours, or clean_linux_host would have removed it. Keep it aside.
            backup = f'{path}.before-ofm-{int(time.time())}'
            c.sudo(f'mv {shlex.quote(path)} {shlex.quote(backup)}')
            print(f'  moved existing {path} to {backup}')
        put_str(c, path, content, create_parent_dir=True)
        set_permission(c, path, permissions='0644')


def check_proxy_access(c: Connection, checks: list[AccessCheck], proxy: ProxyConfig) -> list[str]:
    """Return the labels of checks the server cannot reach through the proxy."""
    # Runs on the server, because that is the network the installs and the sync use.
    failures = []
    for check in checks:
        args = [
            'curl',
            '-sS',
            '-o',
            '/dev/null',
            '--max-time',
            '20',
            '-L',
            '-r',
            '0-0',
            '-x',
            proxy.https,
        ]
        if proxy.no_proxy:
            args += ['--noproxy', proxy.no_proxy]
        if check.strict:
            args.append('-f')
        args.append(check.url)
        if not c.run(shlex.join(args), hide=True, warn=True).ok:
            failures.append(f'{check.label}: {check.url}')
    return failures


def prepare_linux_host(c: Connection, jsonc_path: Path) -> None:
    jsonc_data = read_linux_host_jsonc_config(jsonc_path)
    configure_nginx(c, parse_mirrors_config(jsonc_data))

    c.sudo(f'mkdir -p {linux_host_deploy_config.remote_linux_host_dir}/logs')
    c.sudo(f'chown ofm:ofm {linux_host_deploy_config.remote_linux_host_dir}/logs')

    nginx_logs_dir = f'{linux_host_deploy_config.remote_linux_host_dir}/logs_nginx'
    c.sudo(f'mkdir -p {nginx_logs_dir}')
    c.sudo(f'chown nginx:nginx {nginx_logs_dir}')

    nginx_log_paths = ['/data/nginx/logs/nginx-error.log']
    for domain_data in jsonc_data['domains']:
        base_path = f'{nginx_logs_dir}/{domain_data["slug"]}'
        nginx_log_paths.append(f'{base_path}-access.jsonl')
    quoted_log_paths = ' '.join(shlex.quote(path) for path in nginx_log_paths)
    c.sudo(f'touch {quoted_log_paths}')
    c.sudo(f'chown nginx:adm {quoted_log_paths}')
    c.sudo(f'chmod 0640 {quoted_log_paths}')

    upload_jsonc_config_and_certs(c, jsonc_path)


def upload_jsonc_config_and_certs(c: Connection, jsonc_path: Path) -> None:
    jsonc_data = read_linux_host_jsonc_config(jsonc_path)
    c.sudo('mkdir -p /data/nginx/certs')
    c.sudo('rm -rf /data/nginx/certs/ofm-*')

    for domain_data in jsonc_data['domains']:
        if domain_data['cert']['type'] == 'upload':
            local_cert_path, local_key_path = resolve_upload_cert_paths(
                jsonc_path, domain_data['cert']['cert_path']
            )
            remote_cert_path = f'/data/nginx/certs/ofm-{domain_data["slug"]}.cert'
            remote_key_path = f'/data/nginx/certs/ofm-{domain_data["slug"]}.key'

            put(c, local_cert_path, remote_cert_path)
            put(c, local_key_path, remote_key_path)

    put(
        c,
        jsonc_path,
        f'{linux_host_deploy_config.remote_linux_host_config}/config.jsonc',
        user='ofm',
        create_parent_dir=True,
    )
    put(
        c,
        jsonc_path.parent / 'schema.json',
        f'{linux_host_deploy_config.remote_linux_host_config}/schema.json',
        user='ofm',
    )


def install_linux_host_cron(c: Connection, jsonc_data: dict[str, Any]) -> None:
    cron_path = linux_host_deploy_config.local_linux_host_dir / 'cron.d' / 'ofm_linux_host'
    proxy = parse_proxy_config(jsonc_data)
    if proxy is None:
        put(c, cron_path, '/etc/cron.d/')
        return

    remote_path = '/etc/cron.d/ofm_linux_host'
    put_str(c, remote_path, render_cron_file(cron_path.read_text(), proxy).rstrip('\n'))
    set_permission(c, remote_path, permissions='0644')
