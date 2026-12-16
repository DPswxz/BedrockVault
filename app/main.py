import asyncio
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from html import escape
from typing import List, Optional, Tuple

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import BASE_DIR, DEFAULT_SYNC_TIMES, SYNC_MAX_PAGES
from .covers import COVER_DIR, COVER_NAME, cover_url, prepare_covers
from .db import (
    get_category_counts,
    get_dashboard_stats,
    get_item_detail,
    get_market_updated_at,
    get_owned_library_summary,
    get_setting,
    init_db,
    list_scheduled_attempts,
    list_sync_runs,
    list_top_creators,
    query_items,
    query_update_logs,
    set_setting,
    update_item_media,
)
from .external_links import (
    CREATOR_DIRECTORY_REVISION,
    creator_group_aliases,
    creator_group_name,
    product_documentation,
    studio_website,
)
from .playfab_client import MicrosoftPlayFabClient, PlayFabAuthError, extract_media_from_raw
from .popular_reference import monitor_popular_reference
from .sync_engine import NETWORK_SYNC_ERROR, SyncService, seed_demo_data_if_empty
from .sessions import (
    FLOW_COOKIE,
    SESSION_COOKIE,
    SESSION_TTL,
    check_flow,
    complete_flow,
    digest,
    end_session,
    get_account,
    get_account_key,
    get_profile_snapshot,
    latest_session,
    reserve_profile_check,
    save_profile_snapshot,
    start_flow,
    update_account,
)

sync_service = SyncService()
ms_client = MicrosoftPlayFabClient()
_scheduler_task: Optional[asyncio.Task] = None
PROFILE_CHECK_INTERVAL = 15 * 60
_profile_requests: dict[str, asyncio.Task] = {}


def parse_schedule_times(raw: str) -> List[str]:
    valid = []
    for part in re.split(r"[,，\s]+", raw or ""):
        part = part.strip()
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", part)
        if m:
            hh, mm = int(m.group(1)), int(m.group(2))
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                valid.append(f"{hh:02d}:{mm:02d}")
    if not valid:
        valid = ["04:00", "10:00", "16:00", "22:00"]
    return sorted(set(valid))


def get_schedule_times() -> List[str]:
    stored = get_setting("sync_schedule_times", DEFAULT_SYNC_TIMES)
    return parse_schedule_times(stored)


def compute_next_sync_slot(times: List[str]) -> Tuple[datetime, str]:
    now = datetime.now()
    candidates: List[datetime] = []
    for t in times:
        hh, mm = map(int, t.split(":"))
        dt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if dt <= now:
            dt += timedelta(days=1)
        candidates.append(dt)
    nxt = min(candidates)
    day_label = "今天" if nxt.date() == now.date() else "明天"
    return nxt, f"{day_label} {nxt.strftime('%H:%M')}"


DEFAULT_CATALOG = dict(category="Add-On", include_texture_packs=True, only_paid=True, sort="popular_desc")
CARD_FIELDS = (
    "id", "title", "titles", "creator_name", "category", "thumbnail_url", "screenshots", "media_checked",
    "current_price", "discount_percent", "is_on_sale", "is_owned", "rating_average", "rating_count",
    "last_modified_date", "released_at", "content_updated_at",
)


def cover_source(item: dict) -> str:
    return item["thumbnail_url"] or next((url for url in item["screenshots"] if url), "")


def catalog_cards(result: dict) -> dict:
    return {
        **result,
        "items": [
            {
                **{key: item[key] for key in CARD_FIELDS if key in item},
                "cover_url": cover_url(cover_source(item), item["last_modified_date"]),
            }
            for item in result["items"]
        ],
    }


def market_version(updated_at: str | None) -> str:
    return digest(json.dumps(["localized-v1", updated_at, get_setting("chunk_popular_synced_at"), CREATOR_DIRECTORY_REVISION]))


@lru_cache(maxsize=2)
def homepage_catalog(_interval: int) -> dict:
    version = market_version(get_market_updated_at())
    return {**catalog_cards(query_items(**DEFAULT_CATALOG)), "market_version": version}


def featured_cover_sources() -> list[tuple[str, str]]:
    listings = (
        DEFAULT_CATALOG,
        {**DEFAULT_CATALOG, "chunk_popular": True},
        {**DEFAULT_CATALOG, "sort": "recent_desc"},
    )
    return [
        (cover_source(item), item["last_modified_date"])
        for listing in listings
        for item in query_items(**listing)["items"]
    ]


