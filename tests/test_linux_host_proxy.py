import tomllib

import pytest

from linux_host.deploy_linux_host.proxy import (
    APT_PROXY_PATH,
    FILE_MARKER,
    MANAGED_PATHS,
    PROFILE_PATH,
    PROXY_ENV_PATH,
    UV_CONFIG_PATH,
    access_checks,
    bypasses_proxy,
    locked_pypi_file_url,
    proxy_env,
    render_apt_proxy,
    render_cron_file,
    render_curlrc,
    render_proxy_env,
    render_server_files,
    render_uv_config,
)
from linux_host.linux_host_lib.network_config import (
    MirrorsConfig,
    ProxyConfig,
    parse_mirrors_config,
    parse_proxy_config,
)


PROXY_URL = 'http://proxy.example.internal:3128'
PROXY = ProxyConfig(
    http=PROXY_URL,
    https=PROXY_URL,
    no_proxy='localhost,127.0.0.1,.example.internal',
)
NO_MIRRORS = MirrorsConfig()
FULL_MIRRORS = MirrorsConfig(
    nginx_key='https://mirror.example.internal/nginx/key',
    nginx_repo='https://mirror.example.internal/nginx/repo',
    uv_index='https://mirror.example.internal/pypi/simple',
    python_install_mirror='https://mirror.example.internal/python',
    uv_install='https://mirror.example.internal/uv/install.sh',
)
PYPI_FILE_URL = 'https://files.pythonhosted.org/packages/aa/bb/fabric-3.2.2-py3-none-any.whl'
UV_LOCK = f'''
version = 1

[[package]]
name = "fabric"
source = {{ registry = "https://pypi.org/simple" }}
wheels = [
    {{ url = "{PYPI_FILE_URL}" }},
]
'''
CRON_TEMPLATE = (
    'SHELL=/bin/bash\n'
    '* * * * * ofm     cd /data/ofm/src && sudo env PYTHONUNBUFFERED=1 '
    './linux_host/scripts/linux_host.py sync >> /data/ofm/linux_host/logs/linux_host_sync.log '
    '2>&1\n'
)


def test_absent_proxy_block_parses_to_none():
    assert parse_proxy_config({'domains': []}) is None


def test_proxy_block_parses_with_default_no_proxy():
    proxy = parse_proxy_config({'proxy': {'http': 'http://p:1', 'https': 'http://p:1'}})

    assert proxy == ProxyConfig(http='http://p:1', https='http://p:1', no_proxy='')


def test_absent_mirrors_block_parses_to_all_none():
    assert parse_mirrors_config({}) == MirrorsConfig()


def test_proxy_env_has_upper_and_lower_case_names():
    env = proxy_env(PROXY)

    assert env['HTTP_PROXY'] == PROXY_URL
    assert env['https_proxy'] == PROXY_URL
    assert env['NO_PROXY'] == PROXY.no_proxy
    assert env['no_proxy'] == PROXY.no_proxy


def test_without_proxy_or_mirrors_nothing_is_written():
    assert render_server_files(None, NO_MIRRORS) == {}


def test_full_config_writes_every_managed_path():
    assert set(render_server_files(PROXY, FULL_MIRRORS)) == set(MANAGED_PATHS)


def test_mirrors_alone_write_only_uv_config():
    files = render_server_files(None, MirrorsConfig(uv_index='https://m/simple'))

    assert set(files) == {UV_CONFIG_PATH}


def test_curlrc_uses_https_proxy_and_no_proxy():
    assert render_curlrc(PROXY).splitlines() == [
        f'proxy = "{PROXY_URL}"',
        'noproxy = "localhost,127.0.0.1,.example.internal"',
    ]


def test_proxy_env_file_quotes_values_that_need_it():
    proxy = ProxyConfig(http='http://p:1', https='http://p:1', no_proxy='*.example.internal')

    lines = render_proxy_env(proxy).splitlines()

    assert "NO_PROXY='*.example.internal'" in lines
    assert 'HTTP_PROXY=http://p:1' in lines


