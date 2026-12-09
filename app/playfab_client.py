import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .config import (
    MS_CLIENT_ID,
    MS_SCOPE,
    PLAYFAB_BASE_URL,
    PLAYFAB_TITLE_ID,
    PLAYFAB_XSTS_RELYING_PARTY,
)


class PlayFabAuthError(Exception):
    pass


def _pick_localized(val: Any, fallback: str = "") -> str:
    if isinstance(val, str):
        return val
    if isinstance(val, dict):
        for key in ("zh-CN", "zh-Hans", "zh-TW", "en-US", "en-GB", "NEUTRAL", "neutral"):
            if val.get(key):
                return str(val[key])
        for v in val.values():
            if v:
                return str(v)
    return fallback


def classify_category(raw: Dict[str, Any]) -> str:
    tags = [str(t).lower() for t in (raw.get("Tags") or [])]
    dp = raw.get("DisplayProperties") or {}
    pack_types = [str(p.get("type", "")).lower() for p in (dp.get("packIdentity") or []) if isinstance(p, dict)]
    title = _pick_localized(raw.get("Title")).lower()

    if "addon" in tags or "tag.add_on" in tags or "add-on" in title or "addon" in title:
        return "Add-On"
    if "mashup" in tags or "tag.mashup" in tags or "mash-up" in title:
        return "Mash-Up"

    is_world = "worldtemplate" in pack_types or any(
        tag in tags for tag in ("worldtemplate", "world_template", "tag.world", "world")
    )
    # A resource-pack listing can contain a bundled skin pack.
    if "texturepack" in tags or "tag.texture_pack" in tags or (
        "resourcepack" in tags and "skinpack" not in tags and "behaviorpack" not in pack_types and not is_world
    ):
        return "Texture Pack"
    if "skinpack" in tags or "tag.skin_pack" in tags or "skin" in pack_types or "skinpack" in pack_types:
        return "Skin Pack"
    if "resourcepack" in pack_types and "behaviorpack" not in pack_types and not is_world:
        return "Texture Pack"
    if is_world:
        return "World"
    if "behaviorpack" in pack_types:
        return "Add-On"
    if "skin" in title:
        return "Skin Pack"
    if "texture" in title:
        return "Texture Pack"
    return "Other"


ADDON_RESOURCE_FEATURE = re.compile(
    r"\b(?:player|mob|entity|combat|movement|attack|first[- ]person|third[- ]person) animations?\b"
    r"|\banimations? (?:for|of) (?:the )?(?:players?|mobs?|entities)\b"
    r"|\b(?:is|adds?|includes?|provides?) (?:an? )?(?:animation|shader) packs?\b"
    r"|\b(?:dynamic|realistic(?:[- ]style)?|realism[- ]style|real|lifelike|colou?red|colou?rful|volumetric|"
    r"moody|custom|enhanced|real[- ]time|soft) "
    r"(?:lighting|lights?|shading|shadows?|reflections?)\b"
    r"|\b(?:god[- ]rays?|sun[- ]rays?|ambient occlusion|(?:volumetric|3d|biome[- ]specific) fog|"
    r"ray[- ]traced (?:lighting|reflections|shadows)|reflective water|water reflections|realistic water|"
    r"waving (?:leaves|foliage|grass)|(?:dynamic|automated) (?:weather|seasons)|"
    r"(?:new|custom) (?:sound effects|particles)|sound effects packs?)\b"
    r"|^\s*[+•-]\s*soundtrack\s*$"
    r"|(?:玩家|生物|实体|战斗|攻击|第一人称|第三人称)(?:动作|动画)"
    r"|(?:动作|动画|光影)包|(?:动态|彩色|体积|实时|真实|自定义|柔和)(?:照明|灯光|光照|阴影|光影)"
    r"|体积光|体积雾|神光线|环境光遮蔽|实时反射|水面倒影|动态(?:天气|季节)|(?:新增|自定义)(?:音效|粒子)",
    re.IGNORECASE,
)
COMPATIBILITY_NOTE = re.compile(
    r"(?:\b(?:compatible with|compatibility (?:with|for)|works with|use with|designed for|supports?|"
    r"requires?|without|does not include|doesn't include|not (?:an?|included)|no)\b|"
    r"兼容|支持|需要|可配合|不包含|未包含|没有)",
    re.IGNORECASE,
)
EXCLUDED_FEATURE = re.compile(r"\bnot included\b|未包含|不包含|不附带", re.IGNORECASE)
FEATURE_LINE = re.compile(r"[.!?;。！？；\r\n]+")
VERIFIED_VISUAL_PRESETS = {
    # Luminora. The creator identifies it as a Vibrant Visuals preset in the demo title.
    # https://www.bilibili.com/video/BV1hzM26rEU9/
    "6fd86138-4c5a-4510-9aa5-549fe912484b",
}


