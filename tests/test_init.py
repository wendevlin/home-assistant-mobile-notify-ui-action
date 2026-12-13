"""Tests for Mobile Notify."""

from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components.camera import Image
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component

from custom_components.mobile_notify.const import DOMAIN


def _phone(hass, name, os_name, app_id):
    entry = MockConfigEntry(
        domain="mobile_app",
        data={"device_name": name, "os_name": os_name, "app_id": app_id},
    )
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mobile_app", name)}, name=name
    )
    return device.id


@pytest.fixture
async def setup(hass: HomeAssistant):
    await async_setup_component(hass, "http", {})
    pixel = _phone(hass, "Pixel 8", "Android", "io.homeassistant.companion.android")
    iphone = _phone(hass, "Anna's iPhone", "iOS", "io.robbie.HomeAssistant")
    calls = []
    for svc in ("mobile_app_pixel_8", "mobile_app_anna_s_iphone"):
        hass.services.async_register("notify", svc, calls.append)
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return pixel, iphone, calls


ACTIONS = [
    {"action": "OPEN", "title": "Öffnen", "authenticationRequired": True},
    {"action": "REPLY", "title": "Antwort", "behavior": "textInput"},
]


def _by_service(calls):
    return {c.service: c.data for c in calls}


async def test_send_basic_priority(hass: HomeAssistant, setup) -> None:
    pixel, iphone, calls = setup
    await hass.services.async_call(
        DOMAIN,
        "send",
        {
            "devices": [pixel, iphone],
            "title": "Tür",
            "message": "Klingel",
            "priority": "critical",
            "tag": "door",
            "url": "/lovelace/cams",
            "timeout": {"minutes": 5},
            "color": [255, 0, 0],
            "actions": [
                {"action": "OPEN", "title": "Öffnen", "authentication_required": True},
                {"action": "REPLY", "title": "Antwort", "text_input": True},
                {"action": "", "title": "x"},
            ],
        },
        blocking=True,
    )
    res = _by_service(calls)
    android = res["mobile_app_pixel_8"]
    ios = res["mobile_app_anna_s_iphone"]
    assert android["message"] == "Klingel" and android["title"] == "Tür"
    assert android["data"] == {
        "tag": "door",
        "clickAction": "/lovelace/cams",
        "priority": "high",
        "ttl": 0,
        "channel": "alarm_stream",
        "timeout": 300,
        "color": "#ff0000",
        "actions": ACTIONS,
    }
    assert ios["data"] == {
        "tag": "door",
        "url": "/lovelace/cams",
        "push": {
            "interruption-level": "critical",
            "sound": {"name": "default", "critical": 1, "volume": 1.0},
        },
        "actions": ACTIONS,
    }


async def test_ttl_override_and_raw_data(hass: HomeAssistant, setup) -> None:
    pixel, _, calls = setup
    await hass.services.async_call(
        DOMAIN,
        "send",
        {
            "devices": [pixel],
            "message": "m",
            "priority": "high",
            "ttl": 60,
            "data": {"ttl": 30, "foo": "bar"},
        },
        blocking=True,
    )
    assert calls[0].data["data"] == {"priority": "high", "ttl": 30, "foo": "bar"}


async def test_snapshot_camera(
    hass: HomeAssistant, setup, hass_client, hass_client_no_auth
) -> None:
    pixel, iphone, calls = setup
    with patch(
        "homeassistant.components.camera.async_get_image",
        return_value=Image("image/jpeg", b"JPEGDATA"),
    ):
        await hass.services.async_call(
            DOMAIN,
            "send",
            {
                "devices": [pixel, iphone],
                "message": "m",
                "image_entity": "camera.door",
                "ios_live_view": True,
            },
            blocking=True,
        )
    res = _by_service(calls)
    url = res["mobile_app_pixel_8"]["data"]["image"]
    assert url.startswith("/api/mobile_notify/snapshot/") and "authSig=" in url
    assert res["mobile_app_anna_s_iphone"]["data"]["image"] == url
    assert res["mobile_app_anna_s_iphone"]["data"]["entity_id"] == "camera.door"
    assert "entity_id" not in res["mobile_app_pixel_8"]["data"]

    client = await hass_client()
    resp = await client.get(url)
    assert resp.status == 200
    assert await resp.read() == b"JPEGDATA"
    # path traversal / unknown names
    resp = await client.get("/api/mobile_notify/snapshot/..%2Fsecrets.yaml")
    assert resp.status in (400, 404)
    resp = await client.get("/api/mobile_notify/snapshot/abc.jpg")
    assert resp.status == 404
    # unauthenticated without signature
    resp = await (await hass_client_no_auth()).get(url.split("?")[0])
    assert resp.status == 401


