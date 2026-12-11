import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import netguard
from .logging_config import get_logger

log = get_logger("settings")

SERVICES = ("asr", "sentence", "translate")
FIELDS = ("kind", "base_url", "api_key", "model", "api_flavor", "auth_style", "aligner", "config_source")
GLOBAL = 0


def mask_key(key: str) -> str:
    return f"{key[:3]}…{key[-4:]}" if len(key) > 8 else "…"


class SettingsStore:
    """Provider settings are selected as a whole to keep credentials with their endpoint."""

    def __init__(self, path: str | Path, policy: netguard.Policy | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.policy = policy or netguard.Policy.empty()
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _db(self):
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def init_db(self) -> None:
        with self._db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS provider_settings (
                    user_id INTEGER NOT NULL,
                    service TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT '',
                    base_url TEXT NOT NULL DEFAULT '',
                    api_key TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    api_flavor TEXT NOT NULL DEFAULT '',
                    auth_style TEXT NOT NULL DEFAULT '',
                    aligner TEXT NOT NULL DEFAULT '',
                    config_source TEXT NOT NULL DEFAULT 'auto',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, service)
                );
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(provider_settings)")}
            if "config_source" not in columns:
                db.execute("ALTER TABLE provider_settings ADD COLUMN config_source TEXT NOT NULL DEFAULT 'auto'")

    def put(self, user_id: int, service: str, values: dict, *, allow_private: bool = False) -> None:
        if service not in SERVICES:
            raise ValueError(f"unknown service: {service}")
        unknown = set(values) - set(FIELDS)
        if unknown:
            raise ValueError(f"unknown settings fields: {sorted(unknown)}")
        base_url = str(values.get("base_url", "") or "").strip()
        if base_url:
            self.policy.require_provider_write(base_url, allow_private=allow_private)
        stamp = datetime.now(timezone.utc).isoformat()
        row = [str(values.get(name, "") or "") for name in FIELDS]
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO provider_settings"
                f" (user_id, service, {', '.join(FIELDS)}, updated_at)"
                f" VALUES (?, ?, {', '.join('?' for _ in FIELDS)}, ?)",
                (user_id, service, *row, stamp),
            )

    def get(self, user_id: int, service: str) -> sqlite3.Row | None:
        with self._db() as db:
            return db.execute(
                "SELECT * FROM provider_settings WHERE user_id = ? AND service = ?",
                (user_id, service),
            ).fetchone()

    def resolve(self, user_id: int, service: str) -> dict | None:
        own = self.get(user_id, service)
        shared = self.get(GLOBAL, service)
        if own is not None and own["config_source"] == "shared":
            selected = shared
        elif own is not None and own["config_source"] == "personal":
            selected = own
        else:
            selected = own if own is not None and any(own[name] for name in FIELDS if name != "config_source") else shared
        if selected is None:
            return None
        result = {name: selected[name] for name in FIELDS if name != "config_source" and selected[name]} or None
        if result is None:
            return None
        base_url = result.get("base_url", "")
        if base_url and not self.policy.allows_provider(base_url):
            log.warning("provider host is not allowed service=%s", service)
            return None
        return result
