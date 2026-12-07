import asyncio
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import BASE_DIR, DEFAULT_SYNC_TIMES, SYNC_MAX_PAGES
from .db import (
    delete_ms_account,
    get_category_counts,
    get_dashboard_stats,
    get_item_detail,
    get_ms_account,
    get_owned_library_summary,
    get_setting,
    init_db,
    list_sync_runs,
    list_top_creators,
    query_items,
    query_update_logs,
    save_ms_account,
    set_setting,
    update_item_media,
)
from .playfab_client import MicrosoftPlayFabClient, PlayFabAuthError, extract_media_from_raw
from .sync_engine import SyncService, seed_demo_data_if_empty

sync_service = SyncService()
ms_client = MicrosoftPlayFabClient()
_scheduler_task: Optional[asyncio.Task] = None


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


async def _background_monitor_loop():
    last_fired_key = ""
    while True:
        await asyncio.sleep(20)
        now = datetime.now()
        times = get_schedule_times()
        hhmm = now.strftime("%H:%M")
        fire_key = now.strftime("%Y-%m-%d %H:%M")
        if hhmm in times and fire_key != last_fired_key:
            last_fired_key = fire_key
            acc = get_ms_account()
            if acc and acc.get("entity_token"):
                await sync_service.run_full_sync(max_pages=SYNC_MAX_PAGES, run_type=f"scheduled({hhmm})")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _scheduler_task
    init_db()
    seed_demo_data_if_empty()
    if not get_setting("sync_schedule_times"):
        set_setting("sync_schedule_times", DEFAULT_SYNC_TIMES)
    _scheduler_task = asyncio.create_task(_background_monitor_loop())
    yield
    if _scheduler_task:
        _scheduler_task.cancel()


app = FastAPI(title="Bedrock Market Tracker", version="2.0.0", lifespan=lifespan)

STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class PollDeviceRequest(BaseModel):
    device_code: str


class SyncTriggerRequest(BaseModel):
    max_pages: int = SYNC_MAX_PAGES


class ScheduleRequest(BaseModel):
    times: List[str]


@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/status")
async def api_status():
    stats = get_dashboard_stats()
    acc = get_ms_account()
    times = get_schedule_times()
    _, next_label = compute_next_sync_slot(times)
    return {
        "stats": stats,
        "categories": get_category_counts(),
        "account": {
            "signed_in": bool(acc and acc.get("entity_token")),
            "gamertag": acc.get("gamertag", "") if acc else "",
            "xuid": acc.get("xuid", "") if acc else "",
            "playfab_id": acc.get("playfab_id", "") if acc else "",
            "updated_at": acc.get("updated_at", "") if acc else "",
        },
        "is_demo": get_setting("demo_seeded") == "1",
        "is_syncing": sync_service.is_syncing,
        "sync_schedule_times": times,
        "next_sync_label": next_label,
    }


@app.get("/api/creators")
async def api_creators(limit: int = Query(default=25, ge=1, le=100)):
    return {"creators": list_top_creators(limit=limit)}


@app.get("/api/items")
async def api_items(
    search: str = Query(default=""),
    category: str = Query(default="All"),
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
):
    return query_items(
        search=search,
        category=category,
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
    )


