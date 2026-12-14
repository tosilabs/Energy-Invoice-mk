"""Verify the narrowly scoped Grid migration without changing live settings."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.energy_invoice_mk.grid_migration import (
    DAILY_GRID, ORIGINAL_GRID, async_restore_original_grid, verified_snapshot,
)


def make_coordinator(entities=DAILY_GRID, opening=100):
    entry = SimpleNamespace(options={"home_peak": "sensor.home_daily_peak"})
    update = Mock()
    return SimpleNamespace(
        entry=entry,
        _daily_mode=lambda: True,
        _get_entity_ids=lambda: entities,
        _load=AsyncMock(),
        _stored_data={"active_period": {"start": "2026-11-25", "end": "2026-12-24"}},
        _get_cfg=lambda key: None,
        _statistic_boundary=AsyncMock(return_value={}),
        _get_raw_historical_value=AsyncMock(return_value=opening),
        _get_sensor_value=lambda entity: 200,
        hass=SimpleNamespace(
            states=SimpleNamespace(get=lambda entity: SimpleNamespace(attributes={"state_class": "total_increasing"})),
            config_entries=SimpleNamespace(async_update_entry=update),
        ),
    )


@pytest.mark.asyncio
async def test_restore_known_pair_preserves_dates_and_consumers():
    c = make_coordinator()
    assert await async_restore_original_grid(c)
    options = c.hass.config_entries.async_update_entry.call_args.kwargs["options"]
    assert options["peak_entity"] == ORIGINAL_GRID[0]
    assert options["offpeak_entity"] == ORIGINAL_GRID[1]
    assert options["daily_grid"] is False
    assert options["period_start_date"] == "2026-11-25"
    assert options["period_end_date"] == "2026-12-24"
    assert options["home_peak"] == "sensor.home_daily_peak"
    assert options["opening_peak"] == 100
    assert options["opening_offpeak"] == 100


@pytest.mark.asyncio
async def test_no_guessing_missing_opening():
    c = make_coordinator(opening=None)
    assert not await async_restore_original_grid(c)
    c.hass.config_entries.async_update_entry.assert_not_called()


@pytest.mark.asyncio
async def test_no_remapping_custom_meters():
    c = make_coordinator(entities=("sensor.custom_peak", "sensor.custom_offpeak"))
    assert not await async_restore_original_grid(c)
    c.hass.config_entries.async_update_entry.assert_not_called()


@pytest.mark.asyncio
async def test_no_migration_decreasing_meter():
    c = make_coordinator(opening=300)
    assert not await async_restore_original_grid(c)
    c.hass.config_entries.async_update_entry.assert_not_called()


def snapshot():
    return {"billing_status": "ok", "period_start": "2026-11-25",
            "_diag_peak_entity": ORIGINAL_GRID[0],
            "_diag_offpeak_entity": ORIGINAL_GRID[1],
            "_diag_snapshot_peak_kwh": 100, "_diag_snapshot_offpeak_kwh": 110,
            "_diag_current_peak_kwh": 150, "_diag_current_offpeak_kwh": 180,
            "vt_consumption": 50, "nt_consumption": 70}


def test_snapshot_requires_verified_matching_period_and_source():
    from datetime import date
    start = date(2026, 11, 25)
    data = snapshot()
    assert verified_snapshot(data, start, [200, 200]) == [100, 110]
    assert verified_snapshot({**data, "billing_status": "needs_attention"}, start, [200, 200]) is None
    assert verified_snapshot({**data, "_diag_peak_entity": DAILY_GRID[0]}, start, [200, 200]) is None
    assert verified_snapshot(data, date(2026, 11, 26), [200, 200]) is None
    assert verified_snapshot(data, start, [149, 200]) is None
    assert verified_snapshot({**data, "vt_consumption": 99}, start, [200, 200]) is None


@pytest.mark.asyncio
async def test_saved_snapshot_avoids_missing_recorder_boundary():
    c = make_coordinator(opening=None)
    c._stored_data["last_display"] = snapshot()
    assert await async_restore_original_grid(c)
    c._statistic_boundary.assert_not_awaited()
    options = c.hass.config_entries.async_update_entry.call_args.kwargs["options"]
    assert options["opening_peak"] == 100
    assert options["opening_offpeak"] == 110


@pytest.mark.asyncio
async def test_original_pair_wrong_daily_flag_is_repaired():
    c = make_coordinator(entities=ORIGINAL_GRID)
    assert await async_restore_original_grid(c)
    options = c.hass.config_entries.async_update_entry.call_args.kwargs["options"]
    assert options["daily_grid"] is False
    assert options["peak_entity"] == ORIGINAL_GRID[0]


@pytest.mark.asyncio
async def test_preserve_original_active_opening():
    c = make_coordinator(entities=ORIGINAL_GRID, opening=None)
    c._stored_data["active_period"].update(
        entities=list(ORIGINAL_GRID), daily_grid=False, opening=[100,110])
    assert await async_restore_original_grid(c)
    c._statistic_boundary.assert_not_awaited()
    options = c.hass.config_entries.async_update_entry.call_args.kwargs["options"]
    assert options["opening_peak"] == 100
    assert options["opening_offpeak"] == 110
