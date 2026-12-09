"""Browser-bound device authorization and server-side Microsoft sessions."""

import hashlib
import json
import secrets
import time

from .db import get_conn

SESSION_COOKIE = "bedrockvault_session"
FLOW_COOKIE = "bedrockvault_device"
SESSION_TTL = 30 * 24 * 60 * 60


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def start_flow(device_code: str, seconds: int) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with get_conn() as conn:
        conn.execute("DELETE FROM device_flows WHERE expires_at <= ?", (now,))
        conn.execute("INSERT INTO device_flows VALUES (?, ?, ?)", (digest(token), digest(device_code), now + seconds))
    return token


def check_flow(token: str, code: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM device_flows WHERE flow_id = ? AND code_digest = ? AND expires_at > ?",
            (digest(token), digest(code), int(time.time())),
        ).fetchone()
    return row is not None


def complete_flow(flow: str, code: str, previous: str, account: dict) -> str | None:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with get_conn() as conn:
        used = conn.execute(
            "DELETE FROM device_flows WHERE flow_id = ? AND code_digest = ? AND expires_at > ?",
            (digest(flow), digest(code), now),
        ).rowcount
        if not used:
            return None
        conn.execute("DELETE FROM account_sessions WHERE session_id = ? OR expires_at <= ?", (digest(previous), now))
        conn.execute(
            "INSERT INTO account_sessions VALUES (?, ?, ?, ?)",
            (digest(token), account["playfab_id"], json.dumps(account), now + SESSION_TTL),
        )
    return token


def get_account(session_id: str) -> dict | None:
    if not session_id:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT credentials FROM account_sessions WHERE session_id = ? AND expires_at > ?",
            (session_id, int(time.time())),
        ).fetchone()
    return json.loads(row["credentials"]) if row else None


def get_account_key(session_id: str) -> str | None:
    if not session_id:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT account_key FROM account_sessions WHERE session_id = ? AND expires_at > ?",
            (session_id, int(time.time())),
        ).fetchone()
    return row["account_key"] if row else None


def update_account(session_id: str, account: dict) -> bool:
    with get_conn() as conn:
        return bool(conn.execute(
            "UPDATE account_sessions SET credentials = ? WHERE session_id = ? AND account_key = ? AND expires_at > ?",
            (json.dumps(account), session_id, account["playfab_id"], int(time.time())),
        ).rowcount)


def get_profile_snapshot(session_id: str) -> tuple[float, dict] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT fetched_at, payload FROM session_profile_cache WHERE session_id = ?", (session_id,)
        ).fetchone()
    return (row["fetched_at"], json.loads(row["payload"])) if row else None


def save_profile_snapshot(session_id: str, fetched_at: float, payload: dict) -> bool:
    now = time.time()
    with get_conn() as conn:
        return bool(conn.execute(
            """
            INSERT INTO session_profile_cache(session_id, fetched_at, payload, checked_at)
            SELECT session_id, ?, ?, ? FROM account_sessions WHERE session_id = ? AND expires_at > ?
            ON CONFLICT(session_id) DO UPDATE SET fetched_at = excluded.fetched_at,
                payload = excluded.payload, checked_at = excluded.checked_at
            """,
            (fetched_at, json.dumps(payload), now, session_id, now),
        ).rowcount)


def reserve_profile_check(session_id: str, interval: float) -> bool:
    now = time.time()
    with get_conn() as conn:
        return bool(conn.execute(
            "UPDATE session_profile_cache SET checked_at = ? WHERE session_id = ? AND checked_at <= ?",
            (now, session_id, now - interval),
        ).rowcount)


def latest_session() -> str:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT session_id FROM account_sessions WHERE expires_at > ? ORDER BY expires_at DESC LIMIT 1",
            (int(time.time()),),
        ).fetchone()
    return row["session_id"] if row else ""


def end_session(session_id: str, flow: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM account_sessions WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM device_flows WHERE flow_id = ?", (digest(flow),))
