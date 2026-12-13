"""Tests for Mobile Notify."""

from datetime import timedelta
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
            "actions": [{"action": "OPEN", "title": "Öffnen"}, {"action": "", "title": "x"}],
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
        "actions": [{"action": "OPEN", "title": "Öffnen"}],
    }
    assert ios["data"] == {
        "tag": "door",
        "url": "/lovelace/cams",
        "push": {
            "interruption-level": "critical",
            "sound": {"name": "default", "critical": 1, "volume": 1.0},
        },
        "actions": [{"action": "OPEN", "title": "Öffnen"}],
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
