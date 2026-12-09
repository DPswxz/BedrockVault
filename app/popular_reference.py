"""Keep the order of the public CHUNK Popular chart, joined to our catalog."""

import asyncio
import logging
from html.parser import HTMLParser
from uuid import UUID

import httpx

from .db import get_conn, utc_now_iso

CHUNK_POPULAR_URL = "https://chunk.gg/popular"
CHECK_INTERVAL = 6 * 60 * 60


class PopularGridParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.ids = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "section" and (self.depth or "product-grid" in classes):
            self.depth += 1
        if self.depth and tag == "product-frame" and "product-card" in classes:
            item_id = attrs.get("data-id")
            if item_id:
                self.ids.append(str(UUID(item_id)))

    def handle_endtag(self, tag):
        if tag == "section" and self.depth:
            self.depth -= 1


def parse_popular_ids(html: str) -> list[str]:
    parser = PopularGridParser()
    parser.feed(html)
    ids = list(dict.fromkeys(parser.ids))
    if not 12 <= len(ids) <= 200:
        raise ValueError("Unexpected CHUNK Popular chart length")
    return ids


async def refresh_popular_reference() -> int:
    async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "BedrockVault/1.0"}) as client:
        page = await client.get(CHUNK_POPULAR_URL)
        page.raise_for_status()
        ids = parse_popular_ids(page.text)
    with get_conn() as db:
        db.execute("DELETE FROM chunk_popular")
        db.executemany("INSERT INTO chunk_popular VALUES (?, ?)", ((item, rank) for rank, item in enumerate(ids, 1)))
        db.execute(
            """INSERT INTO settings VALUES ('chunk_popular_synced_at', ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (utc_now_iso(),),
        )
    return len(ids)


def get_missing_popular_ids() -> list[str]:
    with get_conn() as db:
        return [
            row[0]
            for row in db.execute(
                """
                SELECT reference.item_id
                FROM chunk_popular reference
                LEFT JOIN items ON items.id = reference.item_id
                WHERE items.id IS NULL
                ORDER BY reference.position
                """
            )
        ]


async def monitor_popular_reference():
    while True:
        try:
            size = await refresh_popular_reference()
            logging.getLogger(__name__).info("CHUNK Popular snapshot: %s products", size)
        except (httpx.HTTPError, ValueError) as exc:
            logging.getLogger(__name__).warning("CHUNK Popular unavailable: %s", type(exc).__name__)
        await asyncio.sleep(CHECK_INTERVAL)