async def test_camera_live_no_snapshot(hass: HomeAssistant, setup) -> None:
    pixel, _, calls = setup
    await hass.services.async_call(
        DOMAIN,
        "send",
        {"devices": [pixel], "message": "m", "image_entity": "camera.door", "snapshot": False},
        blocking=True,
    )
    assert calls[0].data["data"]["image"] == "/api/camera_proxy/camera.door"


async def test_media_source(hass: HomeAssistant, setup) -> None:
    pixel, _, calls = setup
    from homeassistant.components.media_source import PlayMedia

    with patch(
        "homeassistant.components.media_source.async_resolve_media",
        return_value=PlayMedia("/media/local/clip.mp4", "video/mp4"),
    ):
        await hass.services.async_call(
            DOMAIN,
            "send",
            {
                "devices": [pixel],
                "message": "m",
                "media": {
                    "media_content_id": "media-source://media_source/local/clip.mp4",
                    "media_content_type": "video/mp4",
                },
            },
            blocking=True,
        )
    video = calls[0].data["data"]["video"]
    assert video.startswith("/media/local/clip.mp4?authSig=")


async def test_service_name_target_and_clear(hass: HomeAssistant, setup) -> None:
    _, _, calls = setup
    await hass.services.async_call(
        DOMAIN,
        "clear",
        {"devices": ["notify.mobile_app_pixel_8"], "tag": "door"},
        blocking=True,
    )
    assert calls[0].service == "mobile_app_pixel_8"
    assert calls[0].data == {"message": "clear_notification", "data": {"tag": "door"}}


async def test_bad_device(hass: HomeAssistant, setup) -> None:
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "send", {"devices": ["nope"], "message": "m"}, blocking=True
        )


async def test_services_yaml_valid(hass: HomeAssistant) -> None:
    """services.yaml must pass Home Assistant's own schema (incl. selectors)."""
    from pathlib import Path

    from homeassistant.helpers.service import _SERVICES_SCHEMA
    from homeassistant.util.yaml import load_yaml

    path = Path(__file__).parent.parent / "custom_components/mobile_notify/services.yaml"
    data = _SERVICES_SCHEMA(load_yaml(str(path)))
    assert "priority" in data["send"]["fields"]["behavior"]["fields"]


async def test_translations(hass: HomeAssistant, setup) -> None:
    from homeassistant.helpers.translation import async_get_translations

    de = await async_get_translations(hass, "de", "services", [DOMAIN])
    assert de[f"component.{DOMAIN}.services.send.name"] == "Benachrichtigung an Handys senden"
    assert f"component.{DOMAIN}.services.send.sections.attachment.name" in de
    de_sel = await async_get_translations(hass, "de", "selector", [DOMAIN])
    assert de_sel[f"component.{DOMAIN}.selector.priority.options.critical"].startswith("Kritisch")


async def test_snapshot_failure_falls_back_to_live(hass: HomeAssistant, setup) -> None:
    from homeassistant.exceptions import HomeAssistantError

    pixel, _, calls = setup
    with patch(
        "homeassistant.components.camera.async_get_image",
        side_effect=HomeAssistantError("camera offline"),
    ):
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"devices": [pixel], "message": "m", "image_entity": "camera.door"},
            blocking=True,
        )
    assert calls[0].data["data"]["image"] == "/api/camera_proxy/camera.door"


