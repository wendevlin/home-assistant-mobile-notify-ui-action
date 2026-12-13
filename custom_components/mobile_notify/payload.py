"""Build companion-app notification payloads from the action's fields."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from .const import PLATFORM_ANDROID, PLATFORM_IOS, PLATFORM_UNKNOWN

# Fields that are copied 1:1 into ``data`` when set.
_PASSTHROUGH = {
    # common
    "tag": "tag",
    "group": "group",
    # Android
    "channel": "channel",
    "notification_icon": "notification_icon",
    "icon_url": "icon_url",
    "visibility": "visibility",
    "sticky": "sticky",
    "persistent": "persistent",
    "alert_once": "alert_once",
    "car_ui": "car_ui",
    "vibration_pattern": "vibrationPattern",
    # iOS
    "subtitle": "subtitle",
}

_ANDROID_ONLY = {
    "channel",
    "notification_icon",
    "icon_url",
    "visibility",
    "sticky",
    "persistent",
    "alert_once",
    "car_ui",
    "vibrationPattern",
    "ttl",
    "priority",
    "timeout",
    "color",
    "clickAction",
}
_IOS_ONLY = {"subtitle", "push", "url", "entity_id"}

_IOS_INTERRUPTION = {
    "low": "passive",
    "normal": "active",
    "high": "time-sensitive",
    "critical": "critical",
}


def deep_merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge ``extra`` into a copy of ``base``."""
    result = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _rgb_to_hex(rgb: list[int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(int(c) for c in rgb))


_ACTION_KEYS = {"authentication_required": "authenticationRequired"}


def _clean_actions(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned = []
    for action in actions:
        item: dict[str, Any] = {}
        for key, value in action.items():
            if value in (None, "", []):
                continue
            if key == "text_input":
                if value:
                    item["behavior"] = "textInput"
                continue
            item[_ACTION_KEYS.get(key, key)] = value
        if item.get("action") and item.get("title"):
            cleaned.append(item)
    return cleaned


def build_payload(
    options: dict[str, Any],
    platform: str,
    attachment: dict[str, str],
    *,
    silent_update: bool = False,
) -> dict[str, Any]:
    """Return the service data for ``notify.mobile_app_*``.

    ``attachment`` holds already-resolved URLs: image, video, camera_entity.
    ``silent_update`` replaces a notification that is already shown (same tag)
    without a second sound or vibration.
    """
    is_android = platform in (PLATFORM_ANDROID, PLATFORM_UNKNOWN)
    is_ios = platform in (PLATFORM_IOS, PLATFORM_UNKNOWN)

    data: dict[str, Any] = {}

    for field, key in _PASSTHROUGH.items():
        value = options.get(field)
        if value not in (None, ""):
            data[key] = value

    # Attachments
    if url := attachment.get("image"):
        data["image"] = url
    if url := attachment.get("video"):
        data["video"] = url
    if (camera := attachment.get("camera_entity")) and options.get("ios_live_view"):
        data["entity_id"] = camera

    # Tap action
    if click := options.get("url"):
        data["url"] = click  # iOS
        data["clickAction"] = click  # Android

    # Priority
    priority = options.get("priority", "normal")
    if is_android:
        if priority in ("high", "critical"):
            data["priority"] = "high"
            data["ttl"] = 0
        if priority == "critical" and "channel" not in data:
            # Special channel: alarm stream, bypasses Do-Not-Disturb
            data["channel"] = "alarm_stream"
    if is_ios:
        push: dict[str, Any] = {"interruption-level": _IOS_INTERRUPTION[priority]}
        sound = options.get("sound")
        if priority == "critical":
            push["sound"] = {
                "name": sound or "default",
                "critical": 1,
                "volume": options.get("critical_volume", 1.0),
            }
        elif sound:
            push["sound"] = sound
        if silent_update:
            # iOS has no alert_once: passive + no sound replaces it quietly
            push = {"interruption-level": "passive", "sound": "none"}
        if options.get("badge") is not None:
            push["badge"] = int(options["badge"])
        data["push"] = push

    if silent_update and is_android:
        data["alert_once"] = True

    if options.get("ttl") is not None:
        data["ttl"] = int(options["ttl"])

    timeout = options.get("timeout")
    if isinstance(timeout, timedelta) and timeout.total_seconds() > 0:
        data["timeout"] = int(timeout.total_seconds())

    if color := options.get("color"):
        data["color"] = _rgb_to_hex(color)

    if (actions := options.get("actions")) and (cleaned := _clean_actions(actions)):
        data["actions"] = cleaned

    # Drop keys the target platform does not understand (keeps payload tidy)
    if platform == PLATFORM_IOS:
        data = {k: v for k, v in data.items() if k not in _ANDROID_ONLY}
    elif platform == PLATFORM_ANDROID:
        data = {k: v for k, v in data.items() if k not in _IOS_ONLY}

    # Raw data always wins
    if extra := options.get("data"):
        data = deep_merge(data, extra)

    payload: dict[str, Any] = {"message": options["message"]}
    if title := options.get("title"):
        payload["title"] = title
    if data:
        payload["data"] = data
    return payload
