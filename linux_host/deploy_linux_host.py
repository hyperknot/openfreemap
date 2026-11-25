#!/usr/bin/env -S uv run python -P

from pathlib import Path
from typing import Any

import click

from linux_host.deploy_linux_host.linux_host_deploy_config import linux_host_deploy_config
from linux_host.deploy_linux_host.proxy import (
    access_checks,
    locked_pypi_file_url,
    render_cron_file,
    render_server_files,
)
from linux_host.deploy_linux_host.tasks_linux_host import (
    check_proxy_access,
    clean_linux_host,
    install_linux_host_cron,
    prepare_linux_host,
    prepare_proxy,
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
from shared_lib.deploy_shared.cli_helpers import common_options, get_connection
from shared_lib.deploy_shared.tasks_shared import prepare_shared
from shared_lib.ssh_lib.devops import UV_BIN
from shared_lib.ssh_lib.utils import exists, ubuntu_codename


@click.command()
@common_options
@click.option('--dry-run', is_flag=True, help='Print the generated server files and exit')
def deploy(
    config_name: str,
    hostname: str | None,
    user: str | None,
    port: int | None,
    noninteractive: bool,
    dry_run: bool,
) -> None:
    jsonc_path, jsonc_data = load_jsonc_config(config_name)
    validate_local_cert_files(jsonc_path, jsonc_data)
    if dry_run:
        print_dry_run(jsonc_data)
        return
    hosts = resolve_hosts(jsonc_data, hostname)
    if not confirm_hosts(hosts, noninteractive):
        return

    proxy = parse_proxy_config(jsonc_data)
    if proxy is not None:
        warn_letsencrypt_behind_proxy(jsonc_data)
        check_proxy_access_on_hosts(hosts, user, port, jsonc_data, proxy)

    for host in hosts:
        c = get_connection(host, user, port)
        clean_linux_host(c, jsonc_data['areas'])
        prepare_proxy(c, jsonc_data)
        prepare_shared(
            c,
            linux_host_deploy_config,
            uv_install_url=parse_mirrors_config(jsonc_data).uv_install,
        )
        prepare_linux_host(c, jsonc_path)
        install_linux_host_cron(c, jsonc_data)
        click.echo(f'Automatic sync scheduled on {host}.')
        click.echo('Follow progress with: tail -f /data/ofm/linux_host/logs/linux_host_sync.log')
        print_success_message(jsonc_data)


def validate_local_cert_files(jsonc_path: Path, jsonc_data: dict[str, Any]) -> None:
    # Validate every upload before opening any SSH connection. Direct upload then
    # needs no remote staging and invalid local input cannot change a replica.
    for domain_data in jsonc_data['domains']:
        cert = domain_data['cert']
        if cert['type'] != 'upload':
            continue

        cert_path, key_path = resolve_upload_cert_paths(jsonc_path, cert['cert_path'])
        if not cert_path.is_file() or not key_path.is_file():
            raise click.ClickException(
                f'Certificate or key file for {domain_data["domain"]} was not found.\n'
                f'Make sure these files exist:\n{cert_path}\n{key_path}'
            )


def resolve_hosts(jsonc_data: dict[str, Any], hostname: str | None) -> list[str]:
    hosts = jsonc_data['hosts']
    if hostname and hostname not in hosts:
        raise click.ClickException(f'Host {hostname} not found in hosts config')
    if not hostname and len(hosts) > 1:
        raise click.ClickException(
            'The config contains multiple hosts. Select one with --host to avoid downtime.'
        )
    return [hostname] if hostname else hosts


def confirm_hosts(hosts: list[str], noninteractive: bool) -> bool:
    return noninteractive or click.confirm(f'Run on {", ".join(hosts)}?')


def check_proxy_access_on_hosts(
    hosts: list[str],
    user: str | None,
    port: int | None,
    jsonc_data: dict[str, Any],
    proxy: ProxyConfig,
) -> None:
    # Check every host before changing any, so one unreachable URL stops the whole deploy.
    mirrors = parse_mirrors_config(jsonc_data)
    pypi_file_url = locked_pypi_file_url(read_uv_lock())
    problems: list[str] = []
    for host in hosts:
        c = get_connection(host, user, port)
        checks = access_checks(
            jsonc_data['areas'],
            mirrors,
            codename=ubuntu_codename(c),
            arch=c.run('uname -m', hide=True).stdout.strip(),
            uv_installed=exists(c, UV_BIN),
            pypi_file_url=pypi_file_url,
            telegram_configured=bool(jsonc_data.get('telegram_token')),
        )
        problems += [f'{host}: {failure}' for failure in check_proxy_access(c, checks, proxy)]
    if problems:
        raise click.ClickException(
            'The servers cannot reach these URLs through the proxy. Nothing was changed.\n'
            + '\n'.join(f'  {problem}' for problem in problems)
            + '\nSee docs/restricted_network.md for the required allowlist.'
        )


def read_uv_lock() -> str:
    return (linux_host_deploy_config.local_repo_root / 'uv.lock').read_text()


def warn_letsencrypt_behind_proxy(jsonc_data: dict[str, Any]) -> None:
    # nginx requests Let's Encrypt certificates itself and does not use the proxy.
    domains = [
        domain['domain']
        for domain in jsonc_data['domains']
        if domain.get('cert', {}).get('type') == 'letsencrypt'
    ]
    if domains:
        click.secho(
            f"Warning: Let's Encrypt is set for {', '.join(domains)}. nginx requests these "
            'certificates without the proxy, so it needs direct access to '
            "acme-v02.api.letsencrypt.org, and Let's Encrypt must reach the server on "
            'port 80. Otherwise use an uploaded certificate. '
            'See docs/restricted_network.md.',
            fg='yellow',
        )


def print_dry_run(jsonc_data: dict[str, Any]) -> None:
    # Prints the same content the deploy would write, without connecting to any host.
    proxy = parse_proxy_config(jsonc_data)
    mirrors = parse_mirrors_config(jsonc_data)
    click.echo('Dry run: no host is contacted and nothing is changed.')

    files = render_server_files(proxy, mirrors)
    if not files:
        click.echo('\nNo proxy or mirror files would be written.')
    for path, content in files.items():
        click.secho(f'\n# {path}', fg='cyan')
        click.echo(content)

    cron_path = linux_host_deploy_config.local_linux_host_dir / 'cron.d' / 'ofm_linux_host'
    click.secho('\n# /etc/cron.d/ofm_linux_host', fg='cyan')
    click.echo(render_cron_file(cron_path.read_text(), proxy))

    if proxy is not None:
        click.echo()
        warn_letsencrypt_behind_proxy(jsonc_data)
        click.echo(
            '\nAccess checks run through the proxy. The Ubuntu codename and the CPU '
            'architecture are read on the server; the uv checks run only if uv is missing:'
        )
        checks = access_checks(
            jsonc_data['areas'],
            mirrors,
            codename='<codename>',
            arch='<arch>',
            uv_installed=False,
            pypi_file_url=locked_pypi_file_url(read_uv_lock()),
            telegram_configured=bool(jsonc_data.get('telegram_token')),
        )
        for check in checks:
            click.echo(f'  {check.label}: {check.url}')


def print_success_message(jsonc_data: dict[str, Any]) -> None:
    style_url = f'https://{jsonc_data["domains"][0]["domain"]}/styles/liberty'
    click.echo()
    click.secho('linux_host setup complete.', fg='green')
    click.echo('After synchronization, use this style URL in a MapLibre map:')
    click.secho(style_url, fg='cyan')
    click.echo()


def load_jsonc_config(config_name: str) -> tuple[Path, dict[str, Any]]:
    if config_name.endswith('.jsonc'):
        raise click.ClickException(
            'Config names should not include .jsonc.\n\nExample:\n'
            '  ./linux_host/deploy_linux_host.py --config staging'
        )

    jsonc_path = linux_host_deploy_config.local_linux_host_config_dir / f'{config_name}.jsonc'
    if not jsonc_path.is_file():
        config_dir = linux_host_deploy_config.local_linux_host_config_dir
        repo_root = linux_host_deploy_config.local_repo_root
        raise click.ClickException(
            f'Config file not found:\n  {jsonc_path.relative_to(repo_root)}\n\n'
            f'Create it from the sample:\n  cp '
            f'{(config_dir / "config.sample.jsonc").relative_to(repo_root)} '
            f'{(config_dir / f"{config_name}.jsonc").relative_to(repo_root)}\n\n'
            f'Then run:\n  ./linux_host/deploy_linux_host.py --config {config_name}'
        )

    try:
        jsonc_data = read_linux_host_jsonc_config(jsonc_path)
    except RuntimeError as e:
        raise click.ClickException(str(e)) from e
    return jsonc_path, jsonc_data


if __name__ == '__main__':
    deploy()
