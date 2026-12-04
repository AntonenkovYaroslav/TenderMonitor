import os
from pathlib import Path

import pytest

from tenderwatch.providers.base import HttpProvider
from tenderwatch.tls import ENV_CA_BUNDLE, ENV_INSECURE, merge_ca_bundle, resolve_verify

FAKE_PEM = """-----BEGIN CERTIFICATE-----
MIIBfakecertificateforunittests
-----END CERTIFICATE-----
"""


def write_pem(tmp_path: Path, name: str = "nyc.pem") -> Path:
    path = tmp_path / name
    path.write_text(FAKE_PEM, encoding="utf-8")
    return path


def test_merge_ca_bundle_appends_extra_roots(tmp_path):
    extra = write_pem(tmp_path)
    merged = Path(merge_ca_bundle([extra]))
    text = merged.read_text(encoding="utf-8")
    assert FAKE_PEM.strip() in text
    assert text.count("BEGIN CERTIFICATE") >= 2


def test_merge_rejects_non_pem(tmp_path):
    bad = tmp_path / "bad.cer"
    bad.write_text("binary-ish", encoding="utf-8")
    with pytest.raises(ValueError, match="PEM"):
        merge_ca_bundle([bad])


def test_resolve_verify_defaults_and_env(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_INSECURE, raising=False)
    monkeypatch.delenv(ENV_CA_BUNDLE, raising=False)
    assert resolve_verify() is True

    extra = write_pem(tmp_path)
    monkeypatch.setenv(ENV_CA_BUNDLE, str(extra))
    assert resolve_verify() != True  # noqa: E712 — путь к bundle, не True

    monkeypatch.setenv(ENV_INSECURE, "1")
    assert resolve_verify() is False


def test_resolve_verify_multiple_paths(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_INSECURE, raising=False)
    first = write_pem(tmp_path, "a.pem")
    second = write_pem(tmp_path, "b.pem")
    monkeypatch.setenv(ENV_CA_BUNDLE, os.pathsep.join([str(first), str(second)]))
    path = Path(str(resolve_verify()))
    assert path.exists()
    assert path.read_text(encoding="utf-8").count("BEGIN CERTIFICATE") >= 3


class DummyProvider(HttpProvider):
    name = "dummy"

    def fetch(self, query, *, limit=100):
        return iter(())


def test_provider_passes_insecure_flag(tmp_path):
    provider = DummyProvider(base_url="https://example.test", insecure=True)
    assert provider.verify is False
    provider.close()
