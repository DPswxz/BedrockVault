import json
from pathlib import Path
from typing import Optional


# Editorial links are associated with catalog IDs so product renames keep their docs.
with Path(__file__).with_name("marketplace_links.json").open(encoding="utf-8") as source:
    _links = json.load(source)

_studio_sites = {name.casefold(): url for name, url in _links["studios"].items()}


def studio_website(name: str) -> str:
    return _studio_sites.get((name or "").strip().casefold(), "")


def product_documentation(item_id: str) -> Optional[dict]:
    entry = _links["products"].get(item_id)
    return {"url": entry["url"], "kind": entry["kind"]} if entry else None