async def test_image_entity(hass: HomeAssistant, setup) -> None:
    from unittest.mock import AsyncMock, MagicMock

    pixel, _, calls = setup
    entity = MagicMock(content_type="image/png")
    entity.async_image = AsyncMock(return_value=b"PNG")
    hass.data["image"] = MagicMock(get_entity=MagicMock(return_value=entity))
    await hass.services.async_call(
        DOMAIN,
        "send",
        {"devices": [pixel], "message": "m", "image_entity": "image.map"},
        blocking=True,
    )
    assert ".png?authSig=" in calls[0].data["data"]["image"]

    # no picture -> signed image_proxy link
    entity.async_image = AsyncMock(return_value=None)
    await hass.services.async_call(
        DOMAIN,
        "send",
        {"devices": [pixel], "message": "m", "image_entity": "image.map"},
        blocking=True,
    )
    assert calls[1].data["data"]["image"].startswith("/api/image_proxy/image.map?authSig=")

    # unknown entity, no snapshot
    hass.data["image"] = MagicMock(get_entity=MagicMock(return_value=None))
    await hass.services.async_call(
        DOMAIN,
        "send",
        {"devices": [pixel], "message": "m", "image_entity": "image.gone"},
        blocking=True,
    )
    assert calls[2].data["data"]["image"].startswith("/api/image_proxy/image.gone?")


async def test_urls_and_unknown_platform(hass: HomeAssistant, setup) -> None:
    _, _, calls = setup
    hass.services.async_register("notify", "mobile_app_tablet", calls.append)
    await hass.services.async_call(
        DOMAIN,
        "send",
        {
            "devices": ["mobile_app_tablet"],
            "message": "m",
            "image_url": "https://example.com/a.jpg",
            "video_url": "https://example.com/a.mp4",
            "media": "/media/local/my pic.jpg",
            "priority": "high",
        },
        blocking=True,
    )
    data = calls[0].data["data"]
    # platform unknown -> fields for both apps
    assert data["priority"] == "high" and data["push"]["interruption-level"] == "time-sensitive"
    assert data["image"] == "https://example.com/a.jpg"
    assert data["video"] == "https://example.com/a.mp4"


async def test_media_signing(hass: HomeAssistant, setup) -> None:
    pixel, _, calls = setup
    await hass.services.async_call(
        DOMAIN,
        "send",
        {"devices": [pixel], "message": "m", "media": "/media/local/my pic.jpg"},
        blocking=True,
    )
    image = calls[0].data["data"]["image"]
    assert image.startswith("/media/local/my") and "?authSig=" in image


async def test_media_unresolvable(hass: HomeAssistant, setup) -> None:
    from homeassistant.components.media_source import Unresolvable

    pixel, _, _ = setup
    with (
        patch(
            "homeassistant.components.media_source.async_resolve_media",
            side_effect=Unresolvable("nope"),
        ),
        pytest.raises(ServiceValidationError) as err,
    ):
        await hass.services.async_call(
            DOMAIN,
            "send",
            {
                "devices": [pixel],
                "message": "m",
                "media": {"media_content_id": "media-source://media_source/local/x.jpg"},
            },
            blocking=True,
        )
    assert err.value.translation_key == "media_failed"


async def test_not_mobile_app_and_no_push(hass: HomeAssistant, setup) -> None:
    other = MockConfigEntry(domain="hue")
    other.add_to_hass(hass)
    lamp = dr.async_get(hass).async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("hue", "1")}, name="Lamp"
    )
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "send", {"devices": [lamp.id], "message": "m"}, blocking=True
        )
    assert err.value.translation_key == "not_mobile_app"

    nopush = _phone(hass, "Old Phone", "Android", "x")
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "send", {"devices": [nopush], "message": "m"}, blocking=True
        )
    assert err.value.translation_key == "no_notify_service"


async def test_send_failure(hass: HomeAssistant, setup) -> None:
    from homeassistant.exceptions import HomeAssistantError

    pixel, iphone, calls = setup

    def boom(call):
        raise HomeAssistantError("push rate limit")

    hass.services.async_register("notify", "mobile_app_pixel_8", boom)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN, "send", {"devices": [pixel, iphone], "message": "m"}, blocking=True
        )
    assert err.value.translation_key == "send_failed"
    assert "Pixel 8: push rate limit" in str(err.value.translation_placeholders)
    # the other phone still got it
    assert [c.service for c in calls] == ["mobile_app_anna_s_iphone"]


