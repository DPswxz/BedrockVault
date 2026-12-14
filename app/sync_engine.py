import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Dict, List

import httpx

from .config import SYNC_MAX_PAGES
from .db import (
    catalog_items_needing_media,
    get_conn,
    get_setting,
    replace_owned_items,
    set_setting,
    update_item_media,
    utc_now_iso,
)
from .playfab_client import MicrosoftPlayFabClient, PlayFabAuthError, extract_media_from_raw, parse_catalog_item
from .popular_reference import get_missing_popular_ids
from .sessions import get_account, update_account


MARKETPLACE_FILTER = "contentType eq 'MarketplaceDurableCatalog_V1.2'"
ADDON_FILTER = MARKETPLACE_FILTER + " and tags/any(t:t eq 'addon' or t eq 'tag.add_on')"
CATALOG_WATERMARK = "catalog_changes_checked_through"
NETWORK_SYNC_ERROR = "上游网络请求失败"


def _is_token_expired(expires_at: str) -> bool:
    if not expires_at:
        return True
    try:
        clean = expires_at.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt <= datetime.now(timezone.utc) + timedelta(minutes=10)
    except Exception:
        return True


def upsert_item_and_diff(conn, parsed: Dict[str, Any], now: str) -> Dict[str, int]:
    """Update catalog metadata and record changes to content or pricing."""
    stats = {"new": 0, "updated": 0, "price_changed": 0}
    existing = conn.execute("SELECT * FROM items WHERE id = ?", (parsed["id"],)).fetchone()

    tags_json = json.dumps(parsed["tags"], ensure_ascii=False)
    is_on_sale_int = 1 if parsed["is_on_sale"] else 0
    changelog = (parsed.get("public_changelog") or "").strip()

    if not existing:
        conn.execute(
            """
            INSERT INTO items (
                id, title, description, creator_name, content_type, category, tags_json,
                thumbnail_url, current_price, original_price, discount_percent, is_on_sale,
                lowest_price, rating_average, rating_count, creation_date, last_modified_date,
                etag, content_hash, version_label, public_changelog, raw_json, first_seen_at, last_synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                parsed["id"],
                parsed["title"],
                parsed["description"],
                parsed["creator_name"],
                parsed["content_type"],
                parsed["category"],
                tags_json,
                parsed["thumbnail_url"],
                parsed["current_price"],
                parsed["original_price"],
                parsed["discount_percent"],
                is_on_sale_int,
                parsed["current_price"],
                parsed["rating_average"],
                parsed["rating_count"],
                parsed["creation_date"],
                parsed["last_modified_date"],
                parsed["etag"],
                parsed["content_hash"],
                parsed["version_label"],
                changelog,
                parsed["raw_json"],
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO price_history (item_id, price, original_price, discount_percent, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                parsed["id"],
                parsed["current_price"],
                parsed["original_price"],
                parsed["discount_percent"],
                now,
            ),
        )
        if changelog:
            conn.execute(
                """
                INSERT INTO update_logs (
                    item_id, item_title, change_type, summary, old_value, new_value,
                    item_modified_date, detected_at
                ) VALUES (?, ?, 'content_update', ?, '', ?, ?, ?)
                """,
                (
                    parsed["id"], parsed["title"], changelog,
                    f"v{parsed['version_label']}" if parsed["version_label"] else "",
                    parsed["last_modified_date"], now,
                ),
            )
        stats["new"] = 1
        return stats

    old = dict(existing)
    changes: List[Dict[str, str]] = []

    # 1. Detect price / discount changes
    old_price = int(old["current_price"] or 0)
    new_price = int(parsed["current_price"] or 0)
    old_disc = int(old["discount_percent"] or 0)
    new_disc = int(parsed["discount_percent"] or 0)

    if old_price != new_price or old_disc != new_disc:
        stats["price_changed"] = 1
        conn.execute(
            """
            INSERT INTO price_history (item_id, price, original_price, discount_percent, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                parsed["id"],
                new_price,
                parsed["original_price"],
                new_disc,
                now,
            ),
        )
        if new_price < old_price and new_disc > 0:
            summary = f"开启打折 -{new_disc}%：{old_price} → {new_price} Minecoins"
            change_type = "discount_start"
        elif new_price < old_price:
            summary = f"价格下调：{old_price} → {new_price} Minecoins"
            change_type = "price_drop"
        elif old_disc > 0 and new_disc == 0:
            summary = f"折扣结束，恢复原价：{old_price} → {new_price} Minecoins"
            change_type = "discount_end"
        else:
            summary = f"价格上调：{old_price} → {new_price} Minecoins"
            change_type = "price_up"
        changes.append(
            {
                "change_type": change_type,
                "summary": summary,
                "old_value": f"{old_price} MC (-{old_disc}%)",
                "new_value": f"{new_price} MC (-{new_disc}%)",
            }
        )

    old_hash = old["content_hash"] or ""
    new_hash = parsed["content_hash"] or ""
    old_ver = old["version_label"] or ""
    new_ver = parsed["version_label"] or ""
    previous_changelog = old["public_changelog"] or ""
    old_revision = f"hash:{old_hash} ver:{old_ver}"
    new_revision = f"hash:{new_hash} ver:{new_ver}"

    if old_hash and new_hash and old_hash != new_hash:
        changes.append(
            {
                "change_type": "content_update",
                "summary": changelog if changelog != previous_changelog else "",
                "old_value": old_revision,
                "new_value": new_revision,
            }
        )
    elif old_revision == new_revision:
        if changelog and changelog != previous_changelog:
            # Authors sometimes publish a changelog after the content goes live.
            conn.execute(
                """
                UPDATE update_logs SET summary = ? WHERE id = (
                    SELECT id FROM update_logs
                    WHERE item_id = ? AND change_type = 'content_update' AND new_value = ?
                    ORDER BY id DESC LIMIT 1
                ) AND summary = ''
                """,
                (changelog, parsed["id"], new_revision),
            )
        changelog = changelog or previous_changelog

    lowest_price = min(int(old["lowest_price"] or new_price), new_price) if new_price > 0 else int(old["lowest_price"] or 0)

    raw_json = parsed["raw_json"]
    # SearchItems can omit fields already fetched by GetItems.
    if old["last_modified_date"] == parsed["last_modified_date"]:
        raw = json.loads(raw_json)
        try:
            previous_raw = json.loads(old["raw_json"] or "{}")
        except ValueError:
            previous_raw = {}
        if not isinstance(previous_raw, dict):
            previous_raw = {}
        previous_titles = previous_raw.get("Title")
        current_titles = raw.get("Title")
        if isinstance(previous_titles, dict) and isinstance(current_titles, dict):
            raw["Title"] = previous_titles | current_titles
        for field in ("StartDate", "Contents"):
            if not raw.get(field) and previous_raw.get(field):
                raw[field] = previous_raw[field]
        raw_json = json.dumps(raw, ensure_ascii=False)

    conn.execute(
        """
        UPDATE items SET
            title = ?, description = ?, creator_name = ?, content_type = ?, category = ?,
            tags_json = ?, thumbnail_url = ?, current_price = ?, original_price = ?,
            discount_percent = ?, is_on_sale = ?, lowest_price = ?, rating_average = ?,
            rating_count = ?, creation_date = ?, last_modified_date = ?, etag = ?,
            content_hash = ?, version_label = ?, public_changelog = ?, raw_json = ?, last_synced_at = ?
        WHERE id = ?
        """,
        (
            parsed["title"],
            parsed["description"],
            parsed["creator_name"],
            parsed["content_type"],
            parsed["category"],
            tags_json,
            parsed["thumbnail_url"],
            new_price,
            parsed["original_price"],
            new_disc,
            is_on_sale_int,
            lowest_price,
            parsed["rating_average"],
            parsed["rating_count"],
            parsed["creation_date"],
            parsed["last_modified_date"],
            parsed["etag"],
            parsed["content_hash"],
            parsed["version_label"],
            changelog,
            raw_json,
            now,
            parsed["id"],
        ),
    )

    for ch in changes:
        stats["updated"] += 1
        conn.execute(
            """
            INSERT INTO update_logs (
                item_id, item_title, change_type, summary, old_value, new_value,
                item_modified_date, detected_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                parsed["id"],
                parsed["title"],
                ch["change_type"],
                ch["summary"],
                ch["old_value"],
                ch["new_value"],
                parsed["last_modified_date"],
                now,
            ),
        )

    return stats


class SyncService:
    def __init__(self):
        self.client = MicrosoftPlayFabClient()
        self._lock = asyncio.Lock()
        self.is_syncing = False

    async def iter_catalog_pages(
        self, master_token: str, filter_expr: str, order_by: str, max_pages: int | None = None,
    ) -> AsyncIterator[List[Dict[str, Any]]]:
        continuation = None
        seen_tokens = set()
        page = 0
        while max_pages is None or page < max_pages:
            items, continuation = await self.client.search_catalog_items(
                master_token, count=50, continuation_token=continuation,
                order_by=order_by, filter_expr=filter_expr, select="startDate",
            )
            if items:
                yield items
            if not continuation:
                return
            if not items or continuation in seen_tokens:
                raise PlayFabAuthError("市场目录分页未能继续。")
            seen_tokens.add(continuation)
            page += 1
            await asyncio.sleep(0.25)

    async def iter_catalog_changes(
        self, master_token: str, through: str,
    ) -> AsyncIterator[List[Dict[str, Any]]]:
        cutoff = datetime.fromisoformat(through)
        previous = get_setting(CATALOG_WATERMARK)
        start = datetime.fromisoformat(previous) - timedelta(hours=1) if previous else cutoff - timedelta(days=3)
        while start < cutoff:
            end = min(start + timedelta(days=7), cutoff)
            lower = start.strftime("%Y-%m-%dT%H:%M:%SZ")
            upper = end.strftime("%Y-%m-%dT%H:%M:%SZ")
            for field in ("lastModifiedDate", "startDate"):
                filter_expr = f"{MARKETPLACE_FILTER} and {field} ge {lower} and {field} lt {upper}"
                async for items in self.iter_catalog_pages(master_token, filter_expr, f"{field} asc"):
                    yield items
            start = end

    async def iter_catalog_scan(
        self, master_token: str, through: str, max_pages: int,
    ) -> AsyncIterator[List[Dict[str, Any]]]:
        async for items in self.iter_catalog_changes(master_token, through):
            yield items

        # Refresh ratings for top products and preserve the requested recent scan depth.
        sample_queries = [
            (MARKETPLACE_FILTER, "rating/totalcount desc", 3),
            (ADDON_FILTER, "rating/totalcount desc", 3),
            (MARKETPLACE_FILTER, "lastModifiedDate desc", max_pages),
            (ADDON_FILTER, "lastModifiedDate desc", max(3, max_pages // 2)),
        ]
        for filt, order_by, pages_limit in sample_queries:
            async for items in self.iter_catalog_pages(master_token, filt, order_by, pages_limit):
                yield items

    async def import_popular_products(self, master_token: str) -> int:
        missing = set(get_missing_popular_ids())
        if not missing:
            return 0
        raw_items = await self.client.get_items_by_ids(master_token, sorted(missing))
        now = utc_now_iso()
        with get_conn() as conn:
            return sum(
                upsert_item_and_diff(conn, parse_catalog_item(raw), now)["new"]
                for raw in raw_items
                if raw.get("Id") in missing and raw.get("ContentType") == "MarketplaceDurableCatalog_V1.2"
            )

    async def refresh_catalog_media(self, master_token: str) -> int:
        pending = catalog_items_needing_media()
        updated = 0
        for start in range(0, len(pending), 50):
            batch = dict(pending[start:start + 50])
            try:
                raw_items = await self.client.get_items_by_ids(master_token, list(batch))
            except Exception as exc:
                logging.getLogger(__name__).warning("Catalog media fetch interrupted: %s", type(exc).__name__)
                break
            for raw in raw_items:
                item_id = raw.get("Id")
                if item_id not in batch:
                    continue
                thumbnail, screenshots, panorama = extract_media_from_raw(raw)
                updated += update_item_media(
                    item_id, screenshots, panorama, thumbnail, json.dumps(raw, ensure_ascii=False),
                    catalog_revision=batch[item_id],
                )
        return updated

    async def ensure_valid_account(self, session_id: str) -> Dict[str, Any]:
        acc = get_account(session_id)
        if not acc or not acc.get("entity_token"):
            raise PlayFabAuthError("尚未登录微软账号，请先在右上角点击「登录微软账号」授权后同步真实市场与个人库。")

        if _is_token_expired(acc.get("entity_token_expires_at", "")):
            refresh = acc.get("ms_refresh_token", "")
            if not refresh:
                raise PlayFabAuthError("微软登录会话已过期，请重新登录微软账号。")
            tok = await self.client.refresh_ms_token(refresh)
            refreshed = await self.client.exchange_ms_to_playfab(
                tok["access_token"], tok.get("refresh_token") or refresh
            )
            if refreshed["playfab_id"] != acc["playfab_id"] or not update_account(session_id, refreshed):
                raise PlayFabAuthError("微软登录会话已过期，请重新登录微软账号。")
            return refreshed
        return acc

    def _clear_demo_if_needed(self) -> None:
        if get_setting("demo_seeded") == "1":
            with get_conn() as conn:
                conn.execute("DELETE FROM update_logs")
                conn.execute("DELETE FROM price_history")
                conn.execute("DELETE FROM items")
            set_setting("demo_seeded", "0")

    async def sync_owned_inventory(self, master_token: str, account_key: str, now: str) -> Dict[str, int]:
        stats = {"scanned": 0, "new_items": 0, "updates_detected": 0, "price_changes": 0}
        raw_owned_shells = await self.client.get_owned_inventory(
            master_token, account_key
        )
        shell_ids = [o["shell_id"] for o in raw_owned_shells if o.get("shell_id")]

        resolved_owned_records: List[Dict[str, Any]] = []
        if shell_ids:
            shell_items = await self.client.get_items_by_ids(master_token, shell_ids, strict=True)
            marketplace_fids: List[str] = []
            for sh in shell_items:
                if sh.get("ContentType") == "shell_MarketplaceDurableCatalog_V1.2":
                    fid = sh.get("FriendlyId")
                    if not fid:
                        for alt in sh.get("AlternateIds") or []:
                            if alt.get("Type") == "FriendlyId" and alt.get("Value"):
                                fid = alt["Value"]
                                break
                    if fid:
                        marketplace_fids.append(str(fid))

            real_owned_items = await self.client.resolve_marketplace_items_by_friendly_ids(
                master_token, marketplace_fids
            )
            with get_conn() as conn:
                for raw in real_owned_items:
                    parsed = parse_catalog_item(raw)
                    res = upsert_item_and_diff(conn, parsed, now)
                    stats["scanned"] += 1
                    stats["new_items"] += res["new"]
                    stats["updates_detected"] += res["updated"]
                    stats["price_changes"] += res["price_changed"]
                    resolved_owned_records.append(
                        {
                            "item_id": parsed["id"],
                            "display_type": parsed["category"],
                        }
                    )

        stats["owned_count"] = replace_owned_items(account_key, resolved_owned_records)
        stats["shell_count"] = len(shell_ids)
        return stats

    async def refresh_owned_library(self, session_id: str) -> None:
        async with self._lock:
            account = await self.ensure_valid_account(session_id)
            account_key = account["playfab_id"]
            master_token = await self.client.get_master_entity_token(account["entity_token"], account_key)
            await self.sync_owned_inventory(master_token, account_key, utc_now_iso())

    async def run_full_sync(self, session_id: str, max_pages: int = SYNC_MAX_PAGES, run_type: str = "manual") -> Dict[str, Any]:
        async with self._lock:
            account = get_account(session_id)
            if not account:
                return {"status": "error", "message": "微软登录会话已过期"}
            started_at = utc_now_iso()
            with get_conn() as conn:
                cur = conn.execute(
                    "INSERT INTO sync_runs (run_type, status, started_at, account_key) VALUES (?, 'running', ?, ?)",
                    (run_type, started_at, account["playfab_id"]),
                )
                run_id = cur.lastrowid
            self.is_syncing = True

            scanned = 0
            new_items = 0
            updates_detected = 0
            price_changes = 0
            owned_count = 0

            try:
                acc = await self.ensure_valid_account(session_id)
                self._clear_demo_if_needed()

                # Remove any non-Marketplace config entries from older runs
                with get_conn() as conn:
                    conn.execute("DELETE FROM items WHERE content_type != 'MarketplaceDurableCatalog_V1.2'")

                master_token = await self.client.get_master_entity_token(
                    acc["entity_token"], acc["playfab_id"]
                )
                now = utc_now_iso()

                inventory = await self.sync_owned_inventory(master_token, acc["playfab_id"], now)
                scanned += inventory["scanned"]
                new_items += inventory["new_items"]
                updates_detected += inventory["updates_detected"]
                price_changes += inventory["price_changes"]
                owned_count = inventory["owned_count"]

                catalog_seen = set()
                async for raw_items in self.iter_catalog_scan(master_token, started_at, max_pages):
                    with get_conn() as conn:
                        for raw in raw_items:
                            if raw["Id"] in catalog_seen:
                                continue
                            res = upsert_item_and_diff(conn, parse_catalog_item(raw), now)
                            catalog_seen.add(raw["Id"])
                            scanned += 1
                            new_items += res["new"]
                            updates_detected += res["updated"]
                            price_changes += res["price_changed"]
                set_setting(CATALOG_WATERMARK, started_at)

                try:
                    new_items += await self.import_popular_products(master_token)
                except Exception as exc:
                    logging.getLogger(__name__).warning("CHUNK Popular catalog enrichment failed: %s", type(exc).__name__)
                media_count = await self.refresh_catalog_media(master_token)
                msg = f"同步完成：扫描 {scanned} 条真实市场目录，新增 {new_items}，更新记录 {updates_detected}，价格变动 {price_changes}，补充 {media_count} 项预览资料，已关联个人已购商品 {owned_count} 项（含 {inventory['shell_count']} 条账号权益）。"
                with get_conn() as conn:
                    conn.execute(
                        """
                        UPDATE sync_runs SET
                            status = 'success', items_scanned = ?, new_items = ?,
                            updates_detected = ?, price_changes = ?, message = ?, finished_at = ?
                        WHERE id = ?
                        """,
                        (scanned, new_items, updates_detected, price_changes, msg, utc_now_iso(), run_id),
                    )
                return {
                    "status": "success",
                    "items_scanned": scanned,
                    "new_items": new_items,
                    "updates_detected": updates_detected,
                    "price_changes": price_changes,
                    "owned_count": owned_count,
                    "message": msg,
                }
            except Exception as e:
                err_msg = str(e)
                if isinstance(e, httpx.TransportError):
                    err_msg = f"{NETWORK_SYNC_ERROR} ({type(e).__name__}): {err_msg}"
                with get_conn() as conn:
                    conn.execute(
                        "UPDATE sync_runs SET status = 'error', message = ?, finished_at = ? WHERE id = ?",
                        (err_msg, utc_now_iso(), run_id),
                    )
                return {"status": "error", "message": err_msg}
            finally:
                self.is_syncing = False


def seed_demo_data_if_empty() -> None:
    """Seed realistic sample Marketplace data on first launch so the UI is immediately browsable before MS login."""
    with get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        if count > 0:
            return

    now_dt = datetime.now(timezone.utc)
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    d = lambda days: (now_dt - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    demo_items = [
        {
            "id": "demo-addon-actions-stuff",
            "title": "Actions & Stuff 1.4",
            "description": "全面增强基岩版动画、第一人称物品动作、生物表情与粒子效果的热门资源与行为包组合，持续高频更新。",
            "creator_name": "Oreville Studios",
            "content_type": "Marketplace",
            "category": "Add-On",
            "tags": ["addon", "animation", "featured", "1.21"],
            "thumbnail_url": "",
            "current_price": 1340,
            "original_price": 1690,
            "discount_percent": 21,
            "is_on_sale": True,
            "lowest_price": 1340,
            "rating_average": 4.9,
            "rating_count": 48210,
            "creation_date": d(220),
            "last_modified_date": d(1),
            "version_label": "1.4.2",
            "content_hash": "a1b2c3d4e5f60001",
        },
        {
            "id": "demo-addon-better-on-bedrock",
            "title": "Better on Bedrock Add-On",
            "description": "为生存模式新增 Boss、任务系统、全新生态群系、自定义锻造与探索结构的大型拓展 Add-On。",
            "creator_name": "Poggy",
            "content_type": "Marketplace",
            "category": "Add-On",
            "tags": ["addon", "survival", "bosses", "biomes"],
            "thumbnail_url": "",
            "current_price": 990,
            "original_price": 1340,
            "discount_percent": 26,
            "is_on_sale": True,
            "lowest_price": 990,
            "rating_average": 4.8,
            "rating_count": 31540,
            "creation_date": d(180),
            "last_modified_date": d(2),
            "version_label": "1.1.8",
            "content_hash": "a1b2c3d4e5f60002",
        },
        {
            "id": "demo-addon-realismcraft",
            "title": "RealismCraft 2.0",
            "description": "动态天气、真实光影氛围、自然音效与翻新世界生成，打造沉浸式基岩版生存体验。",
            "creator_name": "Spark Universe",
            "content_type": "Marketplace",
            "category": "Add-On",
            "tags": ["addon", "realism", "vfx", "world"],
            "thumbnail_url": "",
            "current_price": 1690,
            "original_price": 1690,
            "discount_percent": 0,
            "is_on_sale": False,
            "lowest_price": 1170,
            "rating_average": 4.7,
            "rating_count": 62100,
            "creation_date": d(310),
            "last_modified_date": d(4),
            "version_label": "2.0.5",
            "content_hash": "a1b2c3d4e5f60003",
        },
        {
            "id": "demo-addon-tinkers-construct",
            "title": "Tinkers' Construct Add-On",
            "description": "经典匠魂模组官方基岩版 Add-On：冶炼炉、合金浇筑、模块化工具与武器升级。",
            "creator_name": "FTB",
            "content_type": "Marketplace",
            "category": "Add-On",
            "tags": ["addon", "tools", "smeltery", "crafting"],
            "thumbnail_url": "",
            "current_price": 660,
            "original_price": 990,
            "discount_percent": 33,
            "is_on_sale": True,
            "lowest_price": 660,
            "rating_average": 4.6,
            "rating_count": 29800,
            "creation_date": d(390),
            "last_modified_date": d(3),
            "version_label": "1.6.1",
            "content_hash": "a1b2c3d4e5f60004",
        },
        {
            "id": "demo-addon-furniture-life",
            "title": "Another Furniture Add-On",
            "description": "超过 250 种可交互现代与木质家具、灯具与室内装饰，兼容任意现有生存存档。",
            "creator_name": "Starfish Studios",
            "content_type": "Marketplace",
            "category": "Add-On",
            "tags": ["addon", "furniture", "decoration"],
            "thumbnail_url": "",
            "current_price": 310,
            "original_price": 660,
            "discount_percent": 53,
            "is_on_sale": True,
            "lowest_price": 310,
            "rating_average": 4.5,
            "rating_count": 18420,
            "creation_date": d(260),
            "last_modified_date": d(6),
            "version_label": "1.3.0",
            "content_hash": "a1b2c3d4e5f60005",
        },
        {
            "id": "demo-addon-naturalist",
            "title": "Naturalist 2.0 Add-On",
            "description": "为世界增添 100+ 真实野生动物、独特生态行为与驯养机制，支持多人联机。",
            "creator_name": "Starfish Studios",
            "content_type": "Marketplace",
            "category": "Add-On",
            "tags": ["addon", "animals", "wildlife", "survival"],
            "thumbnail_url": "",
            "current_price": 990,
            "original_price": 1340,
            "discount_percent": 26,
            "is_on_sale": True,
            "lowest_price": 830,
            "rating_average": 4.8,
            "rating_count": 41200,
            "creation_date": d(410),
            "last_modified_date": d(5),
            "version_label": "2.1.3",
            "content_hash": "a1b2c3d4e5f60006",
        },
        {
            "id": "demo-world-skyblock-infinite",
            "title": "Ultimate Skyblock Expanded",
            "description": "包含 24 座主题空岛、自定义商店经济与自动化刷石系统的进阶空岛生存地图。",
            "creator_name": "Cubecraft Games",
            "content_type": "Marketplace",
            "category": "World",
            "tags": ["world", "skyblock", "multiplayer"],
            "thumbnail_url": "",
            "current_price": 490,
            "original_price": 830,
            "discount_percent": 41,
            "is_on_sale": True,
            "lowest_price": 490,
            "rating_average": 4.7,
            "rating_count": 15900,
            "creation_date": d(150),
            "last_modified_date": d(8),
            "version_label": "1.2.0",
            "content_hash": "a1b2c3d4e5f60007",
        },
        {
            "id": "demo-texture-faithless",
            "title": "Faithful 64x HD Textures",
            "description": "保留原版美术风格的高清 64x 材质包，已适配 1.21 新方块与铜质结构。",
            "creator_name": "Vattic Studio",
            "content_type": "Marketplace",
            "category": "Texture Pack",
            "tags": ["texture", "hd", "64x", "vanilla"],
            "thumbnail_url": "",
            "current_price": 830,
            "original_price": 830,
            "discount_percent": 0,
            "is_on_sale": False,
            "lowest_price": 490,
            "rating_average": 4.8,
            "rating_count": 53200,
            "creation_date": d(500),
            "last_modified_date": d(7),
            "version_label": "1.21.50",
            "content_hash": "a1b2c3d4e5f60008",
        },
    ]

    with get_conn() as conn:
        for it in demo_items:
            conn.execute(
                """
                INSERT INTO items (
                    id, title, description, creator_name, content_type, category, tags_json,
                    thumbnail_url, current_price, original_price, discount_percent, is_on_sale,
                    lowest_price, rating_average, rating_count, creation_date, last_modified_date,
                    etag, content_hash, version_label, raw_json, first_seen_at, last_synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, '{}', ?, ?)
                """,
                (
                    it["id"],
                    it["title"],
                    it["description"],
                    it["creator_name"],
                    it["content_type"],
                    it["category"],
                    json.dumps(it["tags"], ensure_ascii=False),
                    it["thumbnail_url"],
                    it["current_price"],
                    it["original_price"],
                    it["discount_percent"],
                    1 if it["is_on_sale"] else 0,
                    it["lowest_price"],
                    it["rating_average"],
                    it["rating_count"],
                    it["creation_date"],
                    it["last_modified_date"],
                    it["content_hash"],
                    it["version_label"],
                    d(60),
                    now,
                ),
            )
            # Sample historical price points
            conn.execute(
                "INSERT INTO price_history (item_id, price, original_price, discount_percent, recorded_at) VALUES (?, ?, ?, 0, ?)",
                (it["id"], it["original_price"], it["original_price"], d(45)),
            )
            conn.execute(
                "INSERT INTO price_history (item_id, price, original_price, discount_percent, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (it["id"], it["lowest_price"], it["original_price"], it["discount_percent"], d(20)),
            )
            conn.execute(
                "INSERT INTO price_history (item_id, price, original_price, discount_percent, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (it["id"], it["current_price"], it["original_price"], it["discount_percent"], d(1)),
            )

        # Sample update changelog entries
        sample_updates = [
            (
                "demo-addon-actions-stuff",
                "Actions & Stuff 1.4",
                "content_update",
                "模组资源包已更新（版本 1.4.1 → 1.4.2），修复新生物动作并优化粒子表现",
                "ver:1.4.1",
                "ver:1.4.2",
                d(1),
                d(1),
            ),
            (
                "demo-addon-actions-stuff",
                "Actions & Stuff 1.4",
                "discount_start",
                "开启打折 -21%：1690 → 1340 Minecoins（追平史低）",
                "1690 MC (-0%)",
                "1340 MC (-21%)",
                d(1),
                d(1),
            ),
            (
                "demo-addon-better-on-bedrock",
                "Better on Bedrock Add-On",
                "content_update",
                "模组资源包已更新（版本 1.1.7 → 1.1.8），兼容最新基岩版脚本 API",
                "ver:1.1.7",
                "ver:1.1.8",
                d(2),
                d(2),
            ),
            (
                "demo-addon-tinkers-construct",
                "Tinkers' Construct Add-On",
                "discount_start",
                "开启打折 -33%：990 → 660 Minecoins",
                "990 MC (-0%)",
                "660 MC (-33%)",
                d(3),
                d(3),
            ),
            (
                "demo-addon-furniture-life",
                "Another Furniture Add-On",
                "discount_start",
                "开启打折 -53%：660 → 310 Minecoins（历史最低价）",
                "660 MC (-0%)",
                "310 MC (-53%)",
                d(4),
                d(4),
            ),
            (
                "demo-addon-naturalist",
                "Naturalist 2.0 Add-On",
                "content_update",
                "模组资源包已更新（版本 2.1.2 → 2.1.3），修复动物生成权重异常",
                "ver:2.1.2",
                "ver:2.1.3",
                d(5),
                d(5),
            ),
        ]
        for u in sample_updates:
            conn.execute(
                """
                INSERT INTO update_logs (
                    item_id, item_title, change_type, summary, old_value, new_value,
                    item_modified_date, detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                u,
            )

        conn.execute(
            """
            INSERT INTO sync_runs (run_type, status, items_scanned, new_items, updates_detected, price_changes, message, started_at, finished_at)
            VALUES ('demo_seed', 'success', ?, ?, ?, 4, '已加载示例预览数据。登录微软账号后点击「立即同步」将切换为你的真实基岩版市场与 Add-on 数据。', ?, ?)
            """,
            (len(demo_items), len(demo_items), len(sample_updates), now, now),
        )
    set_setting("demo_seeded", "1")
