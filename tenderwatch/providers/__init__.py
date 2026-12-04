from __future__ import annotations

from .base import HttpProvider, ProviderError
from .gosplan import GosplanProvider
from .torgi import TorgiProvider

PROVIDERS: dict[str, type[HttpProvider]] = {
    "gosplan": GosplanProvider,
    "torgi": TorgiProvider,
}

__all__ = ["PROVIDERS", "GosplanProvider", "TorgiProvider", "HttpProvider", "ProviderError"]