def matches_addon_chart(category: str, raw_json: str) -> bool:
    """Keep add-ons and resource packs with features beyond replacement textures."""
    try:
        raw = json.loads(raw_json or "{}")
    except ValueError:
        return category == "Add-On"
    if not isinstance(raw, dict):
        return category == "Add-On"

    tags = {str(tag).lower() for tag in (raw.get("Tags") or [])}
    packs = (raw.get("DisplayProperties") or {}).get("packIdentity") or []
    has_behavior = any(isinstance(pack, dict) and str(pack.get("type")).lower() == "behaviorpack" for pack in packs)
    if has_behavior or tags & {"category.audio", "tag.category.audio"}:
        return True
    if category == "Add-On" and ("resourcepack" not in tags or tags & {"addon", "tag.add_on"}):
        return True
    if category == "Texture Pack" and raw.get("Id") in VERIFIED_VISUAL_PRESETS:
        return True

    description = raw.get("Description")
    texts = description.values() if isinstance(description, dict) else (description,)
    for text in texts:
        if not isinstance(text, str):
            continue
        for line in FEATURE_LINE.split(text):
            features = COMPATIBILITY_NOTE.split(line, maxsplit=1)[0]
            if not EXCLUDED_FEATURE.search(line) and ADDON_RESOURCE_FEATURE.search(features):
                return True
    return False


def extract_media_from_raw(raw: Dict[str, Any]) -> Tuple[str, List[str], str]:
    """Return (thumbnail_url, screenshots_list, panorama_url) from a PlayFab catalog item."""
    images = raw.get("Images") or []
    thumbnail_url = ""
    panorama_url = ""
    screenshots: List[str] = []

    preferred_thumb = ("thumbnail", "keyart", "packicon")
    for pref in preferred_thumb:
        for img in images:
            if isinstance(img, dict) and str(img.get("Tag", "")).lower() == pref and img.get("Url"):
                thumbnail_url = img["Url"]
                break
        if thumbnail_url:
            break

    for img in images:
        if not isinstance(img, dict) or not img.get("Url"):
            continue
        url = str(img["Url"])
        tag = str(img.get("Tag", "")).lower()
        typ = str(img.get("Type", "")).lower()
        if "panorama" in tag or "panorama" in url.lower():
            if not panorama_url:
                panorama_url = url
        elif tag in ("screenshot", "keyart") or (typ == "screenshot" and tag not in ("packicon", "panorama")):
            if url not in screenshots:
                screenshots.append(url)

    if not thumbnail_url and screenshots:
        thumbnail_url = screenshots[0]
    if not thumbnail_url and images and isinstance(images[0], dict):
        thumbnail_url = str(images[0].get("Url") or "")

    return thumbnail_url, screenshots[:12], panorama_url


