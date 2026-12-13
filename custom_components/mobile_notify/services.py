"""Actions of Mobile Notify."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import mimetypes
import secrets
from typing import Any
from urllib.parse import quote

import voluptuous as vol

from homeassistant.components import media_source
from homeassistant.components.media_player.browse_media import (
    async_process_play_media_url,
)
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.util import slugify

from .const import (
    DOMAIN,
    PLATFORM_ANDROID,
    PLATFORM_IOS,
    PLATFORM_UNKNOWN,
    PRIORITIES,
    SERVICE_CLEAR,
    SERVICE_SEND,
    VISIBILITIES,
)
from .payload import build_payload
from .snapshot import SnapshotStore, sign

_LOGGER = logging.getLogger(__name__)

_DEVICES = vol.All(cv.ensure_list, [cv.string], vol.Length(min=1))

_ACTION_SCHEMA = vol.Schema(
    {
        vol.Required("action"): cv.string,
        vol.Required("title"): cv.string,
        vol.Optional("uri"): cv.string,
        vol.Optional("text_input"): cv.boolean,
        vol.Optional("destructive"): cv.boolean,
        vol.Optional("authentication_required"): cv.boolean,
    },
    # Raw companion-app keys (behavior, activationMode, icon, …) are passed on as-is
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
        vol.Optional("send_text_first", default=False): cv.boolean,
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


@dataclass(frozen=True)
class MobileTarget:
    """A phone that can receive notifications."""

    name: str
    service: str
    platform: str


@callback
def async_setup_services(hass: HomeAssistant, store: SnapshotStore) -> None:
    """Register the actions."""

    async def handle_send(call: ServiceCall) -> None:
        options = dict(call.data)
        targets = _resolve_targets(hass, options["devices"])

        if not (options["send_text_first"] and _has_attachment(options)):
            attachment = await _async_resolve_attachment(hass, options, store)
            _raise_failures(
                await _async_dispatch(
                    hass,
                    call,
                    {t: build_payload(options, t.platform, attachment) for t in targets},
                )
            )
            return

        # Text first: the phone rings right away, the picture follows silently.
        # Both messages need the same tag so the second one replaces the first.
        options.setdefault("tag", f"mobile_notify_{secrets.token_hex(6)}")
        attachment_task = hass.async_create_task(
            _async_resolve_attachment(hass, options, store),
            "mobile_notify attachment",
            eager_start=True,
        )
        failed = await _async_dispatch(
            hass, call, {t: build_payload(options, t.platform, {}) for t in targets}
        )
        attachment = await attachment_task
        reached = [t for t in targets if t not in failed]
        failed |= await _async_dispatch(
            hass,
            call,
            {
                t: build_payload(options, t.platform, attachment, silent_update=True)
                for t in reached
            },
        )
        _raise_failures(failed)

    async def handle_clear(call: ServiceCall) -> None:
        targets = _resolve_targets(hass, call.data["devices"])
        payload = {"message": "clear_notification", "data": {"tag": call.data["tag"]}}
        _raise_failures(await _async_dispatch(hass, call, dict.fromkeys(targets, payload)))

    hass.services.async_register(DOMAIN, SERVICE_SEND, handle_send, SEND_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_CLEAR, handle_clear, CLEAR_SCHEMA)


# --------------------------------------------------------------------------- targets


def notify_service_name(device_name: str) -> str:
    """Service name exactly as the mobile_app legacy notify platform creates it."""
    return slugify(f"mobile_app_{device_name}")


def _resolve_targets(hass: HomeAssistant, devices: list[str]) -> list[MobileTarget]:
    """Map device ids (or notify service names) to companion app targets."""
    dev_reg = dr.async_get(hass)
    targets: list[MobileTarget] = []
    for ref in devices:
        if (device := dev_reg.async_get(ref)) is not None:
            target = _target_from_device(hass, device)
        elif (target_or_none := _target_from_service(hass, ref)) is not None:
            target = target_or_none
        else:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_device",
                translation_placeholders={"device": ref},
            )
        if target not in targets:
            targets.append(target)
    return targets


def _target_from_device(hass: HomeAssistant, device: dr.DeviceEntry) -> MobileTarget:
    label = device.name_by_user or device.name or device.id
    for entry_id in device.config_entries:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != "mobile_app":
            continue
        service = notify_service_name(entry.data.get("device_name", ""))
        if not hass.services.has_service("notify", service):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_notify_service",
                translation_placeholders={"device": label, "service": service},
            )
        return MobileTarget(label, service, _platform(entry.data))
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="not_mobile_app",
        translation_placeholders={"device": label},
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
        if notify_service_name(entry.data.get("device_name", "")) == service:
            platform = _platform(entry.data)
            break
    return MobileTarget(service, service, platform)


def _platform(data: Any) -> str:
    os_name = str(data.get("os_name", "")).lower()
    app_id = str(data.get("app_id", "")).lower()
    if "android" in os_name or "android" in app_id:
        return PLATFORM_ANDROID
    if os_name in ("ios", "ipados", "macos", "watchos") or "robbie" in app_id:
        return PLATFORM_IOS
    return PLATFORM_UNKNOWN


# --------------------------------------------------------------------------- send


async def _async_dispatch(
    hass: HomeAssistant,
    call: ServiceCall,
    payloads: dict[MobileTarget, dict[str, Any]],
) -> dict[MobileTarget, Exception]:
    """Send to all phones at once; return the phones that failed."""

    async def _one(target: MobileTarget, payload: dict[str, Any]) -> None:
        _LOGGER.debug("notify.%s <- %s", target.service, payload)
        await hass.services.async_call(
            "notify", target.service, payload, blocking=True, context=call.context
        )

    results = await asyncio.gather(
        *(_one(t, p) for t, p in payloads.items()), return_exceptions=True
    )
    return {
        target: result
        for target, result in zip(payloads, results, strict=True)
        if isinstance(result, Exception)
    }


def _raise_failures(failed: dict[MobileTarget, Exception]) -> None:
    if failed:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="send_failed",
            translation_placeholders={
                "errors": "; ".join(f"{t.name}: {err}" for t, err in failed.items())
            },
        )


def _has_attachment(options: dict[str, Any]) -> bool:
    return any(
        options.get(key) for key in ("image_entity", "media", "image_url", "video_url")
    )


async def _async_resolve_attachment(
    hass: HomeAssistant, options: dict[str, Any], store: SnapshotStore
) -> dict[str, str]:
    attachment: dict[str, str] = {}

    if entity_id := options.get("image_entity"):
        if entity_id.startswith("camera."):
            attachment["camera_entity"] = entity_id
        attachment["image"] = await _async_entity_image(
            hass, entity_id, store, freeze=options["snapshot"]
        )

    if media := options.get("media"):
        url, mime = await _async_resolve_media(hass, media)
        attachment["video" if mime.startswith("video/") else "image"] = url

    for field, kind in (("image_url", "image"), ("video_url", "video")):
        if link := options.get(field):
            attachment[kind] = str(link)

    return attachment


async def _async_entity_image(
    hass: HomeAssistant, entity_id: str, store: SnapshotStore, *, freeze: bool
) -> str:
    is_camera = entity_id.startswith("camera.")
    if freeze:
        try:
            content, content_type = await _async_get_image(hass, entity_id)
            return await store.async_save(content, content_type)
        except (HomeAssistantError, OSError) as err:
            # Never lose the notification because of the picture: fall back to live
            _LOGGER.warning(
                "Snapshot of %s failed (%s), sending live image instead", entity_id, err
            )
    if is_camera:
        # The companion apps authenticate camera_proxy themselves
        return f"/api/camera_proxy/{entity_id}"
    return sign(hass, f"/api/image_proxy/{entity_id}")


async def _async_get_image(hass: HomeAssistant, entity_id: str) -> tuple[bytes, str]:
    if entity_id.startswith("camera."):
        from homeassistant.components.camera import async_get_image  # noqa: PLC0415

        image = await async_get_image(hass, entity_id)
        return image.content, image.content_type

    component = hass.data.get("image")
    entity = component.get_entity(entity_id) if component else None
    if entity is None:
        raise HomeAssistantError(f"{entity_id} not found")
    content = await entity.async_image()
    if content is None:
        raise HomeAssistantError(f"{entity_id} has no image")
    return content, entity.content_type


async def _async_resolve_media(
    hass: HomeAssistant, media: dict[str, Any] | str
) -> tuple[str, str]:
    if isinstance(media, str):
        content_id, mime = media, ""
    else:
        content_id = str(media.get("media_content_id", ""))
        mime = str(media.get("media_content_type") or "")

    url = content_id
    if media_source.is_media_source_id(content_id):
        try:
            resolved = await media_source.async_resolve_media(hass, content_id, None)
        except HomeAssistantError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="media_failed",
                translation_placeholders={"media": content_id, "error": str(err)},
            ) from err
        url = resolved.url
        mime = resolved.mime_type or mime

    if "/" not in mime:
        mime = mimetypes.guess_type(url.split("?", 1)[0])[0] or "image/jpeg"

    if url.startswith("/") and "?" not in url:
        # Local path like /media/local/x.jpg: sign it so the phone may load it
        url = sign(hass, quote(url))
    else:
        url = async_process_play_media_url(hass, url, allow_relative_url=True)
    return url, mime