@app.get("/api/items/{item_id}")
async def api_item_detail(item_id: str):
    detail = get_item_detail(item_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Item not found")

    # On-demand fetch full screenshots, panorama, rating breakdown & min version from PlayFab Catalog/GetItems
    need_fetch = (
        not item_id.startswith("demo-")
        and (
            (not detail.get("screenshots") and not detail.get("panorama_url"))
            or not detail.get("min_client_version")
        )
    )
    if need_fetch:
        try:
            import json as _json
            acc = await sync_service.ensure_valid_account()
            mtok = await ms_client.get_master_entity_token(acc["entity_token"], acc["playfab_id"])
            raw_list = await ms_client.get_items_by_ids(mtok, [item_id])
            if raw_list:
                raw_item = raw_list[0]
                thumb, screenshots, panorama = extract_media_from_raw(raw_item)
                update_item_media(
                    item_id,
                    screenshots,
                    panorama,
                    thumb,
                    _json.dumps(raw_item, ensure_ascii=False),
                )
                detail = get_item_detail(item_id) or detail
        except Exception:
            pass
    return detail


@app.get("/api/updates")
async def api_updates(
    change_type: str = Query(default="All"),
    only_owned: bool = Query(default=False),
    search: str = Query(default=""),
    limit: int = Query(default=80, ge=1, le=300),
):
    return {"updates": query_update_logs(change_type=change_type, only_owned=only_owned, search=search, limit=limit)}


@app.get("/api/sync/runs")
async def api_sync_runs(limit: int = Query(default=15, ge=1, le=50)):
    return {"runs": list_sync_runs(limit=limit)}


@app.post("/api/sync/trigger")
async def api_sync_trigger(req: SyncTriggerRequest, background_tasks: BackgroundTasks):
    acc = get_ms_account()
    if not acc or not acc.get("entity_token"):
        raise HTTPException(
            status_code=400,
            detail="请先点击右上角「登录微软账号」完成授权，再同步真实的基岩版市场与个人 Add-on 库存。",
        )
    if sync_service.is_syncing:
        return {"status": "already_running", "message": "采集任务正在后台运行中，请稍候刷新"}
    pages = max(1, min(req.max_pages, 50))
    background_tasks.add_task(sync_service.run_full_sync, pages, "manual")
    return {"status": "started", "message": f"已启动后台同步（最多采集 {pages * 50} 条最新目录、热销榜及个人库存）"}


@app.post("/api/sync/schedule")
async def api_sync_schedule(req: ScheduleRequest):
    parsed = parse_schedule_times(",".join(req.times))
    set_setting("sync_schedule_times", ",".join(parsed))
    _, next_label = compute_next_sync_slot(parsed)
    return {"status": "ok", "sync_schedule_times": parsed, "next_sync_label": next_label}


@app.post("/api/auth/device/start")
async def api_auth_device_start():
    try:
        return await ms_client.start_device_code_flow()
    except PlayFabAuthError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"启动微软设备码登录失败: {e}")


@app.post("/api/auth/device/poll")
async def api_auth_device_poll(req: PollDeviceRequest, background_tasks: BackgroundTasks):
    try:
        status, token_data = await ms_client.poll_device_code_token(req.device_code)
        if status != "authorized" or not token_data:
            return {"status": status}

        account = await ms_client.exchange_ms_to_playfab(
            ms_access_token=token_data["access_token"],
            ms_refresh_token=token_data.get("refresh_token", ""),
        )
        save_ms_account(account)
        background_tasks.add_task(sync_service.run_full_sync, SYNC_MAX_PAGES, "login_sync")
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


_profile_cache: dict = {"data": None, "fetched_at": None}


@app.get("/api/profile")
async def api_profile(refresh: bool = Query(default=False)):
    acc = get_ms_account()
    if not acc or not acc.get("entity_token"):
        raise HTTPException(status_code=401, detail="请先登录微软账号以查看个人资料与 Minecraft 游戏数据。")

    now = datetime.now()
    if (
        not refresh
        and _profile_cache["data"] is not None
        and _profile_cache["fetched_at"] is not None
        and (now - _profile_cache["fetched_at"]).total_seconds() < 300
    ):
        cached = dict(_profile_cache["data"])
        cached["library_summary"] = get_owned_library_summary()
        return cached

    try:
        acc = await sync_service.ensure_valid_account()
        payload, new_ms_tokens = await ms_client.fetch_xbox_profile_and_stats(
            ms_access_token=acc["ms_access_token"],
            ms_refresh_token=acc["ms_refresh_token"],
            entity_token=acc["entity_token"],
            playfab_id=acc["playfab_id"],
        )
        if new_ms_tokens:
            acc["ms_access_token"] = new_ms_tokens["access_token"]
            acc["ms_refresh_token"] = new_ms_tokens["refresh_token"]
            save_ms_account(acc)

        payload["library_summary"] = get_owned_library_summary()
        payload["fetched_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        _profile_cache["data"] = payload
        _profile_cache["fetched_at"] = now
        return payload
    except PlayFabAuthError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"拉取 Xbox 个人资料与游戏数据失败: {e}")


@app.post("/api/auth/logout")
async def api_auth_logout():
    _profile_cache["data"] = None
    _profile_cache["fetched_at"] = None
    delete_ms_account()
    return {"status": "ok", "message": "已退出微软账号并清除本地库存缓存"}