def parse_catalog_item(raw: Dict[str, Any]) -> Dict[str, Any]:
    item_id = str(raw.get("Id", ""))
    title = _pick_localized(raw.get("Title"), item_id)
    description = _pick_localized(raw.get("Description"), "")
    dp = raw.get("DisplayProperties") or {}
    creator_name = (
        dp.get("creatorName")
        or dp.get("CreatorName")
        or (raw.get("CreatorEntity") or {}).get("Id")
        or "Minecraft Creator"
    )
    content_type = str(raw.get("ContentType", "Marketplace"))
    category = classify_category(raw)
    raw_tags = [str(t) for t in (raw.get("Tags") or [])]
    # Keep human-readable tags for UI display (hide raw UUIDs)
    display_tags = [
        t.replace("tag.", "").replace("genre.", "")
        for t in raw_tags
        if not (len(t) == 36 and t.count("-") == 4)
    ][:12]

    thumbnail_url = ""
    images = raw.get("Images") or []
    preferred_tags = ("thumbnail", "packicon", "keyart", "panorama")
    for pref in preferred_tags:
        for img in images:
            if isinstance(img, dict) and str(img.get("Tag", "")).lower() == pref and img.get("Url"):
                thumbnail_url = img["Url"]
                break
        if thumbnail_url:
            break
    if not thumbnail_url and images and isinstance(images[0], dict):
        thumbnail_url = images[0].get("Url", "")

    # Extract price & discount from PriceOptions / DisplayProperties
    current_price = 0
    price_options = (raw.get("PriceOptions") or {}).get("Prices") or []
    if price_options and isinstance(price_options[0], dict):
        amounts = price_options[0].get("Amounts") or []
        if amounts and isinstance(amounts[0], dict):
            current_price = int(amounts[0].get("Amount") or 0)
    if current_price == 0 and isinstance(dp.get("price"), (int, float)):
        current_price = int(dp["price"])

    original_price = int(dp.get("originalPrice") or dp.get("basePrice") or dp.get("price") or current_price)
    if original_price < current_price:
        original_price = current_price

    discount_percent = 0
    is_on_sale = False
    if original_price > 0 and current_price < original_price:
        discount_percent = round((1 - current_price / original_price) * 100)
        is_on_sale = discount_percent > 0
    elif dp.get("discountPercent"):
        discount_percent = int(dp.get("discountPercent") or 0)
        is_on_sale = discount_percent > 0

    rating = raw.get("Rating") or {}
    rating_average = round(float(rating.get("Average") or 0.0), 2)
    rating_count = int(rating.get("TotalCount") or 0)

    creation_date = str(raw.get("CreationDate") or raw.get("StartDate") or "")
    last_modified_date = str(raw.get("LastModifiedDate") or creation_date or "")
    etag = str(raw.get("ETag") or "")

    # Build a deterministic content hash from Contents & packIdentity versions
    contents = raw.get("Contents") or []
    pack_identity = dp.get("packIdentity") or []
    version_label = ""
    if pack_identity and isinstance(pack_identity[0], dict):
        version_label = str(pack_identity[0].get("version") or "")

    public_changelog = _pick_localized(dp.get("publicChangelog"), "").strip()

    hash_payload = json.dumps(
        {
            "contents": [
                {
                    "id": c.get("Id"),
                    "type": c.get("Type"),
                    "url": c.get("Url"),
                    "min": c.get("MinClientVersion"),
                }
                for c in contents
                if isinstance(c, dict)
            ],
            "packs": pack_identity,
        },
        sort_keys=True,
    )
    content_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()[:16]

    return {
        "id": item_id,
        "title": title,
        "description": description,
        "creator_name": str(creator_name),
        "content_type": content_type,
        "category": category,
        "tags": display_tags,
        "thumbnail_url": thumbnail_url,
        "current_price": current_price,
        "original_price": original_price,
        "discount_percent": discount_percent,
        "is_on_sale": is_on_sale,
        "rating_average": rating_average,
        "rating_count": rating_count,
        "creation_date": creation_date,
        "last_modified_date": last_modified_date,
        "etag": etag,
        "content_hash": content_hash,
        "version_label": version_label,
        "public_changelog": public_changelog,
        "raw_json": json.dumps(raw, ensure_ascii=False),
    }


