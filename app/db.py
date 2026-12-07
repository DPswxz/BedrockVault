import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .config import DB_PATH


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def get_conn():
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS items (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                creator_name TEXT DEFAULT 'Unknown',
                content_type TEXT DEFAULT 'Marketplace',
                category TEXT DEFAULT 'Other',
                tags_json TEXT DEFAULT '[]',
                thumbnail_url TEXT DEFAULT '',
                current_price INTEGER DEFAULT 0,
                original_price INTEGER DEFAULT 0,
                discount_percent INTEGER DEFAULT 0,
                is_on_sale INTEGER DEFAULT 0,
                lowest_price INTEGER DEFAULT 0,
                rating_average REAL DEFAULT 0,
                rating_count INTEGER DEFAULT 0,
                creation_date TEXT DEFAULT '',
                last_modified_date TEXT DEFAULT '',
                etag TEXT DEFAULT '',
                content_hash TEXT DEFAULT '',
                version_label TEXT DEFAULT '',
                public_changelog TEXT DEFAULT '',
                screenshots_json TEXT DEFAULT '[]',
                panorama_url TEXT DEFAULT '',
                raw_json TEXT DEFAULT '{}',
                first_seen_at TEXT NOT NULL,
                last_synced_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_items_category ON items(category);
            CREATE INDEX IF NOT EXISTS idx_items_sale ON items(is_on_sale, discount_percent DESC);
            CREATE INDEX IF NOT EXISTS idx_items_modified ON items(last_modified_date DESC);
            CREATE INDEX IF NOT EXISTS idx_items_creator ON items(creator_name);

            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id TEXT NOT NULL,
                price INTEGER NOT NULL,
                original_price INTEGER NOT NULL,
                discount_percent INTEGER NOT NULL DEFAULT 0,
                recorded_at TEXT NOT NULL,
                FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_price_history_item ON price_history(item_id, recorded_at DESC);

            CREATE TABLE IF NOT EXISTS update_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id TEXT NOT NULL,
                item_title TEXT NOT NULL,
                change_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                old_value TEXT DEFAULT '',
                new_value TEXT DEFAULT '',
                item_modified_date TEXT DEFAULT '',
                detected_at TEXT NOT NULL,
                FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_update_logs_detected ON update_logs(detected_at DESC);
            CREATE INDEX IF NOT EXISTS idx_update_logs_item ON update_logs(item_id, detected_at DESC);

            CREATE TABLE IF NOT EXISTS ms_accounts (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                gamertag TEXT DEFAULT '',
                xuid TEXT DEFAULT '',
                playfab_id TEXT DEFAULT '',
                entity_id TEXT DEFAULT '',
                entity_type TEXT DEFAULT 'title_player_account',
                ms_access_token TEXT DEFAULT '',
                ms_refresh_token TEXT DEFAULT '',
                entity_token TEXT DEFAULT '',
                entity_token_expires_at TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS owned_items (
                item_id TEXT PRIMARY KEY,
                stack_id TEXT DEFAULT 'default',
                amount INTEGER DEFAULT 1,
                acquired_at TEXT DEFAULT '',
                synced_at TEXT NOT NULL,
                display_title TEXT DEFAULT '',
                display_type TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS sync_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_type TEXT NOT NULL,
                status TEXT NOT NULL,
                items_scanned INTEGER DEFAULT 0,
                new_items INTEGER DEFAULT 0,
                updates_detected INTEGER DEFAULT 0,
                price_changes INTEGER DEFAULT 0,
                message TEXT DEFAULT '',
                started_at TEXT NOT NULL,
                finished_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        # Safe migration for existing DBs
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(items)").fetchall()]
        if "public_changelog" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN public_changelog TEXT DEFAULT ''")
        if "screenshots_json" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN screenshots_json TEXT DEFAULT '[]'")
        if "panorama_url" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN panorama_url TEXT DEFAULT ''")


def get_setting(key: str, default: str = "") -> str:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_ms_account() -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM ms_accounts WHERE id = 1").fetchone()
        return dict(row) if row else None


def save_ms_account(data: Dict[str, Any]) -> None:
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO ms_accounts (
                id, gamertag, xuid, playfab_id, entity_id, entity_type,
                ms_access_token, ms_refresh_token, entity_token, entity_token_expires_at, updated_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                gamertag = excluded.gamertag,
                xuid = excluded.xuid,
                playfab_id = excluded.playfab_id,
                entity_id = excluded.entity_id,
                entity_type = excluded.entity_type,
                ms_access_token = excluded.ms_access_token,
                ms_refresh_token = excluded.ms_refresh_token,
                entity_token = excluded.entity_token,
                entity_token_expires_at = excluded.entity_token_expires_at,
                updated_at = excluded.updated_at
            """,
            (
                data.get("gamertag", ""),
                data.get("xuid", ""),
                data.get("playfab_id", ""),
                data.get("entity_id", ""),
                data.get("entity_type", "title_player_account"),
                data.get("ms_access_token", ""),
                data.get("ms_refresh_token", ""),
                data.get("entity_token", ""),
                data.get("entity_token_expires_at", ""),
                now,
            ),
        )


def delete_ms_account() -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM ms_accounts WHERE id = 1")
        conn.execute("DELETE FROM owned_items")


def replace_owned_items(items: List[Dict[str, Any]]) -> int:
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute("DELETE FROM owned_items")
        for it in items:
            conn.execute(
                """
                INSERT OR REPLACE INTO owned_items (
                    item_id, stack_id, amount, acquired_at, synced_at, display_title, display_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    it["item_id"],
                    it.get("stack_id", "default"),
                    it.get("amount", 1),
                    it.get("acquired_at", ""),
                    now,
                    it.get("display_title", ""),
                    it.get("display_type", ""),
                ),
            )
    return len(items)


def get_dashboard_stats() -> Dict[str, Any]:
    with get_conn() as conn:
        total_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        addon_count = conn.execute("SELECT COUNT(*) FROM items WHERE category = 'Add-On'").fetchone()[0]
        on_sale_count = conn.execute("SELECT COUNT(*) FROM items WHERE is_on_sale = 1").fetchone()[0]
        owned_count = conn.execute("SELECT COUNT(*) FROM owned_items").fetchone()[0]
        owned_addons = conn.execute(
            """
            SELECT COUNT(*) FROM owned_items o
            LEFT JOIN items i ON i.id = o.item_id
            WHERE i.category = 'Add-On' OR LOWER(o.display_type) LIKE '%addon%' OR LOWER(o.display_type) LIKE '%add-on%'
            """
        ).fetchone()[0]
        updates_7d = conn.execute(
            "SELECT COUNT(*) FROM update_logs WHERE detected_at >= datetime('now', '-7 days')"
        ).fetchone()[0]
        owned_updates = conn.execute(
            """
            SELECT COUNT(*) FROM update_logs u
            INNER JOIN owned_items o ON o.item_id = u.item_id
            WHERE u.detected_at >= datetime('now', '-30 days')
            """
        ).fetchone()[0]
        last_run = conn.execute(
            "SELECT * FROM sync_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return {
            "total_items": total_items,
            "addon_count": addon_count,
            "on_sale_count": on_sale_count,
            "owned_count": owned_count,
            "owned_addons": owned_addons,
            "updates_7d": updates_7d,
            "owned_updates_30d": owned_updates,
            "last_sync": dict(last_run) if last_run else None,
        }


def query_items(
    search: str = "",
    category: str = "",
    only_sale: bool = False,
    only_owned: bool = False,
    only_paid: bool = False,
    only_unowned: bool = False,
    price_tier: str = "all",
    min_rating: float = 0.0,
    creator: str = "",
    sort: str = "popular_desc",
    page: int = 1,
    page_size: int = 24,
) -> Dict[str, Any]:
    where = ["1=1"]
    params: List[Any] = []

    if search.strip():
        like = f"%{search.strip()}%"
        where.append("(i.title LIKE ? OR i.creator_name LIKE ? OR i.tags_json LIKE ? OR i.description LIKE ? OR i.id LIKE ?)")
        params.extend([like, like, like, like, like])

    if category and category != "All":
        where.append("i.category = ?")
        params.append(category)

    if only_sale:
        where.append("i.is_on_sale = 1")

    if only_owned:
        where.append("o.item_id IS NOT NULL")

    if only_unowned:
        where.append("o.item_id IS NULL")

    if only_paid or price_tier == "paid":
        where.append("i.current_price > 0")
    elif price_tier == "free":
        where.append("i.current_price = 0")
    elif price_tier == "under_500":
        where.append("i.current_price > 0 AND i.current_price <= 500")
    elif price_tier == "500_1000":
        where.append("i.current_price > 500 AND i.current_price <= 1000")
    elif price_tier == "over_1000":
        where.append("i.current_price > 1000")

    if min_rating > 0:
        where.append("i.rating_average >= ?")
        params.append(min_rating)

    if creator.strip():
        where.append("i.creator_name = ?")
        params.append(creator.strip())

    order_map = {
        "modified_desc": "i.last_modified_date DESC, i.last_synced_at DESC",
        "popular_desc": "i.rating_count DESC, i.rating_average DESC",
        "discount_desc": "i.discount_percent DESC, i.current_price ASC",
        "price_asc": "i.current_price ASC, i.rating_average DESC",
        "price_desc": "i.current_price DESC",
        "rating_desc": "i.rating_average DESC, i.rating_count DESC",
        "newest": "i.creation_date DESC",
    }
    order_sql = order_map.get(sort, order_map["modified_desc"])
    where_sql = " AND ".join(where)
    offset = max(0, (page - 1) * page_size)

    with get_conn() as conn:
        total = conn.execute(
            f"""
            SELECT COUNT(*) FROM items i
            LEFT JOIN owned_items o ON o.item_id = i.id
            WHERE {where_sql}
            """,
            params,
        ).fetchone()[0]

        rows = conn.execute(
            f"""
            SELECT
                i.*,
                CASE WHEN o.item_id IS NOT NULL THEN 1 ELSE 0 END AS is_owned,
                COALESCE(o.acquired_at, '') AS acquired_at,
                (SELECT COUNT(*) FROM update_logs u WHERE u.item_id = i.id) AS update_count
            FROM items i
            LEFT JOIN owned_items o ON o.item_id = i.id
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()

        items = []
        for r in rows:
            d = dict(r)
            d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
            d["screenshots"] = json.loads(d.pop("screenshots_json", "[]") or "[]")
            d.pop("raw_json", None)
            d["is_on_sale"] = bool(d["is_on_sale"])
            d["is_owned"] = bool(d["is_owned"])
            items.append(d)

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": items,
        }


def get_item_detail(item_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT i.*, CASE WHEN o.item_id IS NOT NULL THEN 1 ELSE 0 END AS is_owned,
                   COALESCE(o.acquired_at, '') AS acquired_at
            FROM items i
            LEFT JOIN owned_items o ON o.item_id = i.id
            WHERE i.id = ?
            """,
            (item_id,),
        ).fetchone()
        if not row:
            return None

        item = dict(row)
        raw_obj = {}
        try:
            raw_obj = json.loads(item.get("raw_json") or "{}")
        except Exception:
            raw_obj = {}

        rating_obj = raw_obj.get("Rating") or {}
        total_r = int(rating_obj.get("TotalCount") or item.get("rating_count") or 0)
        breakdown = {}
        for star in (5, 4, 3, 2, 1):
            cnt = int(rating_obj.get(f"Count{star}Star") or 0)
            pct = round((cnt / total_r) * 100) if total_r > 0 else 0
            breakdown[str(star)] = {"count": cnt, "percent": pct}

        min_ver = ""
        for c in raw_obj.get("Contents") or []:
            if isinstance(c, dict) and c.get("MinClientVersion"):
                min_ver = str(c["MinClientVersion"])
                break

        item["tags"] = json.loads(item.pop("tags_json", "[]") or "[]")
        item["screenshots"] = json.loads(item.pop("screenshots_json", "[]") or "[]")
        item["rating_breakdown"] = breakdown
        item["min_client_version"] = min_ver
        item["is_on_sale"] = bool(item["is_on_sale"])
        item["is_owned"] = bool(item["is_owned"])
        item.pop("raw_json", None)

        prices = [
            dict(r)
            for r in conn.execute(
                "SELECT price, original_price, discount_percent, recorded_at FROM price_history WHERE item_id = ? ORDER BY recorded_at ASC",
                (item_id,),
            ).fetchall()
        ]
        updates = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM update_logs WHERE item_id = ? ORDER BY detected_at DESC LIMIT 100",
                (item_id,),
            ).fetchall()
        ]
        item["price_history"] = prices
        item["update_logs"] = updates
        return item


def query_update_logs(
    change_type: str = "",
    only_owned: bool = False,
    search: str = "",
    limit: int = 80,
) -> List[Dict[str, Any]]:
    where = ["1=1"]
    params: List[Any] = []
    if change_type and change_type != "All":
        where.append("u.change_type = ?")
        params.append(change_type)
    if only_owned:
        where.append("o.item_id IS NOT NULL")
    if search.strip():
        like = f"%{search.strip()}%"
        where.append("(u.item_title LIKE ? OR u.summary LIKE ?)")
        params.extend([like, like])

    where_sql = " AND ".join(where)
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                u.*,
                COALESCE(i.thumbnail_url, '') AS thumbnail_url,
                COALESCE(i.category, 'Other') AS category,
                COALESCE(i.creator_name, '') AS creator_name,
                CASE WHEN o.item_id IS NOT NULL THEN 1 ELSE 0 END AS is_owned
            FROM update_logs u
            LEFT JOIN items i ON i.id = u.item_id
            LEFT JOIN owned_items o ON o.item_id = u.item_id
            WHERE {where_sql}
            ORDER BY u.detected_at DESC, u.id DESC
            LIMIT ?
            """,
            [*params, limit],
        ).fetchall()
        res = []
        for r in rows:
            d = dict(r)
            d["is_owned"] = bool(d["is_owned"])
            res.append(d)
        return res


def list_sync_runs(limit: int = 15) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def list_top_creators(limit: int = 25) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT creator_name, COUNT(*) AS item_count, SUM(rating_count) AS total_ratings
            FROM items
            WHERE creator_name != '' AND creator_name != 'Unknown'
            GROUP BY creator_name
            ORDER BY total_ratings DESC, item_count DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def update_item_media(
    item_id: str,
    screenshots: List[str],
    panorama_url: str,
    thumbnail_url: str = "",
    raw_json_str: str = "",
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE items SET
                screenshots_json = ?,
                panorama_url = ?,
                thumbnail_url = CASE WHEN thumbnail_url = '' AND ? != '' THEN ? ELSE thumbnail_url END,
                raw_json = CASE WHEN ? != '' THEN ? ELSE raw_json END
            WHERE id = ?
            """,
            (
                json.dumps(screenshots, ensure_ascii=False),
                panorama_url,
                thumbnail_url,
                thumbnail_url,
                raw_json_str,
                raw_json_str,
                item_id,
            ),
        )


