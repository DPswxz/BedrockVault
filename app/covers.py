"""Cache small copies of public catalog covers alongside the marketplace database."""

import asyncio
import hashlib
import io
import logging
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import httpx
from PIL import Image

from .config import DB_PATH

COVER_DIR = DB_PATH.parent / "covers"
COVER_NAME = re.compile(r"[0-9a-f]{32}\.webp")
MARKETPLACE_CDN = re.compile(r"(?:content[12]\.prod\.catalog\.playfab\.com|xforgeassets\d+\.xboxlive\.com)")
MAX_SOURCE_BYTES = 4 * 1024 * 1024
MAX_CACHE_FILES = 96


def cover_name(url: str, revision: str) -> str:
    key = hashlib.sha256(f"webp768-v1\n{url}\n{revision}".encode()).hexdigest()[:32]
    return f"{key}.webp"


def cover_url(url: str, revision: str) -> str:
    name = cover_name(url, revision)
    return f"static/covers/{name}" if url and (COVER_DIR / name).is_file() else ""


def marketplace_cover(url: str) -> bool:
    try:
        source = urlsplit(url)
        return source.scheme == "https" and bool(MARKETPLACE_CDN.fullmatch(source.netloc))
    except ValueError:
        return False


def write_webp(path: Path, content: bytes) -> None:
    with Image.open(io.BytesIO(content)) as image:
        if image.width * image.height > 24_000_000 or getattr(image, "is_animated", False):
            return
        image.thumbnail((768, 432), Image.Resampling.LANCZOS)
        with NamedTemporaryFile(dir=COVER_DIR, delete=False) as output:
            temporary_path = Path(output.name)
            try:
                image.convert("RGB").save(output, format="WEBP", quality=82)
                output.close()
                os.replace(temporary_path, path)
            finally:
                temporary_path.unlink(missing_ok=True)


async def download_cover(client: httpx.AsyncClient, url: str, path: Path) -> None:
    try:
        content = bytearray()
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            if not response.headers.get("content-type", "").startswith("image/"):
                return
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > MAX_SOURCE_BYTES:
                    return
        await asyncio.to_thread(write_webp, path, content)
    except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
        logging.getLogger(__name__).debug("Could not prepare catalog cover %s", path.name)


def prune_covers(active: set[str]) -> None:
    entries = [(path.stat().st_mtime, path) for path in COVER_DIR.iterdir() if COVER_NAME.fullmatch(path.name)]
    excess = len(entries) - MAX_CACHE_FILES
    if excess > 0:
        inactive = sorted((entry for entry in entries if entry[1].name not in active), key=lambda entry: entry[0])
        for _, path in inactive[:excess]:
            path.unlink(missing_ok=True)


async def prepare_covers(sources: list[tuple[str, str]]) -> None:
    COVER_DIR.mkdir(parents=True, exist_ok=True)
    active = {cover_name(url, revision): url for url, revision in sources if marketplace_cover(url)}
    pending = [(url, COVER_DIR / name) for name, url in active.items() if not (COVER_DIR / name).is_file()]
    # Groups keep connection and image decoding work bounded during the background refresh.
    async with httpx.AsyncClient(timeout=httpx.Timeout(12, connect=5), follow_redirects=False) as client:
        for start in range(0, len(pending), 4):
            await asyncio.gather(*(download_cover(client, url, path) for url, path in pending[start:start + 4]))
    await asyncio.to_thread(prune_covers, set(active))