def test_profile_script_exports_the_proxy_file_for_login_shells():
    files = render_server_files(PROXY, NO_MIRRORS)

    assert files[PROFILE_PATH].splitlines()[1:] == ['set -a', f'. {PROXY_ENV_PATH}', 'set +a']


def test_every_server_file_starts_with_the_marker_as_a_comment():
    files = render_server_files(PROXY, FULL_MIRRORS)

    for path, content in files.items():
        comment = '//' if path == APT_PROXY_PATH else '#'
        assert content.splitlines()[0] == f'{comment} {FILE_MARKER}'


def test_uv_config_with_marker_still_parses_as_toml():
    text = render_server_files(None, FULL_MIRRORS)[UV_CONFIG_PATH]

    assert tomllib.loads(text)['index'][0]['url'] == FULL_MIRRORS.uv_index


def test_apt_proxy_sets_http_and_https():
    assert render_apt_proxy(PROXY, NO_MIRRORS).splitlines() == [
        f'Acquire::http::Proxy "{PROXY_URL}";',
        f'Acquire::https::Proxy "{PROXY_URL}";',
        'Acquire::http::Proxy::localhost "DIRECT";',
        'Acquire::https::Proxy::localhost "DIRECT";',
        'Acquire::http::Proxy::127.0.0.1 "DIRECT";',
        'Acquire::https::Proxy::127.0.0.1 "DIRECT";',
    ]
    assert APT_PROXY_PATH in render_server_files(PROXY, NO_MIRRORS)


def test_apt_reaches_mirrors_covered_by_no_proxy_directly():
    lines = render_apt_proxy(PROXY, FULL_MIRRORS).splitlines()

    assert 'Acquire::https::Proxy::mirror.example.internal "DIRECT";' in lines
    assert lines.count('Acquire::https::Proxy::mirror.example.internal "DIRECT";') == 1


def test_apt_sends_mirrors_outside_no_proxy_through_the_proxy():
    mirrors = MirrorsConfig(nginx_repo='https://nginx.example.org/packages')

    assert 'nginx.example.org' not in render_apt_proxy(PROXY, mirrors)


@pytest.mark.parametrize(
    ('host', 'no_proxy', 'expected'),
    [
        ('mirror.example.internal', '.example.internal', True),
        ('example.internal', '.example.internal', True),
        ('mirror.example.internal', 'example.internal', True),
        ('badexample.internal', 'example.internal', False),
        ('10.1.2.3', '10.0.0.0/8', True),
        ('192.168.1.1', '10.0.0.0/8', False),
        ('anything', '*', True),
        ('pypi.org', '', False),
    ],
)
def test_bypasses_proxy_matches_like_curl(host, no_proxy, expected):
    assert bypasses_proxy(host, no_proxy) is expected


def test_no_mirrors_means_no_uv_config():
    assert render_uv_config(NO_MIRRORS) is None


def test_index_and_python_mirror_parse_as_toml():
    data = tomllib.loads(render_uv_config(FULL_MIRRORS) or '')

    assert data['python-install-mirror'] == FULL_MIRRORS.python_install_mirror
    assert data['index'] == [{'url': FULL_MIRRORS.uv_index, 'default': True}]


def test_python_mirror_comes_before_index_table():
    text = render_uv_config(FULL_MIRRORS) or ''

    assert text.index('python-install-mirror') < text.index('[[index]]')


def test_index_alone_has_no_leading_blank_line():
    text = render_uv_config(MirrorsConfig(uv_index='https://m/simple')) or ''

    assert text.startswith('[[index]]')


def test_without_proxy_the_cron_template_is_returned_unchanged():
    assert render_cron_file(CRON_TEMPLATE, None) == CRON_TEMPLATE


