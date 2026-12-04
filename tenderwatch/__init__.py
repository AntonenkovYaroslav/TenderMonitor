"""tenderwatch — сбор и поиск закупок из открытых источников."""

from .filters import Query, TextQuery
from .models import Tender
from .providers import PROVIDERS, GosplanProvider, TorgiProvider
from .service import dedupe, merge_tenders, sync
from .storage import Store

__all__ = [
    "Query",
    "TextQuery",
    "Tender",
    "Store",
    "PROVIDERS",
    "GosplanProvider",
    "TorgiProvider",
    "sync",
    "dedupe",
    "merge_tenders",
]

__version__ = "0.1.0"
