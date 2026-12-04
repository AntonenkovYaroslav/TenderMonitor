from __future__ import annotations

import os
import tempfile
from pathlib import Path

ENV_CA_BUNDLE = "TENDERWATCH_CA_BUNDLE"
ENV_INSECURE = "TENDERWATCH_TLS_INSECURE"

_bundle_cache: dict[tuple[str, ...], str] = {}


def _certifi_bundle() -> str:
    try:
        import certifi

        return Path(certifi.where()).read_text(encoding="utf-8")
    except Exception:
        return ""


def merge_ca_bundle(extra_paths: list[str | Path]) -> str:
    """Склеивает корни certifi с дополнительными сертификатами (например, НУЦ Минцифры).

    Возвращает путь к собранному PEM. Результат кэшируется по набору путей,
    потому что httpx читает файл на каждом соединении.
    """
    key = tuple(str(Path(p).resolve()) for p in extra_paths)
    if key in _bundle_cache:
        return _bundle_cache[key]

    parts = [_certifi_bundle()]
    for path in extra_paths:
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
        if "BEGIN CERTIFICATE" not in text:
            raise ValueError(
                f"{path}: ожидается PEM с BEGIN CERTIFICATE; конвертируйте DER: "
                f"openssl x509 -inform DER -in {path} -out {path}.pem"
            )
        parts.append(text)

    handle, target = tempfile.mkstemp(prefix="tenderwatch-ca-", suffix=".pem")
    with os.fdopen(handle, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))
    _bundle_cache[key] = target
    return target


def resolve_verify(
    ca_bundle: str | Path | None = None,
    *,
    insecure: bool | None = None,
) -> bool | str:
    """Определяет значение verify для httpx: путь к bundle, True или False."""
    if insecure is None:
        insecure = os.environ.get(ENV_INSECURE, "").lower() in {"1", "true", "yes"}
    if insecure:
        return False

    raw = ca_bundle if ca_bundle is not None else os.environ.get(ENV_CA_BUNDLE, "")
    paths = [p for p in str(raw).split(os.pathsep) if p.strip()] if raw else []
    if not paths:
        return True
    return merge_ca_bundle(paths)
