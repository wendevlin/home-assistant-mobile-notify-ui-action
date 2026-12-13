"""Fixtures."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations."""
    yield


@pytest.fixture(autouse=True)
def snapshot_dir(tmp_path, monkeypatch):
    """Keep snapshots out of the shared testing config."""
    monkeypatch.setattr(
        "custom_components.mobile_notify.snapshot.SNAPSHOT_DIR", str(tmp_path / "snaps")
    )
    return tmp_path / "snaps"
