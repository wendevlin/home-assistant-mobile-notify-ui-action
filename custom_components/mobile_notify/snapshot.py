"""Store frozen camera/image snapshots and serve them via an authenticated view."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import secrets
import time

from aiohttp import web

from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView

from .const import SNAPSHOT_DIR, SNAPSHOT_RETENTION, SNAPSHOT_URL

_NAME = re.compile(r"^[a-f0-9]{32}\.(jpg|png|gif|webp)$")
_EXTENSIONS = {"image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}


def sign(hass: HomeAssistant, path: str) -> str:
    """Sign a path with the content user, so the link survives token revocation."""
    return async_sign_path(hass, path, SNAPSHOT_RETENTION, use_content_user=True)


class SnapshotStore:
    """Snapshot files in <config>/.mobile_notify_snapshots."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self.path = Path(hass.config.path(SNAPSHOT_DIR))

    def async_register_view(self) -> None:
        """Register the HTTP view."""
        self._hass.http.register_view(SnapshotView(self.path))

    async def async_save(self, content: bytes, content_type: str | None) -> str:
        """Save a picture and return a signed relative URL for it."""
        mime = (content_type or "").split(";")[0].strip()
        name = f"{secrets.token_hex(16)}{_EXTENSIONS.get(mime, '.jpg')}"
        await self._hass.async_add_executor_job(self._write, name, content)
        return sign(self._hass, f"{SNAPSHOT_URL}/{name}")

    async def async_cleanup(self, _now: datetime | None = None) -> None:
        """Delete snapshots older than the retention time."""
        await self._hass.async_add_executor_job(self._cleanup)

    def _write(self, name: str, content: bytes) -> None:
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / name).write_bytes(content)

    def _cleanup(self) -> None:
        if not self.path.is_dir():
            return
        cutoff = time.time() - SNAPSHOT_RETENTION.total_seconds()
        for file in self.path.iterdir():
            try:
                if file.is_file() and file.stat().st_mtime < cutoff:
                    file.unlink()
            except OSError:
                pass


class SnapshotView(HomeAssistantView):
    """Serve snapshots. Requires auth (normally a signed URL)."""

    url = SNAPSHOT_URL + "/{filename}"
    name = "api:mobile_notify:snapshot"
    requires_auth = True

    def __init__(self, path: Path) -> None:
        """Initialize."""
        self._path = path

    async def get(self, request: web.Request, filename: str) -> web.StreamResponse:
        """Return a snapshot file."""
        if not _NAME.match(filename):
            return web.Response(status=404)
        file = self._path / filename
        if not await request.app[KEY_HASS].async_add_executor_job(file.is_file):
            return web.Response(status=404)
        return web.FileResponse(
            file, headers={"Cache-Control": "private, max-age=86400"}
        )