def test_with_proxy_the_sync_command_gets_the_variables():
    cron = render_cron_file(CRON_TEMPLATE, PROXY)

    assert (
        f'sudo env PYTHONUNBUFFERED=1 HTTP_PROXY={PROXY_URL} HTTPS_PROXY={PROXY_URL} '
        'NO_PROXY=localhost,127.0.0.1,.example.internal '
    ) in cron
    assert f'https_proxy={PROXY_URL}' in cron
    assert './linux_host/scripts/linux_host.py sync >>' in cron


def test_removing_the_variables_restores_the_cron_template():
    cron = render_cron_file(CRON_TEMPLATE, PROXY)
    start = cron.index('HTTP_PROXY=')
    end = cron.index('./linux_host/scripts')

    assert cron[:start] + cron[end:] == CRON_TEMPLATE


def test_percent_in_a_value_is_escaped_for_cron():
    proxy = ProxyConfig(http='http://p:1', https='http://u%40x:1', no_proxy='')

    assert 'u\\%40x' in render_cron_file(CRON_TEMPLATE, proxy)


def test_cron_template_without_sync_command_is_rejected():
    with pytest.raises(ValueError, match='sync command'):
        render_cron_file('* * * * * ofm /bin/true\n', PROXY)


def checks_for(mirrors, **overrides):
    args = {
        'codename': 'noble',
        'arch': 'x86_64',
        'uv_installed': False,
        'pypi_file_url': PYPI_FILE_URL,
        'telegram_configured': False,
    }
    return access_checks(['monaco'], mirrors, **(args | overrides))


def test_upstream_urls_are_used_without_mirrors():
    urls = {check.label: check.url for check in checks_for(NO_MIRRORS)}

    assert urls['btrfs image index'] == 'https://btrfs.openfreemap.com/files.txt'
    assert (
        urls['deployed version monaco']
        == 'https://assets.openfreemap.com/deployed_versions/monaco.txt'
    )
    assert urls['nginx signing key'] == 'https://nginx.org/keys/nginx_signing.key'
    assert (
        urls['nginx apt repository']
        == 'https://nginx.org/packages/mainline/ubuntu/dists/noble/Release'
    )
    assert urls['PyPI index'] == 'https://pypi.org/simple'
    assert urls['PyPI package download'] == PYPI_FILE_URL
    assert urls['Python downloads'].startswith('https://github.com/')
    assert urls['Python downloads'].endswith('/releases/latest/download/SHA256SUMS')
    assert urls['uv binary download'].endswith('/uv-x86_64-unknown-linux-gnu.tar.gz')
    assert 'Telegram API' not in urls


def test_mirrors_replace_the_upstream_urls():
    urls = {check.label: check.url for check in checks_for(FULL_MIRRORS)}

    assert urls['nginx signing key'] == FULL_MIRRORS.nginx_key
    assert urls['nginx apt repository'] == f'{FULL_MIRRORS.nginx_repo}/dists/noble/Release'
    assert urls['PyPI index'] == FULL_MIRRORS.uv_index
    assert urls['uv installer'] == FULL_MIRRORS.uv_install
    assert urls['Python downloads'] == FULL_MIRRORS.python_install_mirror
    # uv downloads the packages from the mirror, so files.pythonhosted.org is not needed.
    assert 'PyPI package download' not in urls
    # The uv install script still downloads the binary from GitHub.
    assert 'uv binary download' in urls


def test_uv_checks_are_skipped_when_uv_is_installed():
    labels = {check.label for check in checks_for(NO_MIRRORS, uv_installed=True)}

    assert 'uv installer' not in labels
    assert 'uv binary download' not in labels


def test_locked_pypi_file_url_comes_from_uv_lock():
    assert locked_pypi_file_url(UV_LOCK) == PYPI_FILE_URL
    assert locked_pypi_file_url('version = 1') is None


def test_telegram_check_is_non_strict():
    telegram = next(
        check
        for check in checks_for(NO_MIRRORS, telegram_configured=True)
        if check.label == 'Telegram API'
    )

    assert telegram.strict is False