async def _warm_catalog_covers():
    while True:
        try:
            sources = await asyncio.to_thread(featured_cover_sources)
            await prepare_covers(sources)
            homepage_catalog.cache_clear()
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).warning("Could not refresh cached catalog covers", exc_info=True)
        await asyncio.sleep(300)


SCHEDULE_RETRY_DELAYS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15))
SCHEDULE_RECOVERY_WINDOW = timedelta(hours=1)


def due_schedule(now: datetime, times: list[str]) -> str | None:
    slots = []
    for value in times:
        hour, minute = map(int, value.split(":"))
        slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if slot <= now:
            slots.append(slot)
    if not slots:
        return None
    slot = max(slots)
    if now - slot >= SCHEDULE_RECOVERY_WINDOW:
        return None
    run_type = f"scheduled({slot:%H:%M})"
    attempts = list_scheduled_attempts(run_type, slot.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if not attempts:
        return run_type
    if len(attempts) > len(SCHEDULE_RETRY_DELAYS) or any(row["status"] == "success" for row in attempts):
        return None
    last = attempts[0]
    if last["status"] == "error":
        message = last["message"] or ""
        if not message.startswith(NETWORK_SYNC_ERROR) and "No address associated with hostname" not in message:
            return None
    finished = datetime.fromisoformat(last["finished_at"] or last["started_at"])
    return run_type if now - finished >= SCHEDULE_RETRY_DELAYS[len(attempts) - 1] else None


async def _background_monitor_loop():
    while True:
        try:
            if not sync_service.is_syncing:
                due = due_schedule(datetime.now().astimezone(), get_schedule_times())
                if due:
                    session = latest_session()
                    if session:
                        await sync_service.run_full_sync(session, max_pages=SYNC_MAX_PAGES, run_type=due)
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).warning("Could not run scheduled marketplace sync", exc_info=True)
        await asyncio.sleep(20)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _scheduler_task
    init_db()
    seed_demo_data_if_empty()
    if not get_setting("sync_schedule_times"):
        set_setting("sync_schedule_times", DEFAULT_SYNC_TIMES)
    _scheduler_task = asyncio.create_task(_background_monitor_loop())
    popular_task = asyncio.create_task(monitor_popular_reference())
    cover_task = asyncio.create_task(_warm_catalog_covers())
    yield
    cover_task.cancel()
    popular_task.cancel()
    if _scheduler_task:
        _scheduler_task.cancel()