def get_category_counts() -> Dict[str, int]:
    with get_conn() as conn:
        rows = conn.execute("SELECT category, COUNT(*) AS cnt FROM items GROUP BY category").fetchall()
        return {r["category"]: r["cnt"] for r in rows}


def get_owned_library_summary() -> Dict[str, Any]:
    with get_conn() as conn:
        total_owned = conn.execute("SELECT COUNT(*) FROM owned_items").fetchone()[0]
        val_row = conn.execute(
            """
            SELECT COALESCE(SUM(i.current_price), 0) AS total_mc,
                   COALESCE(SUM(i.original_price), 0) AS orig_mc
            FROM owned_items o
            INNER JOIN items i ON i.id = o.item_id
            """
        ).fetchone()
        cat_rows = conn.execute(
            """
            SELECT COALESCE(i.category, 'Other') AS category, COUNT(*) AS cnt
            FROM owned_items o
            LEFT JOIN items i ON i.id = o.item_id
            GROUP BY COALESCE(i.category, 'Other')
            ORDER BY cnt DESC
            """
        ).fetchall()
        recent_owned = conn.execute(
            """
            SELECT i.id, i.title, i.category, i.creator_name, i.thumbnail_url, i.current_price, i.last_modified_date
            FROM owned_items o
            INNER JOIN items i ON i.id = o.item_id
            ORDER BY i.last_modified_date DESC
            LIMIT 6
            """
        ).fetchall()
        return {
            "total_owned": total_owned,
            "total_minecoins_value": int(val_row["total_mc"] or 0),
            "original_minecoins_value": int(val_row["orig_mc"] or 0),
            "by_category": [dict(r) for r in cat_rows],
            "recently_updated_owned": [dict(r) for r in recent_owned],
        }
