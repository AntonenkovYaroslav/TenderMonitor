from __future__ import annotations

import ssl
import time
from abc import ABC, abstractmethod
from typing import Any, Iterator

import httpx

from ..filters import Query
from ..models import Tender
from ..tls import resolve_verify


class ProviderError(RuntimeError):
    pass


class HttpProvider(ABC):
    """Базовый HTTP-провайдер с повторами на 429 и 5xx."""

    name: str = ""
    description: str = ""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 30.0,
        retries: int = 3,
        client: httpx.Client | None = None,
        ca_bundle: str | None = None,
        insecure: bool | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.retries = retries
        self.verify = resolve_verify(ca_bundle, insecure=insecure)
        try:
            self._client = client or httpx.Client(
                timeout=timeout, follow_redirects=True, verify=self.verify
            )
        except ssl.SSLError as exc:
            raise ProviderError(
                f"не читается CA-bundle {self.verify!r}: {exc}. Нужен PEM с валидным X509: "
                "openssl x509 -inform DER -in cert.cer -out cert.pem"
            ) from exc

    def __enter__(self) -> "HttpProvider":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": "tenderwatch/0.1", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _get_json(self, path: str, params: list[tuple[str, str]] | dict[str, Any]) -> Any:
        return self._request_json("GET", path, params=params)

    def _post_json(self, path: str, body: dict[str, Any]) -> Any:
        return self._request_json("POST", path, body=body)

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: list[tuple[str, str]] | dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        last_error: Exception | None = None
        for attempt in range(self.retries):
            try:
                if method == "POST":
                    response = self._client.post(url, json=body, headers=self._headers())
                else:
                    response = self._client.get(url, params=params, headers=self._headers())
            except ssl.SSLError as exc:
                raise ProviderError(
                    f"{url}: не читается CA-bundle ({exc}). Нужен PEM с валидным X509: "
                    "openssl x509 -inform DER -in cert.cer -out cert.pem"
                ) from exc
            except httpx.HTTPError as exc:
                last_error = exc
                time.sleep(1.5 * (attempt + 1))
                continue
            if response.is_success:
                return response.json()
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = ProviderError(f"{url}: HTTP {response.status_code}")
                time.sleep(2.0 * (attempt + 1))
                continue
            raise ProviderError(f"{url}: HTTP {response.status_code} {response.text[:200]}")
        raise ProviderError(f"{url}: {last_error}")

    @abstractmethod
    def fetch(self, query: Query, *, limit: int = 100) -> Iterator[Tender]:
        """Возвращает тендеры, максимально отфильтрованные на стороне источника."""
