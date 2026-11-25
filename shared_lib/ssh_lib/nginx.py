from pathlib import Path

from fabric import Connection

from .apt import apt_get_install, apt_get_update, setup_apt_repository
from .utils import exists, put, ubuntu_codename


NGINX_REPO_NAME = 'nginx'
NGINX_KEY_URL = 'https://nginx.org/keys/nginx_signing.key'
NGINX_REPO_URL = 'https://nginx.org/packages/mainline/ubuntu'


def deploy_nginx_base_config(
    c: Connection,
    assets_dir: str | Path,
    *,
    install_cloudflare_conf: bool = True,
    nginx_key_url: str | None = None,
    nginx_repo_url: str | None = None,
) -> None:
    update_nginx_packages(c, key_url=nginx_key_url, repo_url=nginx_repo_url)

    c.sudo('mkdir -p /data/nginx/config /data/nginx/logs /data/nginx/sites /data/nginx/acme')
    lock_down_acme_dir(c, '/data/nginx/acme')
    ensure_self_signed_cert(c)

    assets_dir = Path(assets_dir)
    put(c, assets_dir / 'nginx.conf', '/etc/nginx/nginx.conf')
    put(c, assets_dir / 'mime.types', '/etc/nginx/mime.types')
    put(c, assets_dir / 'default_disable.conf', '/data/nginx/sites/default_disable.conf')
    if install_cloudflare_conf:
        put(c, assets_dir / 'cloudflare.conf', '/data/nginx/config/cloudflare.conf')
    else:
        c.sudo('rm -f /data/nginx/config/cloudflare.conf')

    c.sudo('nginx -t')
    c.sudo('systemctl restart nginx')


def update_nginx_packages(
    c: Connection, *, key_url: str | None = None, repo_url: str | None = None
) -> None:
    setup_apt_repository(
        c,
        repo_name=NGINX_REPO_NAME,
        key_url=key_url or NGINX_KEY_URL,
        repo_url=repo_url or NGINX_REPO_URL,
        suite=ubuntu_codename(c),
        component='nginx',
    )

    apt_get_update(c, NGINX_REPO_NAME)
    apt_get_install(c, 'nginx nginx-module-acme')


def lock_down_acme_dir(c: Connection, path: str) -> None:
    # nginx-acme writes its key files 0666, so the directory modes protect them.
    c.sudo(f'chown -R nginx:nginx {path}')
    c.sudo(f'find {path} -type d -exec chmod 700 {{}} +')
    c.sudo(f'find {path} -type f -exec chmod 600 {{}} +')


def ensure_self_signed_cert(c: Connection) -> None:
    if exists(c, '/etc/nginx/ssl/self_signed.cert'):
        return

    c.sudo('mkdir -p /etc/nginx/ssl')
    c.sudo(
        'openssl req -x509 -nodes -days 3650 -newkey rsa:2048 '
        + '-keyout /etc/nginx/ssl/self_signed.key -out /etc/nginx/ssl/self_signed.cert '
        + '-subj "/C=US/ST=Dummy/L=Dummy/O=Dummy/CN=example.com"',
        hide=True,
    )
