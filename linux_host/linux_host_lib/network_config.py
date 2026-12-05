from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ProxyConfig:
    http: str
    https: str
    no_proxy: str = ''


@dataclass(frozen=True, slots=True)
class MirrorsConfig:
    nginx_key: str | None = None
    nginx_repo: str | None = None
    uv_index: str | None = None
    python_install_mirror: str | None = None
    uv_install: str | None = None


def parse_proxy_config(jsonc_data: dict[str, Any]) -> ProxyConfig | None:
    raw = jsonc_data.get('proxy')
    if raw is None:
        return None
    return ProxyConfig(http=raw['http'], https=raw['https'], no_proxy=raw.get('no_proxy', ''))


def parse_mirrors_config(jsonc_data: dict[str, Any]) -> MirrorsConfig:
    raw = jsonc_data.get('mirrors', {})
    return MirrorsConfig(
        nginx_key=raw.get('nginx_key'),
        nginx_repo=raw.get('nginx_repo'),
        uv_index=raw.get('uv_index'),
        python_install_mirror=raw.get('python_install_mirror'),
        uv_install=raw.get('uv_install'),
    )