app = FastAPI(title="Bedrock Market Tracker", version="2.0.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=4)

STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/static/covers/{name}")
def catalog_cover(name: str):
    if not COVER_NAME.fullmatch(name):
        raise HTTPException(status_code=404)
    path = COVER_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def session_id(request: Request) -> str:
    token = request.cookies.get(SESSION_COOKIE)
    return digest(token) if token else ""


def account_key(request: Request) -> Optional[str]:
    return get_account_key(session_id(request))


def cookie_options(request: Request) -> dict:
    return {
        "path": request.scope.get("root_path") or "/",
        "secure": request.url.scheme == "https",
        "httponly": True,
        "samesite": "lax",
    }


class PollDeviceRequest(BaseModel):
    device_code: str


class SyncTriggerRequest(BaseModel):
    max_pages: int = SYNC_MAX_PAGES


class ScheduleRequest(BaseModel):
    times: List[str]


@app.get("/")
def index(request: Request):
    headers = {"Cache-Control": "private, no-store"}
    template = STATIC_DIR / "index.html"
    if any(request.query_params.get(key) for key in ("q", "creator", "item")) or request.cookies.get(SESSION_COOKIE):
        return FileResponse(template, headers=headers)
    try:
        catalog = homepage_catalog(int(time.monotonic() // 20))
    except sqlite3.Error:
        return FileResponse(template, headers=headers)
    bootstrap = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = template.read_text(encoding="utf-8").replace(
        "<!-- catalog-bootstrap -->",
        f'<script type="application/json" id="catalogBootstrap">{bootstrap}</script>',
    )
    first_cover = catalog["items"][0]["cover_url"] if catalog["items"] else ""
    if first_cover:
        html = html.replace(
            "<!-- catalog-preload -->",
            f'<link rel="preload" as="image" fetchpriority="high" href="{escape(first_cover, quote=True)}">',
        )
    return HTMLResponse(html, headers=headers)


@app.get("/api/status")
async def api_status(request: Request, response: Response, watch_profile: bool = False):
    response.headers["Cache-Control"] = "private, no-store"
    sid = session_id(request)
    acc = get_account(sid)
    stats = get_dashboard_stats(acc["playfab_id"] if acc else None)
    times = get_schedule_times()
    _, next_label = compute_next_sync_slot(times)
    version = None
    if watch_profile and acc:
        snapshot = get_profile_snapshot(sid)
        if snapshot:
            library = get_owned_library_summary(acc["playfab_id"])
            version = profile_version(snapshot[0], library)
            if sid not in _profile_requests and reserve_profile_check(sid, PROFILE_CHECK_INTERVAL):
                start_profile_request(sid)
    return {
        "stats": stats,
        "categories": get_category_counts(),
        "account": {
            "signed_in": bool(acc and acc.get("entity_token")),
            "gamertag": acc.get("gamertag", "") if acc else "",
            "xuid": acc.get("xuid", "") if acc else "",
            "playfab_id": acc.get("playfab_id", "") if acc else "",
            "updated_at": acc.get("updated_at", "") if acc else "",
            "profile_revision": digest("profile:" + sid) if acc else "",
            "profile_cache_key": digest("local-profile-cache:" + sid) if acc else "",
        },
        "profile_version": version,
        "market_version": market_version(stats["market_updated_at"]),
        "market_syncing": sync_service.is_syncing,
        "is_demo": get_setting("demo_seeded") == "1",
        "is_syncing": bool(stats["last_sync"] and stats["last_sync"]["status"] == "running" and sync_service.is_syncing),
        "can_edit_schedule": bool(acc) and os.environ.get("BMT_SHARED_SITE") != "1",
        "sync_schedule_times": times,
        "next_sync_label": next_label,
    }


@app.get("/api/creators")
def api_creators(response: Response, limit: int = Query(default=25, ge=1, le=100), all_creators: bool = Query(default=False)):
    response.headers["X-Bedrock-Market-Version"] = market_version(get_market_updated_at())
    creators = list_top_creators(limit=None)
    for creator in creators:
        creator["aliases"] = creator_group_aliases(creator["creator_name"])
        creator["website_url"] = studio_website(creator["creator_name"])
    creators.sort(key=lambda creator: not creator["website_url"])
    return {"creators": creators if all_creators else creators[:limit]}


@app.get("/api/items")
def api_items(
    request: Request,
    response: Response,
    search: str = Query(default=""),
    category: str = Query(default="All"),
    include_texture_packs: bool = Query(default=False),
    chunk_popular: bool = Query(default=False),
    only_sale: bool = Query(default=False),
    only_owned: bool = Query(default=False),
    only_paid: bool = Query(default=False),
    only_unowned: bool = Query(default=False),
    price_tier: str = Query(default="all"),
    min_rating: float = Query(default=0.0, ge=0.0, le=5.0),
    creator: str = Query(default=""),
    sort: str = Query(default="popular_desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    compact: bool = Query(default=False),
):
    if compact and not (only_owned or only_unowned):
        response.headers["X-Bedrock-Market-Version"] = market_version(get_market_updated_at())
    result = query_items(
        search=search,
        category=category,
        include_texture_packs=include_texture_packs,
        chunk_popular=chunk_popular,
        only_sale=only_sale,
        only_owned=only_owned,
        only_paid=only_paid,
        only_unowned=only_unowned,
        price_tier=price_tier,
        min_rating=min_rating,
        creator=creator,
        sort=sort,
        page=page,
        page_size=page_size,
        account_key=account_key(request),
    )
    if creator.strip():
        result["creator_group_name"] = creator_group_name(creator)
        result["creator_website_url"] = studio_website(creator)
    return catalog_cards(result) if compact else result


@app.get("/api/items/{item_id}")
async def api_item_detail(item_id: str, request: Request, response: Response):
    response.headers["X-Bedrock-Market-Version"] = market_version(get_market_updated_at())
    owner = account_key(request)
    detail = get_item_detail(item_id, owner)
    if not detail:
        raise HTTPException(status_code=404, detail="Item not found")

    # On-demand fetch full screenshots, panorama, rating breakdown & min version from PlayFab Catalog/GetItems
    need_fetch = (
        not item_id.startswith("demo-")
        and not detail["media_checked"]
        and (
            (not detail.get("screenshots") and not detail.get("panorama_url"))
            or not detail.get("min_client_version")
        )
    )
    if need_fetch and owner:
        try:
            import json as _json
            acc = await sync_service.ensure_valid_account(session_id(request))
            mtok = await ms_client.get_master_entity_token(acc["entity_token"], acc["playfab_id"])
            raw_list = await ms_client.get_items_by_ids(mtok, [item_id])
            if raw_list and raw_list[0].get("Id") == item_id:
                raw_item = raw_list[0]
                thumb, screenshots, panorama = extract_media_from_raw(raw_item)
                update_item_media(
                    item_id,
                    screenshots,
                    panorama,
                    thumb,
                    _json.dumps(raw_item, ensure_ascii=False),
                    catalog_revision=detail["last_modified_date"],
                )
                detail = get_item_detail(item_id, owner) or detail
        except Exception:
            pass
    detail["documentation_link"] = product_documentation(item_id)
    detail["creator_group_name"] = creator_group_name(detail["creator_name"])
    detail["creator_website_url"] = studio_website(detail["creator_name"])
    return detail


@app.get("/api/updates")
def api_updates(
    request: Request,
    response: Response,
    change_type: str = Query(default="All"),
    only_owned: bool = Query(default=False),
    search: str = Query(default=""),
    limit: int = Query(default=80, ge=1, le=300),
):
    if not only_owned:
        response.headers["X-Bedrock-Market-Version"] = market_version(get_market_updated_at())
    return {"updates": query_update_logs(change_type=change_type, only_owned=only_owned, search=search, limit=limit, account_key=account_key(request))}


@app.get("/api/sync/runs")
async def api_sync_runs(request: Request, limit: int = Query(default=15, ge=1, le=50)):
    return {"runs": list_sync_runs(limit=limit, account_key=account_key(request))}


@app.post("/api/sync/trigger")
async def api_sync_trigger(req: SyncTriggerRequest, request: Request, background_tasks: BackgroundTasks):
    sid = session_id(request)
    acc = get_account(sid)
    if not acc or not acc.get("entity_token"):
        raise HTTPException(
            status_code=401,
            detail="请先点击右上角「登录微软账号」完成授权，再同步真实的基岩版市场与个人 Add-on 库存。",
        )
    runs = list_sync_runs(limit=1, account_key=acc["playfab_id"])
    if sync_service.is_syncing and runs and runs[0]["status"] == "running":
        return {"status": "already_running", "message": "采集任务正在后台运行中，请稍候刷新"}
    pages = max(1, min(req.max_pages, 50))
    background_tasks.add_task(sync_service.run_full_sync, sid, pages, "manual")
    return {"status": "started", "message": f"已启动后台同步（最多采集 {pages * 50} 条最新目录、热销榜及个人库存）"}


@app.post("/api/sync/schedule")
async def api_sync_schedule(req: ScheduleRequest, request: Request):
    if not account_key(request) or os.environ.get("BMT_SHARED_SITE") == "1":
        raise HTTPException(status_code=403, detail="采集时间由服务器统一管理。")
    parsed = parse_schedule_times(",".join(req.times))
    set_setting("sync_schedule_times", ",".join(parsed))
    _, next_label = compute_next_sync_slot(parsed)
    return {"status": "ok", "sync_schedule_times": parsed, "next_sync_label": next_label}


@app.post("/api/auth/device/start")
async def api_auth_device_start(request: Request, response: Response):
    try:
        device = await ms_client.start_device_code_flow()
        lifetime = min(1800, int(device["expires_in"]))
        flow = start_flow(device["device_code"], lifetime)
        response.set_cookie(FLOW_COOKIE, flow, max_age=lifetime, **cookie_options(request))
        return device
    except PlayFabAuthError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"启动微软设备码登录失败: {e}")


@app.post("/api/auth/device/poll")
async def api_auth_device_poll(req: PollDeviceRequest, request: Request, response: Response, background_tasks: BackgroundTasks):
    flow = request.cookies.get(FLOW_COOKIE, "")
    if not flow or not check_flow(flow, req.device_code):
        raise HTTPException(status_code=403, detail="请在本浏览器重新生成微软设备码。")
    try:
        status, token_data = await ms_client.poll_device_code_token(req.device_code)
        if status != "authorized" or not token_data:
            return {"status": status}

        account = await ms_client.exchange_ms_to_playfab(
            ms_access_token=token_data["access_token"],
            ms_refresh_token=token_data.get("refresh_token", ""),
        )
        if not account.get("playfab_id") or not account.get("entity_token"):
            raise PlayFabAuthError("微软账号缺少可用的市场身份。")
        account["updated_at"] = datetime.now().isoformat(timespec="seconds")
        token = complete_flow(flow, req.device_code, request.cookies.get(SESSION_COOKIE, ""), account)
        if not token:
            return {"status": "expired_token"}
        response.delete_cookie(FLOW_COOKIE, **cookie_options(request))
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_TTL, **cookie_options(request))
        background_tasks.add_task(sync_service.run_full_sync, digest(token), SYNC_MAX_PAGES, "login_sync")
        return {
            "status": "authorized",
            "gamertag": account["gamertag"],
            "playfab_id": account["playfab_id"],
            "message": "登录成功，正在自动同步你的 Add-on 库存与最新市场目录...",
        }
    except PlayFabAuthError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"微软登录处理异常: {e}")


async def fetch_personal_profile(sid: str) -> tuple[float, dict]:
    try:
        acc = await sync_service.ensure_valid_account(sid)
        payload, new_ms_tokens = await ms_client.fetch_xbox_profile_and_stats(
            ms_access_token=acc["ms_access_token"],
            ms_refresh_token=acc["ms_refresh_token"],
            entity_token=acc["entity_token"],
            playfab_id=acc["playfab_id"],
        )
        if new_ms_tokens:
            acc["ms_access_token"] = new_ms_tokens["access_token"]
            acc["ms_refresh_token"] = new_ms_tokens["refresh_token"]
            update_account(sid, acc)

        previous = get_profile_snapshot(sid)
        fetched_at = previous[0] if previous and previous[1] == payload else time.time()
        if not save_profile_snapshot(sid, fetched_at, payload):
            raise HTTPException(status_code=401, detail="会话已结束，请重新登录微软账号。")
        return fetched_at, payload
    finally:
        _profile_requests.pop(sid, None)


def start_profile_request(sid: str) -> asyncio.Task:
    task = _profile_requests.get(sid)
    if task is None:
        task = asyncio.create_task(fetch_personal_profile(sid))
        _profile_requests[sid] = task
        # Background checks have no HTTP caller to collect failed tasks.
        task.add_done_callback(lambda result: result.exception() if not result.cancelled() else None)
    return task


def profile_version(fetched_at: float, library: dict) -> str:
    return digest(json.dumps([fetched_at, library], sort_keys=True))


@app.get("/api/profile")
async def api_profile(request: Request, response: Response, refresh: bool = Query(default=False)):
    response.headers["Cache-Control"] = "private, no-store"
    sid = session_id(request)
    owner = get_account_key(sid)
    if not owner:
        raise HTTPException(status_code=401, detail="请先登录微软账号以查看个人资料与 Minecraft 游戏数据。")

    snapshot = get_profile_snapshot(sid)
    stale = False
    if refresh or not snapshot:
        try:
            snapshot = await asyncio.shield(start_profile_request(sid))
        except HTTPException:
            raise
        except Exception as exc:
            if not snapshot:
                raise HTTPException(status_code=502, detail="暂时无法获取 Xbox 资料，请稍后重试。") from exc
            stale = True

    if get_account_key(sid) != owner:
        raise HTTPException(status_code=401, detail="会话已结束，请重新登录微软账号。")
    fetched_at, payload = snapshot
    library = get_owned_library_summary(owner)
    return {
        **payload,
        "library_summary": library,
        "fetched_at": datetime.fromtimestamp(fetched_at, timezone.utc).isoformat(timespec="seconds"),
        "version": profile_version(fetched_at, library),
        "stale": stale,
    }


@app.post("/api/profile/refresh")
async def api_profile_refresh(request: Request, response: Response):
    sid = session_id(request)
    if not get_account_key(sid):
        raise HTTPException(status_code=401, detail="请先登录微软账号。")
    library_stale = False
    try:
        await sync_service.refresh_owned_library(sid)
    except Exception as exc:
        logging.getLogger(__name__).warning("Personal inventory refresh failed: %s", type(exc).__name__)
        library_stale = True
    result = await api_profile(request, response, refresh=True)
    return {**result, "library_stale": library_stale}


@app.post("/api/auth/logout")
async def api_auth_logout(request: Request, response: Response):
    end_session(session_id(request), request.cookies.get(FLOW_COOKIE, ""))
    response.delete_cookie(SESSION_COOKIE, **cookie_options(request))
    response.delete_cookie(FLOW_COOKIE, **cookie_options(request))
    return {"status": "ok", "message": "已退出当前浏览器的微软账号"}
