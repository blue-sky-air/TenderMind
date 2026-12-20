"""Remote MinerU provider and attribution notice for Phase 1."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

MINERU_ATTRIBUTION = (
    "本服务部分文档解析能力基于 OpenDataLab MinerU 远程 API。"
    "MinerU 采用自定义开源许可（Apache-2.0 及附加条款）；"
    "向第三方提供在线服务时须在界面/文档显著位置保留 MinerU 使用署名。"
    "项目地址：https://github.com/opendatalab/MinerU"
)

if TYPE_CHECKING:
    from app.providers.mineru.adapter import convert_mineru_payload, parse_html_table
    from app.providers.mineru.client import (
        MinerUBatchSubmission,
        MinerUHttpClient,
        MinerUTaskStatus,
    )
    from app.providers.mineru.config import MinerUConfig
    from app.providers.mineru.provider import DEFAULT_MINERU_RAW_DIR, MinerUProvider

__all__ = [
    "DEFAULT_MINERU_RAW_DIR",
    "MINERU_ATTRIBUTION",
    "MinerUBatchSubmission",
    "MinerUConfig",
    "MinerUHttpClient",
    "MinerUProvider",
    "MinerUTaskStatus",
    "convert_mineru_payload",
    "parse_html_table",
]


def __getattr__(name: str) -> Any:
    if name == "MinerUConfig":
        from app.providers.mineru.config import MinerUConfig

        return MinerUConfig
    if name == "MinerUProvider":
        from app.providers.mineru.provider import MinerUProvider

        return MinerUProvider
    if name == "DEFAULT_MINERU_RAW_DIR":
        from app.providers.mineru.provider import DEFAULT_MINERU_RAW_DIR

        return DEFAULT_MINERU_RAW_DIR
    if name in {"MinerUHttpClient", "MinerUBatchSubmission", "MinerUTaskStatus"}:
        from app.providers.mineru import client

        return getattr(client, name)
    if name in {"convert_mineru_payload", "parse_html_table"}:
        from app.providers.mineru import adapter

        return getattr(adapter, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