class MicrosoftPlayFabClient:
    def __init__(self, timeout: float = 25.0):
        self.timeout = timeout

    async def start_device_code_flow(self) -> Dict[str, Any]:
        """Step 1: Request Microsoft Live OAuth2 device code for Xbox Live."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                "https://login.live.com/oauth20_connect.srf",
                data={
                    "client_id": MS_CLIENT_ID,
                    "scope": MS_SCOPE,
                    "response_type": "device_code",
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            data = resp.json()
            if resp.status_code != 200 or "device_code" not in data:
                raise PlayFabAuthError(f"无法获取微软设备码: {data.get('error_description') or data}")
            return {
                "device_code": data["device_code"],
                "user_code": data["user_code"],
                "verification_uri": data.get("verification_uri", "https://www.microsoft.com/link"),
                "interval": int(data.get("interval", 5)),
                "expires_in": int(data.get("expires_in", 900)),
            }

    async def poll_device_code_token(self, device_code: str) -> Tuple[str, Optional[Dict[str, Any]]]:
        """Step 2: Poll Microsoft Live token endpoint. Returns (status, token_data)."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                "https://login.live.com/oauth20_token.srf",
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    "client_id": MS_CLIENT_ID,
                    "device_code": device_code,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            data = resp.json()
            if resp.status_code == 200 and "access_token" in data:
                return "authorized", data
            err = data.get("error", "")
            if err in ("authorization_pending", "slow_down"):
                return "pending", None
            if err in ("expired_token", "access_denied"):
                return err, None
            raise PlayFabAuthError(f"微软登录轮询失败: {data.get('error_description') or err}")

    async def refresh_ms_token(self, refresh_token: str) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                "https://login.live.com/oauth20_token.srf",
                data={
                    "grant_type": "refresh_token",
                    "client_id": MS_CLIENT_ID,
                    "refresh_token": refresh_token,
                    "scope": MS_SCOPE,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            data = resp.json()
            if resp.status_code != 200 or "access_token" not in data:
                raise PlayFabAuthError(f"刷新微软令牌失败，请重新登录: {data.get('error_description') or data}")
            return data

    async def exchange_ms_to_playfab(self, ms_access_token: str, ms_refresh_token: str = "") -> Dict[str, Any]:
        """Full chain: MS access token -> XBL user token -> XSTS (profile + PlayFab) -> PlayFab LoginWithXbox."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            # 1. Xbox Live User Token
            xbl_resp = await client.post(
                "https://user.auth.xboxlive.com/user/authenticate",
                json={
                    "Properties": {
                        "AuthMethod": "RPS",
                        "SiteName": "user.auth.xboxlive.com",
                        "RpsTicket": f"t={ms_access_token}",
                    },
                    "RelyingParty": "http://auth.xboxlive.com",
                    "TokenType": "JWT",
                },
                headers={"Accept": "application/json", "x-xbl-contract-version": "1"},
            )
            if xbl_resp.status_code != 200:
                raise PlayFabAuthError(f"Xbox Live 鉴权失败 ({xbl_resp.status_code}): {xbl_resp.text[:300]}")
            xbl_data = xbl_resp.json()
            xbl_token = xbl_data["Token"]

            # 2. XSTS for Xbox profile (Gamertag + XUID)
            gamertag = "Xbox Player"
            xuid = ""
            try:
                profile_xsts = await client.post(
                    "https://xsts.auth.xboxlive.com/xsts/authorize",
                    json={
                        "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl_token]},
                        "RelyingParty": "http://xboxlive.com",
                        "TokenType": "JWT",
                    },
                    headers={"Accept": "application/json", "x-xbl-contract-version": "1"},
                )
                if profile_xsts.status_code == 200:
                    xui = profile_xsts.json().get("DisplayClaims", {}).get("xui", [{}])[0]
                    gamertag = xui.get("gtg") or gamertag
                    xuid = xui.get("xid") or ""
            except Exception:
                pass

            # 3. XSTS for Minecraft PlayFab
            pf_xsts_resp = await client.post(
                "https://xsts.auth.xboxlive.com/xsts/authorize",
                json={
                    "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl_token]},
                    "RelyingParty": PLAYFAB_XSTS_RELYING_PARTY,
                    "TokenType": "JWT",
                },
                headers={"Accept": "application/json", "x-xbl-contract-version": "1"},
            )
            if pf_xsts_resp.status_code != 200:
                raise PlayFabAuthError(
                    f"获取 PlayFab XSTS 令牌失败 ({pf_xsts_resp.status_code}): {pf_xsts_resp.text[:300]}"
                )
            pf_xsts_data = pf_xsts_resp.json()
            pf_xsts_token = pf_xsts_data["Token"]
            pf_uhs = pf_xsts_data["DisplayClaims"]["xui"][0]["uhs"]

            # 4. PlayFab LoginWithXbox
            pf_resp = await client.post(
                f"{PLAYFAB_BASE_URL}/Client/LoginWithXbox",
                json={
                    "CreateAccount": True,
                    "TitleId": PLAYFAB_TITLE_ID,
                    "XboxToken": f"XBL3.0 x={pf_uhs};{pf_xsts_token}",
                    "InfoRequestParameters": {"GetUserAccountInfo": False},
                },
                headers={"Content-Type": "application/json"},
            )
            pf_json = pf_resp.json()
            if pf_resp.status_code != 200 or "data" not in pf_json:
                raise PlayFabAuthError(f"PlayFab LoginWithXbox 失败: {pf_json.get('errorMessage') or pf_json}")

            pf_data = pf_json["data"]
            entity_info = pf_data.get("EntityToken") or {}
            entity_obj = entity_info.get("Entity") or {}
            expires_at = entity_info.get("TokenExpiration") or (
                datetime.now(timezone.utc) + timedelta(hours=12)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")

            return {
                "gamertag": gamertag,
                "xuid": xuid,
                "playfab_id": pf_data.get("PlayFabId", ""),
                "entity_id": entity_obj.get("Id", ""),
                "entity_type": entity_obj.get("Type", "title_player_account"),
                "ms_access_token": ms_access_token,
                "ms_refresh_token": ms_refresh_token,
                "entity_token": entity_info.get("EntityToken", ""),
                "entity_token_expires_at": expires_at,
            }

    async def get_master_entity_token(self, title_entity_token: str, playfab_id: str) -> str:
        """Exchange title_player_account EntityToken for master_player_account EntityToken (required for real Marketplace catalog & owned inventory)."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{PLAYFAB_BASE_URL}/Authentication/GetEntityToken",
                json={"Entity": {"Id": playfab_id, "Type": "master_player_account"}},
                headers={
                    "Content-Type": "application/json",
                    "X-EntityToken": title_entity_token,
                },
            )
            data = resp.json()
            if resp.status_code != 200 or "data" not in data or not data["data"].get("EntityToken"):
                raise PlayFabAuthError(
                    f"获取 master_player_account 令牌失败: {data.get('errorMessage') or data}"
                )
            return data["data"]["EntityToken"]

    async def search_catalog_items(
        self,
        master_entity_token: str,
        count: int = 50,
        continuation_token: Optional[str] = None,
        order_by: str = "lastModifiedDate desc",
        filter_expr: Optional[str] = "contentType eq 'MarketplaceDurableCatalog_V1.2'",
        select: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        payload: Dict[str, Any] = {
            "Count": min(max(count, 1), 50),
            "OrderBy": order_by,
        }
        if continuation_token:
            payload["ContinuationToken"] = continuation_token
        if filter_expr:
            payload["Filter"] = filter_expr
        if select:
            payload["Select"] = select

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{PLAYFAB_BASE_URL}/Catalog/SearchItems",
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "X-EntityToken": master_entity_token,
                },
            )
            data = resp.json()
            if resp.status_code != 200 or "data" not in data:
                raise PlayFabAuthError(f"PlayFab Catalog/SearchItems 失败: {data.get('errorMessage') or data}")
            d = data["data"]
            return d.get("Items") or [], d.get("ContinuationToken")

    async def get_items_by_ids(self, master_entity_token: str, ids: List[str], *, strict: bool = False) -> List[Dict[str, Any]]:
        if not ids:
            return []
        results: List[Dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for i in range(0, len(ids), 50):
                batch = ids[i : i + 50]
                resp = await client.post(
                    f"{PLAYFAB_BASE_URL}/Catalog/GetItems",
                    json={"Ids": batch},
                    headers={
                        "Content-Type": "application/json",
                        "X-EntityToken": master_entity_token,
                    },
                )
                if resp.status_code == 200:
                    results.extend(resp.json().get("data", {}).get("Items") or [])
                elif strict:
                    raise PlayFabAuthError(f"读取库存商品详情失败 ({resp.status_code})")
        return results

    async def resolve_marketplace_items_by_friendly_ids(
        self, master_entity_token: str, friendly_ids: List[str]
    ) -> List[Dict[str, Any]]:
        """Map owned shell FriendlyIds to real MarketplaceDurableCatalog_V1.2 items via Tags filter."""
        if not friendly_ids:
            return []
        unique_fids = list(dict.fromkeys([f for f in friendly_ids if f]))
        resolved: Dict[str, Dict[str, Any]] = {}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            # Batch 10 FriendlyIds per OData filter query
            for i in range(0, len(unique_fids), 10):
                batch = unique_fids[i : i + 10]
                or_clause = " or ".join([f"tags/any(t:t eq '{fid}')" for fid in batch])
                filt = f"contentType eq 'MarketplaceDurableCatalog_V1.2' and ({or_clause})"
                resp = await client.post(
                    f"{PLAYFAB_BASE_URL}/Catalog/SearchItems",
                    json={"Count": 50, "Filter": filt},
                    headers={
                        "Content-Type": "application/json",
                        "X-EntityToken": master_entity_token,
                    },
                )
                if resp.status_code != 200:
                    raise PlayFabAuthError(f"读取已购商品目录失败 ({resp.status_code})")
                for item in resp.json()["data"].get("Items") or []:
                    resolved[str(item.get("Id", ""))] = item
        return list(resolved.values())

    async def get_owned_inventory(
        self, master_entity_token: str, playfab_id: str
    ) -> List[Dict[str, Any]]:
        """Fetch user's real owned inventory from master_player_account."""
        owned: List[Dict[str, Any]] = []
        continuation: Optional[str] = None
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for _ in range(40):
                payload: Dict[str, Any] = {
                    "Count": 100,
                    "Entity": {"Id": playfab_id, "Type": "master_player_account"},
                }
                if continuation:
                    payload["ContinuationToken"] = continuation
                resp = await client.post(
                    f"{PLAYFAB_BASE_URL}/Inventory/GetInventoryItems",
                    json=payload,
                    headers={
                        "Content-Type": "application/json",
                        "X-EntityToken": master_entity_token,
                    },
                )
                data = resp.json()
                if resp.status_code != 200 or "data" not in data:
                    raise PlayFabAuthError(
                        f"PlayFab Inventory/GetInventoryItems 失败: {data.get('errorMessage') or data}"
                    )
                d = data["data"]
                for entry in d.get("Items") or []:
                    owned.append(
                        {
                            "shell_id": str(entry.get("Id", "")),
                            "stack_id": str(entry.get("StackId", "default")),
                            "amount": int(entry.get("Amount", 1) or 1),
                            "acquired_at": str((entry.get("DisplayProperties") or {}).get("acquiredDate", "")),
                            "display_type": str(entry.get("Type", "")),
                        }
                    )
                continuation = d.get("ContinuationToken")
                if not continuation:
                    break
        if continuation:
            raise PlayFabAuthError("库存项目超过本轮可读取范围。")
        return owned

    async def fetch_xbox_profile_and_stats(
        self,
        ms_access_token: str,
        ms_refresh_token: str,
        entity_token: str,
        playfab_id: str,
    ) -> Tuple[Dict[str, Any], Optional[Dict[str, str]]]:
        """Fetch Xbox profile (avatar, gamerscore), Minecraft titles/achievements, Bedrock Hero stats, and Minecoins balance.
        Returns (profile_payload, optional_new_ms_tokens_dict).
        """
        new_tokens: Optional[Dict[str, str]] = None
        async with httpx.AsyncClient(timeout=25.0) as client:
            # 1. XBL User Token (refresh MS token if expired)
            async def _get_xbl(tok: str):
                return await client.post(
                    "https://user.auth.xboxlive.com/user/authenticate",
                    json={
                        "Properties": {
                            "AuthMethod": "RPS",
                            "SiteName": "user.auth.xboxlive.com",
                            "RpsTicket": f"t={tok}",
                        },
                        "RelyingParty": "http://auth.xboxlive.com",
                        "TokenType": "JWT",
                    },
                    headers={"Accept": "application/json", "x-xbl-contract-version": "1"},
                )

            xbl_resp = await _get_xbl(ms_access_token)
            if xbl_resp.status_code != 200 and ms_refresh_token:
                refreshed = await self.refresh_ms_token(ms_refresh_token)
                ms_access_token = refreshed["access_token"]
                ms_refresh_token = refreshed.get("refresh_token") or ms_refresh_token
                new_tokens = {"access_token": ms_access_token, "refresh_token": ms_refresh_token}
                xbl_resp = await _get_xbl(ms_access_token)

            if xbl_resp.status_code != 200:
                raise PlayFabAuthError(f"获取 Xbox Live 令牌失败 ({xbl_resp.status_code})")

            xbl_token = xbl_resp.json()["Token"]

            # 2. XSTS for http://xboxlive.com
            xsts_resp = await client.post(
                "https://xsts.auth.xboxlive.com/xsts/authorize",
                json={
                    "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl_token]},
                    "RelyingParty": "http://xboxlive.com",
                    "TokenType": "JWT",
                },
                headers={"Accept": "application/json", "x-xbl-contract-version": "1"},
            )
            if xsts_resp.status_code != 200:
                raise PlayFabAuthError(f"获取 Xbox XSTS 令牌失败 ({xsts_resp.status_code})")

            xd = xsts_resp.json()
            uhs = xd["DisplayClaims"]["xui"][0]["uhs"]
            xuid = xd["DisplayClaims"]["xui"][0]["xid"]
            auth_hdr = f"XBL3.0 x={uhs};{xd['Token']}"

            # 3. Xbox Profile Settings
            profile_info: Dict[str, Any] = {
                "xuid": xuid,
                "playfab_id": playfab_id,
                "gamertag": xd["DisplayClaims"]["xui"][0].get("gtg", ""),
                "avatar_url": "",
                "gamerscore": 0,
                "account_tier": "",
                "reputation": "",
                "bio": "",
                "location": "",
            }
            try:
                rp = await client.get(
                    f"https://profile.xboxlive.com/users/xuid({xuid})/profile/settings?settings=GameDisplayPicRaw,Gamerscore,Gamertag,AccountTier,XboxOneRep,Bio,Location",
                    headers={"Authorization": auth_hdr, "x-xbl-contract-version": "2", "Accept": "application/json"},
                )
                if rp.status_code == 200:
                    users = rp.json().get("profileUsers") or []
                    if users:
                        smap = {s["id"]: s.get("value", "") for s in (users[0].get("settings") or [])}
                        profile_info["avatar_url"] = smap.get("GameDisplayPicRaw", "")
                        profile_info["gamerscore"] = int(smap.get("Gamerscore") or 0)
                        profile_info["gamertag"] = smap.get("Gamertag") or profile_info["gamertag"]
                        profile_info["account_tier"] = smap.get("AccountTier", "")
                        profile_info["reputation"] = smap.get("XboxOneRep", "")
                        profile_info["bio"] = smap.get("Bio", "")
                        profile_info["location"] = smap.get("Location", "")
            except Exception:
                pass

            # 4. Minecraft Title History & Achievements
            mc_titles: List[Dict[str, Any]] = []
            title_ids_for_stats: List[str] = ["896928775"]
            try:
                rt = await client.get(
                    f"https://titlehub.xboxlive.com/users/xuid({xuid})/titles/titlehistory/decoration/achievement,stats",
                    headers={
                        "Authorization": auth_hdr,
                        "x-xbl-contract-version": "2",
                        "Accept": "application/json",
                        "Accept-Language": "zh-CN",
                    },
                )
                if rt.status_code == 200:
                    for t in rt.json().get("titles") or []:
                        name = str(t.get("name") or "")
                        if "minecraft" in name.lower():
                            tid = str(t.get("titleId") or "")
                            ach = t.get("achievement") or {}
                            th = t.get("titleHistory") or {}
                            mc_titles.append(
                                {
                                    "title_id": tid,
                                    "name": name,
                                    "display_image": t.get("displayImage") or "",
                                    "devices": t.get("devices") or [],
                                    "last_played": th.get("lastTimePlayed") or "",
                                    "current_achievements": int(ach.get("currentAchievements") or 0),
                                    "total_achievements": int(ach.get("totalAchievements") or 0),
                                    "current_gamerscore": int(ach.get("currentGamerscore") or 0),
                                    "total_gamerscore": int(ach.get("totalGamerscore") or 0),
                                    "progress_percent": float(ach.get("progressPercentage") or 0.0),
                                }
                            )
                            if tid and tid not in title_ids_for_stats and tid in ("896928775", "1828326430", "1739947436", "1810924247"):
                                title_ids_for_stats.append(tid)
            except Exception:
                pass

            # 5. Minecraft Bedrock Hero Stats (MinutesPlayed, Blocks Broken, Mobs Killed, etc.)
            hero_stats: List[Dict[str, Any]] = []
            minutes_played_total = 0
            try:
                rs = await client.post(
                    "https://userstats.xboxlive.com/batch",
                    headers={"Authorization": auth_hdr, "x-xbl-contract-version": "2", "Accept": "application/json"},
                    json={
                        "arrangebyfield": "xuid",
                        "xuids": [xuid],
                        "groups": [{"name": "Hero", "titleId": tid} for tid in title_ids_for_stats],
                        "stats": [{"name": "MinutesPlayed", "titleId": tid} for tid in title_ids_for_stats],
                    },
                )
                if rs.status_code == 200:
                    sd = rs.json()
                    stat_agg: Dict[str, Dict[str, Any]] = {}
                    for grp in sd.get("groups") or []:
                        for coll in grp.get("statlistscollection") or []:
                            for st in coll.get("stats") or []:
                                sname = st.get("name", "")
                                val_raw = st.get("value")
                                if val_raw is None or val_raw == "":
                                    continue
                                try:
                                    num = int(float(val_raw))
                                except ValueError:
                                    continue
                                disp = (st.get("groupproperties") or {}).get("DisplayName") or (st.get("properties") or {}).get("DisplayName") or sname
                                if sname not in stat_agg:
                                    stat_agg[sname] = {"key": sname, "label": disp, "value": 0}
                                stat_agg[sname]["value"] += num
                    for coll in sd.get("statlistscollection") or []:
                        for st in coll.get("stats") or []:
                            if st.get("name") == "MinutesPlayed" and st.get("value"):
                                try:
                                    minutes_played_total += int(float(st["value"]))
                                except ValueError:
                                    pass
                    hero_stats = list(stat_agg.values())
            except Exception:
                pass

            # 6. PlayFab Minecoins Balance
            minecoins = 0
            try:
                mtok = await self.get_master_entity_token(entity_token, playfab_id)
                ri = await client.post(
                    f"{PLAYFAB_BASE_URL}/Inventory/GetInventoryItems",
                    headers={"X-EntityToken": mtok, "Content-Type": "application/json"},
                    json={
                        "Entity": {"Id": playfab_id, "Type": "master_player_account"},
                        "Count": 50,
                        "Filter": "type eq 'currency'",
                    },
                )
                if ri.status_code == 200:
                    for cur in ri.json().get("data", {}).get("Items") or []:
                        if cur.get("Id") == "ecd19d3c-7635-402c-a185-eb11cb6c6946":
                            minecoins = int(cur.get("Amount") or 0)
                            break
            except Exception:
                pass

            return (
                {
                    "profile": profile_info,
                    "minecoins": minecoins,
                    "minutes_played": minutes_played_total,
                    "hero_stats": hero_stats,
                    "minecraft_titles": mc_titles,
                },
                new_tokens,
            )
