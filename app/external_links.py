import json
from pathlib import Path
from typing import Optional


# Editorial links are associated with catalog IDs so product renames keep their docs.
with Path(__file__).with_name("marketplace_links.json").open(encoding="utf-8") as source:
    _links = json.load(source)

_studio_sites = {name.casefold(): url for name, url in _links["studios"].items()}
_creator_aliases = _links.get("creator_aliases", {})
_creator_groups = {
    name.casefold(): group
    for group, aliases in _creator_aliases.items()
    for name in (group, *aliases)
}
CREATOR_DIRECTORY_REVISION = json.dumps(
    {"aliases": _creator_aliases, "sites": _studio_sites}, sort_keys=True, ensure_ascii=False,
)


def creator_group_name(name: str) -> str:
    label = (name or "").strip()
    return _creator_groups.get(label.casefold(), label)


def creator_group_aliases(name: str) -> tuple[str, ...]:
    return tuple(_creator_aliases.get(creator_group_name(name), ()))


def studio_website(name: str) -> str:
    return _studio_sites.get(creator_group_name(name).casefold(), "")


def product_documentation(item_id: str) -> Optional[dict]:
    entry = _links["products"].get(item_id)
    return {"url": entry["url"], "kind": entry["kind"]} if entry else None
