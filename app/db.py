import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from .config import DB_PATH
from .external_links import creator_group_aliases, creator_group_name
from .playfab_client import classify_category, matches_addon_chart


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
                media_checked_revision TEXT,
                raw_json TEXT DEFAULT '{}',
                first_seen_at TEXT NOT NULL,
                last_synced_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_items_category ON items(category);
            CREATE INDEX IF NOT EXISTS idx_items_sale ON items(is_on_sale, discount_percent DESC);
            CREATE INDEX IF NOT EXISTS idx_items_modified ON items(last_modified_date DESC);
            CREATE INDEX IF NOT EXISTS idx_items_creator ON items(creator_name);
            CREATE INDEX IF NOT EXISTS idx_items_creator_nocase ON items(creator_name COLLATE NOCASE);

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

            CREATE TABLE IF NOT EXISTS account_sessions (
                session_id TEXT PRIMARY KEY,
                account_key TEXT NOT NULL,
                credentials TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS session_profile_cache (
                session_id TEXT PRIMARY KEY REFERENCES account_sessions(session_id) ON DELETE CASCADE,
                fetched_at REAL NOT NULL,
                payload TEXT NOT NULL,
                checked_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS device_flows (
                flow_id TEXT PRIMARY KEY,
                code_digest TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS account_owned_items (
                account_key TEXT NOT NULL,
                item_id TEXT NOT NULL,
                acquired_at TEXT DEFAULT '',
                synced_at TEXT NOT NULL,
                display_type TEXT DEFAULT '',
                PRIMARY KEY (account_key, item_id)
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
            CREATE TABLE IF NOT EXISTS chunk_popular (
                item_id TEXT PRIMARY KEY,
                position INTEGER NOT NULL UNIQUE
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
        if "media_checked_revision" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN media_checked_revision TEXT")

        cols = [r["name"] for r in conn.execute("PRAGMA table_info(sync_runs)")]
        if "account_key" not in cols:
            conn.execute("ALTER TABLE sync_runs ADD COLUMN account_key TEXT")
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(session_profile_cache)")]
        if "checked_at" not in cols:
            conn.execute("ALTER TABLE session_profile_cache ADD COLUMN checked_at REAL NOT NULL DEFAULT 0")
            conn.execute("UPDATE session_profile_cache SET checked_at = fetched_at")
        if conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES ('catalog_primary_pack_category', '1')"
        ).rowcount:
            rows = conn.execute(
                """
                SELECT id, category, raw_json FROM items
                WHERE content_type = 'MarketplaceDurableCatalog_V1.2' AND id NOT LIKE 'demo-%'
                """
            ).fetchall()
            for row in rows:
                try:
                    raw = json.loads(row["raw_json"] or "{}")
                except ValueError:
                    continue
                if not isinstance(raw, dict) or raw.get("Id") != row["id"]:
                    continue
                category = classify_category(raw)
                if category != row["category"]:
                    conn.execute("UPDATE items SET category = ? WHERE id = ?", (category, row["id"]))
        if conn.execute(
            "INSERT OR IGNORE INTO settings VALUES ('content_history_uses_creator_notes', '1')"
        ).rowcount:
            conn.execute("DELETE FROM update_logs WHERE change_type = 'metadata_update'")
            # Only the currently stored revision's changelog can be verified for old entries.
            conn.execute(
                """
                UPDATE update_logs AS history
                SET summary = item.public_changelog
                FROM items AS item
                WHERE history.item_id = item.id
                  AND history.change_type = 'content_update'
                  AND item.public_changelog <> ''
                  AND item.last_modified_date <> ''
                  AND history.item_modified_date = item.last_modified_date
                  AND (
                      (item.content_hash <> '' AND history.new_value = 'hash:' || item.content_hash || ' ver:' || item.version_label)
                      OR (item.version_label <> '' AND history.new_value = 'v' || item.version_label)
                  )
                  AND (
                      history.summary LIKE '模组资源包已更新%'
                      OR history.summary = ''
                      OR (length(history.summary) = 260 AND instr(item.public_changelog, history.summary) = 1)
                  )
                """
            )
            conn.execute(
                "UPDATE update_logs SET summary = '' WHERE change_type = 'content_update' AND summary LIKE '模组资源包已更新%'"
            )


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


def replace_owned_items(account_key: str, items: List[Dict[str, Any]]) -> int:
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute("DELETE FROM account_owned_items WHERE account_key = ?", (account_key,))
        conn.executemany(
            """
            INSERT OR REPLACE INTO account_owned_items (
                account_key, item_id, acquired_at, synced_at, display_type
            ) VALUES (?, ?, ?, ?, ?)
            """,
            [(account_key, it["item_id"], it.get("acquired_at", ""), now, it.get("display_type", ""))
             for it in items],
        )
    return len(items)


UPDATE_EVENT_DATE_SQL = """
COALESCE(
    CASE WHEN u.change_type = 'content_update' THEN julianday(u.item_modified_date) END,
    julianday(u.detected_at)
)
"""


MARKET_UPDATED_AT_SQL = "SELECT MAX(finished_at) FROM sync_runs WHERE status = 'success'"


def get_market_updated_at() -> Optional[str]:
    with get_conn() as conn:
        return conn.execute(MARKET_UPDATED_AT_SQL).fetchone()[0]


def get_dashboard_stats(account_key: Optional[str] = None) -> Dict[str, Any]:
    with get_conn() as conn:
        total_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        addon_count = conn.execute("SELECT COUNT(*) FROM items WHERE category = 'Add-On'").fetchone()[0]
        on_sale_count = conn.execute("SELECT COUNT(*) FROM items WHERE is_on_sale = 1").fetchone()[0]
        owned_count = conn.execute("SELECT COUNT(*) FROM account_owned_items WHERE account_key = ?", (account_key,)).fetchone()[0]
        owned_addons = conn.execute(
            """
            SELECT COUNT(*) FROM account_owned_items o
            LEFT JOIN items i ON i.id = o.item_id
            WHERE o.account_key = ? AND (i.category = 'Add-On' OR LOWER(o.display_type) LIKE '%addon%' OR LOWER(o.display_type) LIKE '%add-on%')
            """, (account_key,)
        ).fetchone()[0]
        updates_7d = conn.execute(
            f"SELECT COUNT(*) FROM update_logs u WHERE {UPDATE_EVENT_DATE_SQL} >= julianday('now', '-7 days')"
        ).fetchone()[0]
        owned_updates = conn.execute(
            f"""
            SELECT COUNT(*) FROM update_logs u
            INNER JOIN account_owned_items o ON o.item_id = u.item_id AND o.account_key = ?
            WHERE {UPDATE_EVENT_DATE_SQL} >= julianday('now', '-30 days')
            """, (account_key,)
        ).fetchone()[0]
        last_run = conn.execute(
            "SELECT * FROM sync_runs WHERE account_key = ? ORDER BY id DESC LIMIT 1", (account_key,)
        ).fetchone()
        market_updated_at = conn.execute(MARKET_UPDATED_AT_SQL).fetchone()[0]
        return {
            "total_items": total_items,
            "addon_count": addon_count,
            "on_sale_count": on_sale_count,
            "owned_count": owned_count,
            "owned_addons": owned_addons,
            "updates_7d": updates_7d,
            "owned_updates_30d": owned_updates,
            "last_sync": dict(last_run) if last_run else None,
            "market_updated_at": market_updated_at,
        }


RELEASE_DATE_SQL = """
COALESCE(
    CASE WHEN json_valid(i.raw_json) THEN
        CASE WHEN julianday(json_extract(i.raw_json, '$.StartDate')) IS NOT NULL
             THEN json_extract(i.raw_json, '$.StartDate') END
    END,
    NULLIF(i.creation_date, '')
)
"""

CONTENT_UPDATE_DATE_SQL = """
(
    SELECT u.item_modified_date FROM update_logs u
    WHERE u.item_id = i.id AND u.change_type = 'content_update'
      AND julianday(u.item_modified_date) IS NOT NULL
    ORDER BY julianday(u.item_modified_date) DESC, u.id DESC
    LIMIT 1
)
"""


def market_translations(raw, field="Title"):
    """Return only the localized strings used by the client, never the raw catalog payload."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    values = raw.get(field) if isinstance(raw, dict) else None
    if not isinstance(values, dict):
        return {}
    english = next((values.get(key) for key in ("en-US", "en-GB", "NEUTRAL", "neutral")
                    if isinstance(values.get(key), str) and values[key].strip()), "")
    japanese = values.get("ja-JP")
    if not isinstance(japanese, str) or not japanese.strip():
        japanese = english
    return {"en-US": english, "ja-JP": japanese}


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
    account_key: Optional[str] = None,
    include_texture_packs: bool = False,
    chunk_popular: bool = False,
) -> Dict[str, Any]:
    where = ["1=1"]
    params: List[Any] = []

    if search.strip():
        term = search.strip()
        like = f"%{term}%"
        matches = [
            "i.title LIKE ?", "i.creator_name LIKE ?", "i.tags_json LIKE ?",
            "i.description LIKE ?", "i.id LIKE ?",
            """EXISTS (
                SELECT 1 FROM json_each(
                    CASE WHEN json_valid(i.raw_json) THEN i.raw_json ELSE '{}' END, '$.Title'
                ) AS localized_title
                WHERE localized_title.value LIKE ?
            )""",
        ]
        params.extend([like] * len(matches))
        aliases = creator_group_aliases(term)
        if aliases:
            names = (creator_group_name(term), *aliases)
            matches.append("i.creator_name COLLATE NOCASE IN (" + ",".join("?" for _ in names) + ")")
            params.extend(names)
        words = [word for word in re.findall(r"[^\W_]+", term) if word.lower() != "and" and len(word) > 1]
        if 2 <= len(words) <= 8:
            matches.append("(" + " AND ".join("i.title LIKE ?" for _ in words) + ")")
            params.extend(f"%{word}%" for word in words)
        where.append("(" + " OR ".join(matches) + ")")

    mixed_addon_chart = category == "Add-On" and include_texture_packs
    if category and category != "All":
        if mixed_addon_chart:
            where.append("i.category IN (?, ?)")
            if chunk_popular:
                where.append("(i.category = 'Texture Pack' OR i.id IN (SELECT item_id FROM chunk_popular))")
            where.append("addon_chart_eligible(i.category, i.raw_json)")
            params.extend(("Add-On", "Texture Pack"))
        else:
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
        names = (creator_group_name(creator), *creator_group_aliases(creator))
        where.append("i.creator_name COLLATE NOCASE IN (" + ",".join("?" for _ in names) + ")")
        params.extend(names)

    date_columns = ""
    if sort in {"recent_desc", "newest"}:
        date_columns = f", {RELEASE_DATE_SQL} AS released_at"
    if sort == "recent_desc":
        date_columns += f", {CONTENT_UPDATE_DATE_SQL} AS content_updated_at"

    order_map = {
        "modified_desc": "i.last_modified_date DESC, i.last_synced_at DESC",
        "recent_desc": "MAX(COALESCE(julianday(content_updated_at), 0), COALESCE(julianday(released_at), 0)) DESC, i.id",
        "popular_desc": "i.rating_count DESC, i.rating_average DESC, i.rowid",
        "discount_desc": "i.discount_percent DESC, i.current_price ASC",
        "price_asc": "i.current_price ASC, i.rating_average DESC",
        "price_desc": "i.current_price DESC",
        "rating_desc": "i.rating_average DESC, i.rating_count DESC",
        "newest": "julianday(released_at) DESC, i.id",
    }
    # Older clients may still send our previous CHUNK ordering value.
    order_sql = order_map.get("popular_desc" if sort == "chunk_popular" else sort, order_map["modified_desc"])
    catalog_from = "items i"
    if chunk_popular and not mixed_addon_chart:
        catalog_from = "chunk_popular reference CROSS JOIN items i ON i.id = reference.item_id"
    where_sql = " AND ".join(where)
    offset = max(0, (page - 1) * page_size)

    with get_conn() as conn:
        if mixed_addon_chart:
            conn.create_function("addon_chart_eligible", 2, matches_addon_chart, deterministic=True)
        conn.execute("BEGIN")
        total = conn.execute(
            f"""
            SELECT COUNT(*) FROM {catalog_from}
            LEFT JOIN account_owned_items o ON o.item_id = i.id AND o.account_key = ?
            WHERE {where_sql}
            """,
            [account_key, *params],
        ).fetchone()[0]

        rows = conn.execute(
            f"""
            SELECT
                i.*,
                CASE WHEN o.item_id IS NOT NULL THEN 1 ELSE 0 END AS is_owned,
                COALESCE(o.acquired_at, '') AS acquired_at,
                (SELECT COUNT(*) FROM update_logs u WHERE u.item_id = i.id) AS update_count
                {date_columns}
            FROM {catalog_from}
            LEFT JOIN account_owned_items o ON o.item_id = i.id AND o.account_key = ?
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            [account_key, *params, page_size, offset],
        ).fetchall()

        items = []
        for r in rows:
            d = dict(r)
            d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
            d["screenshots"] = json.loads(d.pop("screenshots_json", "[]") or "[]")
            d["media_checked"] = d.pop("media_checked_revision") == d["last_modified_date"]
            d["titles"] = market_translations(d.pop("raw_json", None))
            d["is_on_sale"] = bool(d["is_on_sale"])
            d["is_owned"] = bool(d["is_owned"])
            items.append(d)

        result = {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": items,
        }
        if chunk_popular:
            status = conn.execute("SELECT value FROM settings WHERE key = 'chunk_popular_synced_at'").fetchone()
            result["chunk_synced_at"] = status["value"] if status else None
        return result


def get_item_detail(item_id: str, account_key: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            f"""
            SELECT i.*, CASE WHEN o.item_id IS NOT NULL THEN 1 ELSE 0 END AS is_owned,
                   COALESCE(o.acquired_at, '') AS acquired_at,
                   {RELEASE_DATE_SQL} AS released_at,
                   {CONTENT_UPDATE_DATE_SQL} AS content_updated_at
            FROM items i
            LEFT JOIN account_owned_items o ON o.item_id = i.id AND o.account_key = ?
            WHERE i.id = ?
            """,
            (account_key, item_id),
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
        item["media_checked"] = item.pop("media_checked_revision") == item["last_modified_date"]
        item["rating_breakdown"] = breakdown
        item["min_client_version"] = min_ver
        item["is_on_sale"] = bool(item["is_on_sale"])
        item["is_owned"] = bool(item["is_owned"])
        item["titles"] = market_translations(raw_obj)
        item["descriptions"] = market_translations(raw_obj, "Description")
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
    account_key: Optional[str] = None,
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
                u.*, i.raw_json,
                COALESCE(i.thumbnail_url, '') AS thumbnail_url,
                COALESCE(i.category, 'Other') AS category,
                COALESCE(i.creator_name, '') AS creator_name,
                CASE WHEN o.item_id IS NOT NULL THEN 1 ELSE 0 END AS is_owned
            FROM update_logs u
            LEFT JOIN items i ON i.id = u.item_id
            LEFT JOIN account_owned_items o ON o.item_id = u.item_id AND o.account_key = ?
            WHERE {where_sql}
            ORDER BY {UPDATE_EVENT_DATE_SQL} DESC, u.id DESC
            LIMIT ?
            """,
            [account_key, *params, limit],
        ).fetchall()
        res = []
        for r in rows:
            d = dict(r)
            d["is_owned"] = bool(d["is_owned"])
            d["titles"] = market_translations(d.pop("raw_json", None))
            res.append(d)
        return res


def list_sync_runs(limit: int = 15, account_key: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM sync_runs WHERE account_key = ? ORDER BY id DESC LIMIT ?", (account_key, limit)).fetchall()
        return [dict(r) for r in rows]


def list_scheduled_attempts(run_type: str, slot_utc: str) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            """
            SELECT status, message, started_at, finished_at FROM sync_runs
            WHERE run_type = ? AND started_at >= ? ORDER BY id DESC
            """,
            (run_type, slot_utc),
        ).fetchall()


def list_top_creators(limit: Optional[int] = 25) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        conn.create_function("creator_group_name", 1, creator_group_name, deterministic=True)
        rows = conn.execute(
            """
            SELECT creator_group_name(creator_name) AS display_name,
                   COUNT(*) AS item_count, SUM(rating_count) AS total_ratings,
                   SUM(CASE WHEN rating_average > 0 THEN rating_average * rating_count END)
                       / NULLIF(SUM(CASE WHEN rating_average > 0 THEN rating_count END), 0) AS average_rating
            FROM items
            WHERE TRIM(creator_name) NOT IN ('', 'Unknown', 'Minecraft Creator')
            GROUP BY display_name
            ORDER BY total_ratings DESC, item_count DESC, display_name COLLATE NOCASE, display_name
            LIMIT ?
            """,
            (limit if limit is not None else -1,),
        ).fetchall()
        return [
            {"creator_name": name, "item_count": count, "total_ratings": ratings, "average_rating": average}
            for name, count, ratings, average in rows
        ]


def catalog_items_needing_media() -> List[Tuple[str, str]]:
    with get_conn() as conn:
        return [
            (row["id"], row["last_modified_date"])
            for row in conn.execute(
                """
                SELECT id, last_modified_date FROM items
                WHERE content_type = 'MarketplaceDurableCatalog_V1.2'
                  AND media_checked_revision IS NOT last_modified_date
                ORDER BY CASE WHEN category = 'Add-On' THEN 0 ELSE 1 END, last_modified_date DESC, id
                """
            )
        ]


def update_item_media(
    item_id: str,
    screenshots: List[str],
    panorama_url: str,
    thumbnail_url: str = "",
    raw_json_str: str = "",
    *,
    catalog_revision: str,
) -> bool:
    with get_conn() as conn:
        return bool(conn.execute(
            """
            UPDATE items SET
                screenshots_json = ?,
                panorama_url = ?,
                media_checked_revision = ?,
                thumbnail_url = CASE WHEN thumbnail_url = '' AND ? != '' THEN ? ELSE thumbnail_url END,
                raw_json = CASE WHEN ? != '' THEN ? ELSE raw_json END
            WHERE id = ? AND last_modified_date = ?
            """,
            (
                json.dumps(screenshots, ensure_ascii=False),
                panorama_url,
                catalog_revision,
                thumbnail_url,
                thumbnail_url,
                raw_json_str,
                raw_json_str,
                item_id,
                catalog_revision,
            ),
        ).rowcount)


def get_category_counts() -> Dict[str, int]:
    with get_conn() as conn:
        rows = conn.execute("SELECT category, COUNT(*) AS cnt FROM items GROUP BY category").fetchall()
        return {r["category"]: r["cnt"] for r in rows}


def get_owned_library_summary(account_key: str) -> Dict[str, Any]:
    with get_conn() as conn:
        total_owned = conn.execute("SELECT COUNT(*) FROM account_owned_items WHERE account_key = ?", (account_key,)).fetchone()[0]
        val_row = conn.execute(
            """
            SELECT COALESCE(SUM(i.current_price), 0) AS total_mc,
                   COALESCE(SUM(i.original_price), 0) AS orig_mc
            FROM account_owned_items o
            INNER JOIN items i ON i.id = o.item_id
            WHERE o.account_key = ?
            """, (account_key,)
        ).fetchone()
        cat_rows = conn.execute(
            """
            SELECT COALESCE(i.category, 'Other') AS category, COUNT(*) AS cnt
            FROM account_owned_items o
            LEFT JOIN items i ON i.id = o.item_id
            WHERE o.account_key = ?
            GROUP BY COALESCE(i.category, 'Other')
            ORDER BY cnt DESC
            """, (account_key,)
        ).fetchall()
        recent_owned = conn.execute(
            """
            SELECT i.id, i.title, i.category, i.creator_name, i.thumbnail_url, i.current_price, i.last_modified_date, i.raw_json
            FROM account_owned_items o
            INNER JOIN items i ON i.id = o.item_id
            WHERE o.account_key = ?
            ORDER BY i.last_modified_date DESC
            LIMIT 6
            """, (account_key,)
        ).fetchall()
        return {
            "total_owned": total_owned,
            "total_minecoins_value": int(val_row["total_mc"] or 0),
            "original_minecoins_value": int(val_row["orig_mc"] or 0),
            "by_category": [dict(r) for r in cat_rows],
            "recently_updated_owned": [
                {**{k: r[k] for k in r.keys() if k != "raw_json"}, "titles": market_translations(r["raw_json"])}
                for r in recent_owned
            ],
        }
