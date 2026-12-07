import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .config import SYNC_MAX_PAGES
from .db import (
    get_conn,
    get_ms_account,
    get_setting,
    replace_owned_items,
    save_ms_account,
    set_setting,
    utc_now_iso,
)
from .playfab_client import MicrosoftPlayFabClient, PlayFabAuthError, parse_catalog_item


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
    """Insert or update a catalog item, recording price_history and update_logs on any change."""
    stats = {"new": 0, "updated": 0, "price_changed": 0}
    existing = conn.execute("SELECT * FROM items WHERE id = ?", (parsed["id"],)).fetchone()

    tags_json = json.dumps(parsed["tags"], ensure_ascii=False)
    is_on_sale_int = 1 if parsed["is_on_sale"] else 0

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
                parsed.get("public_changelog", ""),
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

    # 2. Detect content / version / LastModifiedDate updates
    old_hash = old["content_hash"] or ""
    new_hash = parsed["content_hash"] or ""
    old_ver = old["version_label"] or ""
    new_ver = parsed["version_label"] or ""
    old_mod = old["last_modified_date"] or ""
    new_mod = parsed["last_modified_date"] or ""

    if old_hash and new_hash and old_hash != new_hash:
        ver_note = f"（版本 {old_ver or '未知'} → {new_ver or '新版'}）" if (old_ver != new_ver) else ""
        changes.append(
            {
                "change_type": "content_update",
                "summary": f"模组资源包已更新{ver_note}",
                "old_value": f"hash:{old_hash} ver:{old_ver}",
                "new_value": f"hash:{new_hash} ver:{new_ver}",
            }
        )
    elif old_mod and new_mod and old_mod != new_mod:
        changes.append(
            {
                "change_type": "metadata_update",
                "summary": f"市场条目元数据更新（修改时间变更）",
                "old_value": old_mod,
                "new_value": new_mod,
            }
        )

    # 3. Detect title or description update
    if (old["title"] or "") != parsed["title"]:
        changes.append(
            {
                "change_type": "metadata_update",
                "summary": f"标题变更：{old['title']} → {parsed['title']}",
                "old_value": old["title"] or "",
                "new_value": parsed["title"],
            }
        )
    elif (old["description"] or "") != parsed["description"] and not any(
        c["change_type"] == "content_update" for c in changes
    ):
        changes.append(
            {
                "change_type": "metadata_update",
                "summary": "商品简介说明已更新",
                "old_value": (old["description"] or "")[:140],
                "new_value": parsed["description"][:140],
            }
        )

    lowest_price = min(int(old["lowest_price"] or new_price), new_price) if new_price > 0 else int(old["lowest_price"] or 0)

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
            parsed.get("public_changelog", ""),
            parsed["raw_json"],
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

    async def ensure_valid_account(self) -> Dict[str, Any]:
        acc = get_ms_account()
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
            save_ms_account(refreshed)
            return refreshed
        return acc

    def _clear_demo_if_needed(self) -> None:
        if get_setting("demo_seeded") == "1":
            with get_conn() as conn:
                conn.execute("DELETE FROM update_logs")
                conn.execute("DELETE FROM price_history")
                conn.execute("DELETE FROM owned_items")
                conn.execute("DELETE FROM items")
            set_setting("demo_seeded", "0")

    async def run_full_sync(self, max_pages: int = SYNC_MAX_PAGES, run_type: str = "manual") -> Dict[str, Any]:
        if self._lock.locked():
            return {"status": "already_running", "message": "已有采集任务正在运行中"}

        async with self._lock:
            self.is_syncing = True
            started_at = utc_now_iso()
            with get_conn() as conn:
                cur = conn.execute(
                    "INSERT INTO sync_runs (run_type, status, started_at) VALUES (?, 'running', ?)",
                    (run_type, started_at),
                )
                run_id = cur.lastrowid

            scanned = 0
            new_items = 0
            updates_detected = 0
            price_changes = 0
            owned_count = 0

            try:
                acc = await self.ensure_valid_account()
                self._clear_demo_if_needed()

                # Remove any non-Marketplace config entries from older runs
                with get_conn() as conn:
                    conn.execute("DELETE FROM items WHERE content_type != 'MarketplaceDurableCatalog_V1.2'")

                master_token = await self.client.get_master_entity_token(
                    acc["entity_token"], acc["playfab_id"]
                )
                now = utc_now_iso()

                # 1. Sync user's owned inventory from master_player_account
                raw_owned_shells = await self.client.get_owned_inventory(
                    master_token, acc["playfab_id"]
                )
                shell_ids = [o["shell_id"] for o in raw_owned_shells if o.get("shell_id")]

                resolved_owned_records: List[Dict[str, Any]] = []
                if shell_ids:
                    shell_items = await self.client.get_items_by_ids(master_token, shell_ids)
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
                            scanned += 1
                            new_items += res["new"]
                            updates_detected += res["updated"]
                            price_changes += res["price_changed"]
                            if parsed.get("public_changelog") and res["new"] == 1:
                                conn.execute(
                                    """
                                    INSERT INTO update_logs (
                                        item_id, item_title, change_type, summary, old_value, new_value,
                                        item_modified_date, detected_at
                                    ) VALUES (?, ?, 'content_update', ?, '', ?, ?, ?)
                                    """,
                                    (
                                        parsed["id"],
                                        parsed["title"],
                                        parsed["public_changelog"][:260],
                                        f"v{parsed['version_label']}" if parsed["version_label"] else "",
                                        parsed["last_modified_date"],
                                        parsed["last_modified_date"] or now,
                                    ),
                                )
                            resolved_owned_records.append(
                                {
                                    "item_id": parsed["id"],
                                    "stack_id": "default",
                                    "amount": 1,
                                    "acquired_at": "",
                                    "display_title": parsed["title"],
                                    "display_type": parsed["category"],
                                }
                            )

                owned_count = replace_owned_items(resolved_owned_records)

                # 2. Crawl recent MarketplaceDurableCatalog_V1.2 pages + Top Bestsellers (All & Add-Ons)
                crawl_queries = [
                    ("contentType eq 'MarketplaceDurableCatalog_V1.2'", "rating/totalcount desc", 3),
                    ("contentType eq 'MarketplaceDurableCatalog_V1.2' and tags/any(t:t eq 'addon')", "rating/totalcount desc", 3),
                    ("contentType eq 'MarketplaceDurableCatalog_V1.2'", "lastModifiedDate desc", max_pages),
                    ("contentType eq 'MarketplaceDurableCatalog_V1.2' and tags/any(t:t eq 'addon')", "lastModifiedDate desc", max(3, max_pages // 2)),
                ]
                for filt, order_by, pages_limit in crawl_queries:
                    continuation: Optional[str] = None
                    for _ in range(pages_limit):
                        raw_items, continuation = await self.client.search_catalog_items(
                            master_token,
                            count=50,
                            continuation_token=continuation,
                            order_by=order_by,
                            filter_expr=filt,
                        )
                        if not raw_items:
                            break
                        with get_conn() as conn:
                            for raw in raw_items:
                                parsed = parse_catalog_item(raw)
                                res = upsert_item_and_diff(conn, parsed, now)
                                scanned += 1
                                new_items += res["new"]
                                updates_detected += res["updated"]
                                price_changes += res["price_changed"]
                                if parsed.get("public_changelog") and res["new"] == 1:
                                    conn.execute(
                                        """
                                        INSERT INTO update_logs (
                                            item_id, item_title, change_type, summary, old_value, new_value,
                                            item_modified_date, detected_at
                                        ) VALUES (?, ?, 'content_update', ?, '', ?, ?, ?)
                                        """,
                                        (
                                            parsed["id"],
                                            parsed["title"],
                                            parsed["public_changelog"][:260],
                                            f"v{parsed['version_label']}" if parsed["version_label"] else "",
                                            parsed["last_modified_date"],
                                            parsed["last_modified_date"] or now,
                                        ),
                                    )
                        if not continuation:
                            break
                        await asyncio.sleep(0.25)

                msg = f"同步完成：扫描 {scanned} 条真实市场目录，新增 {new_items}，更新记录 {updates_detected}，价格变动 {price_changes}，已关联个人已购商品 {owned_count} 项（含 {len(shell_ids)} 条账号权益）。"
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
            "owned": True,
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
            "owned": True,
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
            "owned": True,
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
            "owned": False,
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
            "owned": False,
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
            "owned": True,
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
            "owned": False,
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
            "owned": True,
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

            if it["owned"]:
                conn.execute(
                    """
                    INSERT INTO owned_items (item_id, stack_id, amount, acquired_at, synced_at, display_title, display_type)
                    VALUES (?, 'default', 1, ?, ?, ?, ?)
                    """,
                    (it["id"], d(35), now, it["title"], it["category"]),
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
