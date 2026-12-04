import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_KEYS = {
    "key", "source", "sources", "law", "number", "title", "price", "currency",
    "region", "okpd2", "customers", "purchase_type", "status", "published_at", "end_at", "url",
    "docs_url", "files",
}


def test_page_assets_exist():
    for name in ("index.html", "styles.css", "app.js"):
        path = ROOT / name
        assert path.exists(), f"нет {name}"
        assert path.stat().st_size > 1000, f"{name} подозрительно мал"


def test_page_references_assets():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    assert 'href="styles.css"' in html
    assert 'src="app.js"' in html
    for view in ("search", "sources", "stats"):
        assert f'id="view-{view}"' in html


def test_dataset_matches_page_contract():
    data_path = ROOT / "data.json"
    if not data_path.exists():
        return
    payload = json.loads(data_path.read_text(encoding="utf-8"))
    assert payload["total"] == len(payload["items"]) or payload["total"] >= len(payload["items"])
    for item in payload["items"][:50]:
        assert set(item) == REQUIRED_KEYS
        assert item["law"] in {"44", "223", "615", "torgi"}
        assert item["title"]
