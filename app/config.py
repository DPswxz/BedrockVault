from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.environ.get("BMT_DB_PATH", str(DATA_DIR / "marketplace.db")))

# Minecraft Bedrock Edition PlayFab Title ID & API Host
PLAYFAB_TITLE_ID = os.environ.get("BMT_PLAYFAB_TITLE_ID", "20CA2")
PLAYFAB_BASE_URL = f"https://{PLAYFAB_TITLE_ID}.playfabapi.com"

# Microsoft OAuth2 public client ID for Minecraft Bedrock device-code auth
MS_CLIENT_ID = os.environ.get("BMT_MS_CLIENT_ID", "0000000048183522")
MS_SCOPE = "service::user.auth.xboxlive.com::MBI_SSL"
PLAYFAB_XSTS_RELYING_PARTY = "https://b980a380.minecraft.playfabapi.com/"

# Daily fixed local-time sync schedule (comma-separated HH:MM)
DEFAULT_SYNC_TIMES = os.environ.get("BMT_SYNC_TIMES", "04:00,10:00,16:00,22:00")
# Maximum pages to fetch per sync run (50 items/page -> 10 pages = 500 items by default, configurable)
SYNC_MAX_PAGES = int(os.environ.get("BMT_SYNC_MAX_PAGES", "10"))

HOST = os.environ.get("BMT_HOST", "127.0.0.1")
PORT = int(os.environ.get("BMT_PORT", "8765"))