async def test_cleanup(hass: HomeAssistant, setup) -> None:
    import os
    import time

    store = hass.data[DOMAIN]
    await store.async_cleanup()  # dir does not exist yet
    await store.async_save(b"x", "image/jpeg")
    old = await store.async_save(b"y", "image/webp")
    old_file = store.path / old.split("/")[-1].split("?")[0]
    os.utime(old_file, (time.time() - 3 * 86400,) * 2)
    await store.async_cleanup()
    assert not old_file.exists()
    assert len(list(store.path.iterdir())) == 1


async def test_ios_sound_badge_merge(hass: HomeAssistant, setup) -> None:
    _, iphone, calls = setup
    await hass.services.async_call(
        DOMAIN,
        "send",
        {
            "devices": [iphone],
            "message": "m",
            "sound": "Doorbell.caf",
            "badge": 3,
            "channel": "ignored on ios",
            "data": {"push": {"category": "camera"}},
        },
        blocking=True,
    )
    assert calls[0].data["data"] == {
        "push": {
            "interruption-level": "active",
            "sound": "Doorbell.caf",
            "badge": 3,
            "category": "camera",
        }
    }


async def test_send_text_first(hass: HomeAssistant, setup) -> None:
    pixel, iphone, calls = setup
    with patch(
        "homeassistant.components.camera.async_get_image",
        return_value=Image("image/jpeg", b"JPEGDATA"),
    ):
        await hass.services.async_call(
            DOMAIN,
            "send",
            {
                "devices": [pixel, iphone],
                "title": "Tür",
                "message": "Klingel",
                "image_entity": "camera.door",
                "priority": "high",
                "send_text_first": True,
            },
            blocking=True,
        )
    assert len(calls) == 4
    first, second = calls[:2], calls[2:]
    by_first, by_second = _by_service(first), _by_service(second)

    a1, a2 = by_first["mobile_app_pixel_8"], by_second["mobile_app_pixel_8"]
    i1, i2 = by_first["mobile_app_anna_s_iphone"], by_second["mobile_app_anna_s_iphone"]
    tag = a1["data"]["tag"]
    assert tag.startswith("mobile_notify_")
    assert {a2["data"]["tag"], i1["data"]["tag"], i2["data"]["tag"]} == {tag}

    # first: no picture, rings normally
    assert "image" not in a1["data"] and "alert_once" not in a1["data"]
    assert "image" not in i1["data"]
    assert i1["data"]["push"] == {"interruption-level": "time-sensitive"}
    # second: picture, silent
    assert "authSig=" in a2["data"]["image"] and a2["data"]["alert_once"] is True
    assert a2["data"]["priority"] == "high" and a2["data"]["ttl"] == 0
    assert i2["data"]["image"] == a2["data"]["image"]
    assert i2["data"]["push"] == {"interruption-level": "passive", "sound": "none"}
    assert a2["title"] == "Tür" and a2["message"] == "Klingel"


async def test_send_text_first_keeps_tag_and_skips_without_picture(
    hass: HomeAssistant, setup
) -> None:
    pixel, _, calls = setup
    await hass.services.async_call(
        DOMAIN,
        "send",
        {
            "devices": [pixel],
            "message": "m",
            "tag": "doorbell",
            "image_url": "https://example.com/a.jpg",
            "send_text_first": True,
        },
        blocking=True,
    )
    assert [c.data["data"]["tag"] for c in calls] == ["doorbell", "doorbell"]
    # nothing to attach -> only one message
    await hass.services.async_call(
        DOMAIN,
        "send",
        {"devices": [pixel], "message": "m", "send_text_first": True},
        blocking=True,
    )
    assert len(calls) == 3


async def test_send_text_first_failure(hass: HomeAssistant, setup) -> None:
    from homeassistant.exceptions import HomeAssistantError

    pixel, iphone, calls = setup

    def boom(call):
        raise HomeAssistantError("offline")

    hass.services.async_register("notify", "mobile_app_pixel_8", boom)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            "send",
            {
                "devices": [pixel, iphone],
                "message": "m",
                "image_url": "https://example.com/a.jpg",
                "send_text_first": True,
            },
            blocking=True,
        )
    assert err.value.translation_key == "send_failed"
    # iPhone got text and picture, the failed phone is not tried a second time
    assert [c.service for c in calls] == ["mobile_app_anna_s_iphone"] * 2
