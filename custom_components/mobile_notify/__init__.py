"""Mobile Notify: one UI-friendly action for Home Assistant companion app notifications."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import mimetypes
from pathlib import Path
import re
import secrets
import time
from typing import Any

from aiohttp import web
import voluptuous as vol

from homeassistant.components import media_source
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.components.media_player.browse_media import (
    async_process_play_media_url,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import slugify

from .const import (
    DOMAIN,
    PLATFORM_ANDROID,
    PLATFORM_IOS,
    PLATFORM_UNKNOWN,
    PRIORITIES,
    SERVICE_CLEAR,
    SERVICE_SEND,
    SNAPSHOT_DIR,
    SNAPSHOT_RETENTION,
    SNAPSHOT_URL,
    VISIBILITIES,
)
from .payload import build_payload

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_DEVICES = vol.All(cv.ensure_list, [cv.string], vol.Length(min=1))

_ACTION_SCHEMA = vol.Schema(
    {
        vol.Required("action"): cv.string,
        vol.Required("title"): cv.string,
        vol.Optional("uri"): cv.string,
        vol.Optional("behavior"): cv.string,
        vol.Optional("destructive"): cv.boolean,
        vol.Optional("authenticationRequired"): cv.boolean,
        vol.Optional("activationMode"): cv.string,
        vol.Optional("icon"): cv.string,
    },
    extra=vol.ALLOW_EXTRA,
)

SEND_SCHEMA = vol.Schema(
    {
        vol.Required("devices"): _DEVICES,
        vol.Required("message"): cv.string,
        vol.Optional("title"): cv.string,
        vol.Optional("subtitle"): cv.string,
        # attachment
        vol.Optional("image_entity"): cv.entity_domain(["camera", "image"]),
        vol.Optional("snapshot", default=True): cv.boolean,
        vol.Optional("ios_live_view", default=False): cv.boolean,
        vol.Optional("media"): vol.Any(dict, cv.string),
        vol.Optional("image_url"): cv.string,
        vol.Optional("video_url"): cv.string,
        # behaviour
        vol.Optional("priority", default="normal"): vol.In(PRIORITIES),
        vol.Optional("ttl"): vol.All(vol.Coerce(int), vol.Range(min=0)),
        vol.Optional("tag"): cv.string,
        vol.Optional("group"): cv.string,
        vol.Optional("url"): cv.string,
        vol.Optional("timeout"): cv.time_period,
        vol.Optional("actions"): vol.All(cv.ensure_list, [_ACTION_SCHEMA]),
        # Android
        vol.Optional("channel"): cv.string,
        vol.Optional("sticky"): cv.boolean,
        vol.Optional("persistent"): cv.boolean,
        vol.Optional("alert_once"): cv.boolean,
        vol.Optional("car_ui"): cv.boolean,
        vol.Optional("visibility"): vol.In(VISIBILITIES),
        vol.Optional("color"): vol.All(
            vol.ExactSequence((cv.byte, cv.byte, cv.byte)), list
        ),
        vol.Optional("notification_icon"): cv.icon,
        vol.Optional("icon_url"): cv.string,
        vol.Optional("vibration_pattern"): cv.string,
        # iOS
        vol.Optional("sound"): cv.string,
        vol.Optional("badge"): vol.All(vol.Coerce(int), vol.Range(min=0)),
        vol.Optional("critical_volume"): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=1)
        ),
        # expert
        vol.Optional("data"): dict,
    }
)

CLEAR_SCHEMA = vol.Schema(
    {
        vol.Required("devices"): _DEVICES,
        vol.Required("tag"): cv.string,
    }
)

_SNAPSHOT_NAME = re.compile(r"^[a-f0-9]{32}\.(jpg|jpeg|png|gif|webp)$")


@dataclass(frozen=True)
class MobileTarget:
    """A phone that can receive notifications."""

    name: str
    service: str
    platform: str


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions and the snapshot view."""
    snapshot_dir = Path(hass.config.path(SNAPSHOT_DIR))
    hass.http.register_view(SnapshotView(snapshot_dir))

    async def handle_send(call: ServiceCall) -> None:
        await _async_send(hass, call, snapshot_dir)

    async def handle_clear(call: ServiceCall) -> None:
        targets = _resolve_targets(hass, call.data["devices"])
        await _async_dispatch(
            hass,
            call,
            {
                t: {"message": "clear_notification", "data": {"tag": call.data["tag"]}}
                for t in targets
            },
        )

    hass.services.async_register(DOMAIN, SERVICE_SEND, handle_send, SEND_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_CLEAR, handle_clear, CLEAR_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Nothing to set up per entry; the actions live in async_setup."""
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload entry."""
    return True


# --------------------------------------------------------------------------- targets


def _resolve_targets(hass: HomeAssistant, devices: list[str]) -> list[MobileTarget]:
    """Map device ids (or notify service names) to companion app targets."""
    dev_reg = dr.async_get(hass)
    targets: list[MobileTarget] = []
    for ref in devices:
        target = _target_from_device(hass, dev_reg, ref) or _target_from_service(
            hass, ref
        )
        if target is None:
            raise ServiceValidationError(
                f"'{ref}' is not a mobile app device or notify service",
                translation_domain=DOMAIN,
                translation_key="unknown_device",
                translation_placeholders={"device": ref},
            )
        if target not in targets:
            targets.append(target)
    return targets


def _target_from_device(
    hass: HomeAssistant, dev_reg: dr.DeviceRegistry, device_id: str
) -> MobileTarget | None:
    if (device := dev_reg.async_get(device_id)) is None:
        return None
    for entry_id in device.config_entries:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != "mobile_app":
            continue
        device_name = entry.data.get("device_name", "")
        service = f"mobile_app_{slugify(device_name)}"
        label = device.name_by_user or device.name or device_name
        if not hass.services.has_service("notify", service):
            raise ServiceValidationError(
                f"{label}: notify.{service} not found (push notifications disabled?)",
                translation_domain=DOMAIN,
                translation_key="no_notify_service",
                translation_placeholders={"device": label, "service": service},
            )
        return MobileTarget(label, service, _platform(entry.data))
    raise ServiceValidationError(
        f"{device.name} is not a mobile app device",
        translation_domain=DOMAIN,
        translation_key="not_mobile_app",
        translation_placeholders={"device": device.name_by_user or device.name or ""},
    )


def _target_from_service(hass: HomeAssistant, ref: str) -> MobileTarget | None:
    """Allow 'notify.mobile_app_x' / 'mobile_app_x' in YAML and templates."""
    service = ref.removeprefix("notify.")
    if not service.startswith("mobile_app_") or not hass.services.has_service(
        "notify", service
    ):
        return None
    platform = PLATFORM_UNKNOWN
    for entry in hass.config_entries.async_entries("mobile_app"):
        if f"mobile_app_{slugify(entry.data.get('device_name', ''))}" == service:
            platform = _platform(entry.data)
            break
    return MobileTarget(service, service, platform)


def _platform(data: dict[str, Any]) -> str:
    os_name = str(data.get("os_name", "")).lower()
    app_id = str(data.get("app_id", "")).lower()
    if "android" in os_name or "android" in app_id:
        return PLATFORM_ANDROID
    if os_name in ("ios", "ipados", "macos", "watchos") or "robbie" in app_id:
        return PLATFORM_IOS
    return PLATFORM_UNKNOWN


# --------------------------------------------------------------------------- send


async def _async_send(
    hass: HomeAssistant, call: ServiceCall, snapshot_dir: Path
) -> None:
    options = dict(call.data)
    targets = _resolve_targets(hass, options["devices"])
    attachment = await _async_resolve_attachment(hass, options, snapshot_dir)

    await _async_dispatch(
        hass,
        call,
        {t: build_payload(options, t.platform, attachment) for t in targets},
    )


async def _async_dispatch(
    hass: HomeAssistant, call: ServiceCall, payloads: dict[MobileTarget, dict]
) -> None:
    async def _one(target: MobileTarget, payload: dict) -> None:
        _LOGGER.debug("notify.%s <- %s", target.service, payload)
        await hass.services.async_call(
            "notify", target.service, payload, blocking=True, context=call.context
        )

    results = await asyncio.gather(
        *(_one(t, p) for t, p in payloads.items()), return_exceptions=True
    )
    failed = [
        f"{target.name}: {result}"
        for target, result in zip(payloads, results, strict=True)
        if isinstance(result, BaseException)
    ]
    if failed:
        raise HomeAssistantError(
            "Sending failed for " + "; ".join(failed),
            translation_domain=DOMAIN,
            translation_key="send_failed",
            translation_placeholders={"errors": "; ".join(failed)},
        )


async def _async_resolve_attachment(
    hass: HomeAssistant, options: dict[str, Any], snapshot_dir: Path
) -> dict[str, str]:
    attachment: dict[str, str] = {}

    if entity_id := options.get("image_entity"):
        domain = entity_id.split(".", 1)[0]
        if domain == "camera":
            attachment["camera_entity"] = entity_id
        if options.get("snapshot", True):
            attachment["image"] = await _async_snapshot(hass, entity_id, snapshot_dir)
        elif domain == "camera":
            # The companion apps authenticate camera_proxy themselves
            attachment["image"] = f"/api/camera_proxy/{entity_id}"
        else:
            attachment["image"] = _sign(hass, f"/api/image_proxy/{entity_id}")

    if media := options.get("media"):
        url, mime = await _async_resolve_media(hass, media)
        attachment["video" if mime.startswith("video/") else "image"] = url

    if url := options.get("image_url"):
        attachment["image"] = url
    if url := options.get("video_url"):
        attachment["video"] = url

    return attachment


async def _async_resolve_media(
    hass: HomeAssistant, media: dict[str, Any] | str
) -> tuple[str, str]:
    if isinstance(media, str):
        content_id, content_type = media, ""
    else:
        content_id = media.get("media_content_id", "")
        content_type = media.get("media_content_type", "") or ""

    mime = content_type
    if media_source.is_media_source_id(content_id):
        try:
            resolved = await media_source.async_resolve_media(hass, content_id, None)
        except Exception as err:  # noqa: BLE001
            raise ServiceValidationError(
                f"Cannot resolve media {content_id}: {err}",
                translation_domain=DOMAIN,
                translation_key="media_failed",
                translation_placeholders={"media": content_id, "error": str(err)},
            ) from err
        url = resolved.url
        mime = resolved.mime_type or mime
    else:
        url = content_id

    if not mime or "/" not in mime:
        mime = mimetypes.guess_type(url.split("?", 1)[0])[0] or "image/jpeg"

    # Sign relative HA URLs (e.g. /media/local/...) so the phone can load them
    url = async_process_play_media_url(hass, url, allow_relative_url=True)
    return url, mime


def _sign(hass: HomeAssistant, path: str) -> str:
    return async_sign_path(hass, path, SNAPSHOT_RETENTION)


async def _async_snapshot(
    hass: HomeAssistant, entity_id: str, snapshot_dir: Path
) -> str:
    """Freeze the current picture so the phone shows *this* moment."""
    try:
        content, content_type = await _async_get_image(hass, entity_id)
    except HomeAssistantError:
        raise
    except Exception as err:  # noqa: BLE001
        raise HomeAssistantError(
            f"Could not get image from {entity_id}: {err}",
            translation_domain=DOMAIN,
            translation_key="snapshot_failed",
            translation_placeholders={"entity": entity_id, "error": str(err)},
        ) from err

    ext = {
        "image/png": ".png",
        "image/gif": ".gif",
        "image/webp": ".webp",
    }.get((content_type or "").split(";")[0].strip(), ".jpg")
    name = f"{secrets.token_hex(16)}{ext}"
    await hass.async_add_executor_job(_write_snapshot, snapshot_dir, name, content)
    return _sign(hass, f"{SNAPSHOT_URL}/{name}")


async def _async_get_image(hass: HomeAssistant, entity_id: str) -> tuple[bytes, str]:
    domain = entity_id.split(".", 1)[0]
    if domain == "camera":
        from homeassistant.components.camera import async_get_image  # noqa: PLC0415

        image = await async_get_image(hass, entity_id)
        return image.content, image.content_type

    component = hass.data.get("image")
    entity = component.get_entity(entity_id) if component else None
    if entity is None:
        raise HomeAssistantError(f"Image entity {entity_id} not found")
    content = await entity.async_image()
    if content is None:
        raise HomeAssistantError(f"{entity_id} has no image")
    return content, entity.content_type


def _write_snapshot(snapshot_dir: Path, name: str, content: bytes) -> None:
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    (snapshot_dir / name).write_bytes(content)
    cutoff = time.time() - SNAPSHOT_RETENTION.total_seconds()
    for file in snapshot_dir.iterdir():
        try:
            if file.is_file() and file.stat().st_mtime < cutoff:
                file.unlink()
        except OSError:
            pass


class SnapshotView(HomeAssistantView):
    """Serve frozen snapshots (authenticated, normally via signed URL)."""

    url = SNAPSHOT_URL + "/{filename}"
    name = "api:mobile_notify:snapshot"
    requires_auth = True

    def __init__(self, snapshot_dir: Path) -> None:
        """Initialize."""
        self._dir = snapshot_dir

    async def get(self, request: web.Request, filename: str) -> web.StreamResponse:
        """Return a snapshot file."""
        if not _SNAPSHOT_NAME.match(filename):
            return web.Response(status=404)
        path = self._dir / filename
        if not await request.app["hass"].async_add_executor_job(path.is_file):
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})

