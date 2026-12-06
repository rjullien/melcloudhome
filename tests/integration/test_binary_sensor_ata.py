"""Tests for MELCloud Home ATA binary sensor entities.

Tests cover binary sensor entity creation, connection/error state reporting.
Follows HA best practices: test observable behavior through hass.states, not internals.

Reference: docs/testing-best-practices.md
Run with: make test-integration
"""

from unittest.mock import AsyncMock

import pytest
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant

from custom_components.melcloudhome.api.models_ata import ProtectionModeState

from .conftest import (
    create_mock_ata_building,
    create_mock_ata_unit,
    create_mock_ata_user_context,
    entity_id_for,
    find_entity_id,
    setup_ata_integration_custom,
)


@pytest.mark.asyncio
async def test_binary_sensor_entity_creation(hass: HomeAssistant) -> None:
    """Test that binary sensor entities are created for each unit."""
    mock_context = create_mock_ata_user_context()
    await setup_ata_integration_custom(hass, mock_context)

    error_state = hass.states.get(
        entity_id_for(
            hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_error_state")
        )
    )
    connection_state = hass.states.get(
        entity_id_for(
            hass,
            ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_connection_state"),
        )
    )
    standby = hass.states.get(
        entity_id_for(
            hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_standby")
        )
    )
    cloud_schedule = hass.states.get(
        entity_id_for(
            hass,
            ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_cloud_schedule"),
        )
    )

    assert error_state is not None
    assert error_state.attributes["device_class"] == "problem"

    assert connection_state is not None
    assert connection_state.attributes["device_class"] == "connectivity"

    assert standby is not None
    assert cloud_schedule is not None

    # translation_key must drive the name, not a title-cased fallback of the
    # entity key (regression test for #240)
    assert error_state.attributes["friendly_name"].endswith("Error state")
    assert connection_state.attributes["friendly_name"].endswith("Connection state")
    assert standby.attributes["friendly_name"].endswith("Standby")
    assert cloud_schedule.attributes["friendly_name"].endswith("Cloud schedule active")


@pytest.mark.asyncio
async def test_error_state_sensor_reflects_unit_status(hass: HomeAssistant) -> None:
    """Test that error state sensor reflects unit error status."""
    unit_with_error = create_mock_ata_unit(is_in_error=True)
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit_with_error])]
    )
    _, mock_client = await setup_ata_integration_custom(hass, mock_context)

    error_sensor_id = entity_id_for(
        hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_error_state")
    )
    assert hass.states.get(error_sensor_id).state == STATE_ON  # ON = problem exists

    # Update to no-error state and refresh
    unit_no_error = create_mock_ata_unit(is_in_error=False)
    mock_context_updated = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit_no_error])]
    )
    mock_client.get_user_context = AsyncMock(return_value=mock_context_updated)

    from custom_components.melcloudhome.const import DOMAIN

    await hass.services.async_call(DOMAIN, "force_refresh", {}, blocking=True)
    await hass.async_block_till_done()

    assert hass.states.get(error_sensor_id).state == STATE_OFF


@pytest.mark.asyncio
async def test_error_state_sensor_exposes_error_code(hass: HomeAssistant) -> None:
    """Test that error state sensor exposes the device error code as attribute."""
    unit_with_error = create_mock_ata_unit(is_in_error=True, error_code="E6")
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit_with_error])]
    )
    await setup_ata_integration_custom(hass, mock_context)

    error_state = hass.states.get(
        entity_id_for(
            hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_error_state")
        )
    )
    assert error_state.state == STATE_ON
    assert error_state.attributes["error_code"] == "E6"


@pytest.mark.asyncio
async def test_error_state_sensor_error_code_none_when_no_error(
    hass: HomeAssistant,
) -> None:
    """Test that error code attribute is None when device has no error."""
    mock_context = create_mock_ata_user_context()
    await setup_ata_integration_custom(hass, mock_context)

    error_state = hass.states.get(
        entity_id_for(
            hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_error_state")
        )
    )
    assert error_state.state == STATE_OFF
    assert error_state.attributes["error_code"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("is_connected", "interface_type", "expected_state"),
    [
        pytest.param(True, "fourthGenWifi", STATE_ON, id="connected"),
        pytest.param(False, "melCloudWiFi", STATE_OFF, id="disconnected"),
        # Missing isConnected must not look offline (older/partial payloads).
        pytest.param(None, None, STATE_ON, id="missing_treated_as_connected"),
    ],
)
async def test_connection_state_sensor_reflects_unit_is_connected(
    hass: HomeAssistant,
    is_connected: bool | None,
    interface_type: str | None,
    expected_state: str,
) -> None:
    """Connection state follows per-unit isConnected from /context, not cloud reachability."""
    unit = create_mock_ata_unit(
        is_connected=is_connected,
        connected_interface_type=interface_type,
    )
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit])]
    )
    await setup_ata_integration_custom(hass, mock_context)

    connection_sensor_id = entity_id_for(
        hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_connection_state")
    )
    state = hass.states.get(connection_sensor_id)
    assert state is not None
    assert state.state == expected_state
    assert state.attributes["is_connected"] is is_connected
    assert state.attributes["connected_interface_type"] == interface_type
    assert "system_id" in state.attributes
    assert "is_multi_split_system" in state.attributes
    assert "last_communication_lost" in state.attributes
    assert "last_communication_restored" in state.attributes


@pytest.mark.asyncio
async def test_standby_and_cloud_schedule_sensors(hass: HomeAssistant) -> None:
    """Standby and cloud schedule binary sensors mirror /context fields."""
    unit = create_mock_ata_unit(
        in_standby_mode=True,
        schedule_enabled=True,
        schedule_entry_count=2,
        schedule_next="Mon 07:00",
        system_id="LLLLLLLL-LLLL-LLLL-LLLL-LLLLLLLLLLLL",
        is_multi_split_system=True,
    )
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit])]
    )
    await setup_ata_integration_custom(hass, mock_context)

    standby = hass.states.get(
        entity_id_for(
            hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_standby")
        )
    )
    schedule = hass.states.get(
        entity_id_for(
            hass,
            ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_cloud_schedule"),
        )
    )
    connection = hass.states.get(
        entity_id_for(
            hass,
            ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_connection_state"),
        )
    )
    assert standby is not None and standby.state == STATE_ON
    assert schedule is not None and schedule.state == STATE_ON
    assert schedule.attributes["schedule_entry_count"] == 2
    assert schedule.attributes["schedule_next"] == "Mon 07:00"
    assert connection is not None
    assert connection.attributes["system_id"] == "LLLLLLLL-LLLL-LLLL-LLLL-LLLLLLLLLLLL"
    assert connection.attributes["is_multi_split_system"] is True


@pytest.mark.asyncio
async def test_connection_state_updates_when_unit_disconnects(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Connection state flips off when a later /context poll reports isConnected=false."""
    unit = create_mock_ata_unit(
        is_connected=True, connected_interface_type="fourthGenWifi"
    )
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit])]
    )
    with caplog.at_level("INFO"):
        _, mock_client = await setup_ata_integration_custom(hass, mock_context)

    connection_sensor_id = entity_id_for(
        hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_connection_state")
    )
    assert hass.states.get(connection_sensor_id).state == STATE_ON
    assert any(
        "MELCloud link: isConnected=True" in record.getMessage()
        and "fourthGenWifi" in record.getMessage()
        for record in caplog.records
    )

    disconnected = create_mock_ata_unit(
        is_connected=False, connected_interface_type="fourthGenWifi"
    )
    mock_client.get_user_context = AsyncMock(
        return_value=create_mock_ata_user_context(
            [create_mock_ata_building(units=[disconnected])]
        )
    )

    from custom_components.melcloudhome.const import DOMAIN

    caplog.clear()
    with caplog.at_level("INFO"):
        await hass.services.async_call(DOMAIN, "force_refresh", {}, blocking=True)
        await hass.async_block_till_done()

    state = hass.states.get(connection_sensor_id)
    assert state is not None
    assert state.state == STATE_OFF
    assert state.attributes["is_connected"] is False
    assert any(
        "lost connection to MELCloud" in record.getMessage()
        for record in caplog.records
    )
    assert any(
        "MELCloud link changed: isConnected=False" in record.getMessage()
        for record in caplog.records
    )

    # Reconnect: one recovery WARNING, sensor back on.
    reconnected = create_mock_ata_unit(
        is_connected=True, connected_interface_type="fourthGenWifi"
    )
    mock_client.get_user_context = AsyncMock(
        return_value=create_mock_ata_user_context(
            [create_mock_ata_building(units=[reconnected])]
        )
    )
    caplog.clear()
    with caplog.at_level("INFO"):
        await hass.services.async_call(DOMAIN, "force_refresh", {}, blocking=True)
        await hass.async_block_till_done()

    assert hass.states.get(connection_sensor_id).state == STATE_ON
    assert any(
        "reconnected to MELCloud" in record.getMessage() for record in caplog.records
    )

    # Same pair again: no further INFO/WARNING spam.
    caplog.clear()
    with caplog.at_level("INFO"):
        await hass.services.async_call(DOMAIN, "force_refresh", {}, blocking=True)
        await hass.async_block_till_done()
    assert not any(
        "MELCloud link" in record.getMessage()
        or "connection to MELCloud" in record.getMessage()
        for record in caplog.records
    )


@pytest.mark.asyncio
async def test_error_sensor_unavailable_when_coordinator_fails(
    hass: HomeAssistant,
) -> None:
    """Test that error state sensor becomes unavailable when coordinator fails."""
    mock_context = create_mock_ata_user_context()
    _, mock_client = await setup_ata_integration_custom(hass, mock_context)

    error_sensor_id = entity_id_for(
        hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_error_state")
    )
    assert hass.states.get(error_sensor_id).state != "unavailable"

    from custom_components.melcloudhome.api.exceptions import ApiError
    from custom_components.melcloudhome.const import DOMAIN

    mock_client.get_user_context = AsyncMock(side_effect=ApiError("Connection failed"))
    # Two failed polls keep the last data (#309); the third marks the outage.
    for _ in range(3):
        await hass.services.async_call(DOMAIN, "force_refresh", {}, blocking=True)
        await hass.async_block_till_done()

    assert hass.states.get(error_sensor_id).state == "unavailable"


@pytest.mark.asyncio
async def test_connection_sensor_keeps_last_unit_state_when_cloud_fails(
    hass: HomeAssistant,
) -> None:
    """Cloud poll failure keeps last unit isConnected; sensor stays available."""
    mock_context = create_mock_ata_user_context()
    _, mock_client = await setup_ata_integration_custom(hass, mock_context)

    from custom_components.melcloudhome.api.exceptions import ApiError
    from custom_components.melcloudhome.const import DOMAIN

    mock_client.get_user_context = AsyncMock(side_effect=ApiError("Connection failed"))
    # Two failed polls keep the last data (#309); the third marks the outage.
    for _ in range(3):
        await hass.services.async_call(DOMAIN, "force_refresh", {}, blocking=True)
        await hass.async_block_till_done()

    connection_sensor_id = entity_id_for(
        hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_connection_state")
    )
    connection_state = hass.states.get(connection_sensor_id)
    assert connection_state is not None
    # Last known unit link was connected; cloud outage is not the unit link.
    assert connection_state.state == STATE_ON


@pytest.mark.asyncio
async def test_frost_protection_created_when_api_reports_object(
    hass: HomeAssistant,
) -> None:
    """Test frost protection sensor is created only when the API reports the object.

    Every real ATA unit carries a frostProtection object as a server-side default,
    so in practice this sensor is created for all of them - it is not gated on the
    owner having ever configured the mode. Overheat protection and holiday mode are
    the ones the API leaves null until first configured.
    """
    unit_with_frost = create_mock_ata_unit(
        unit_id="aaaa1234-5678-9abc-def0-123456789999",
        name="Unit With Frost",
        frost_protection=ProtectionModeState(
            enabled=True, active=False, min=10, max=12
        ),
    )
    unit_without_frost = create_mock_ata_unit(
        unit_id="bbbb1234-5678-9abc-def0-123456788888",
        name="Unit Without Frost",
    )
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit_with_frost, unit_without_frost])]
    )
    await setup_ata_integration_custom(hass, mock_context)

    with_frost_state = hass.states.get(
        entity_id_for(
            hass,
            ("binary_sensor", "aaaa1234-5678-9abc-def0-123456789999_frost_protection"),
        )
    )
    assert with_frost_state is not None
    assert (
        find_entity_id(
            hass,
            ("binary_sensor", "bbbb1234-5678-9abc-def0-123456788888_frost_protection"),
        )
        is None
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("enabled", "active", "expected_state"),
    [
        pytest.param(True, False, STATE_ON, id="enabled_and_inactive_is_on"),
        # Real accounts observed so far always have enabled=False (the mode
        # has never been armed) - this guards the state-vs-active design
        # decision holds even in the (currently synthetic) case where a unit
        # reports active=True while enabled=False.
        pytest.param(False, True, STATE_OFF, id="disabled_but_active_is_off"),
    ],
)
async def test_protection_mode_state_reflects_enabled_flag(
    hass: HomeAssistant, enabled: bool, active: bool, expected_state: str
) -> None:
    """Test protection mode sensors report on/off based on 'enabled', not 'active'.

    'enabled' (armed/configured) is what a user checks after toggling the mode
    in the MELCloud app - 'active' (currently engaging, e.g. room actually
    crossed the threshold) is a rarer condition, exposed as an attribute instead.
    """
    unit = create_mock_ata_unit(
        overheat_protection=ProtectionModeState(
            enabled=enabled, active=active, min=35, max=37
        ),
    )
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit])]
    )
    await setup_ata_integration_custom(hass, mock_context)

    state = hass.states.get(
        entity_id_for(
            hass,
            (
                "binary_sensor",
                "a1b2c3d4-5678-9abc-def0-123456789abc_overheat_protection",
            ),
        )
    )
    assert state is not None
    assert state.state == expected_state


@pytest.mark.asyncio
async def test_protection_mode_active_attribute_exposed(hass: HomeAssistant) -> None:
    """Test the 'active' attribute is exposed on the protection mode sensor.

    min/max are separate sensor entities (see test_sensor_ata.py), not
    attributes here, so this only covers 'active'.
    """
    unit = create_mock_ata_unit(
        frost_protection=ProtectionModeState(
            enabled=True, active=False, min=10, max=12
        ),
    )
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit])]
    )
    await setup_ata_integration_custom(hass, mock_context)

    state = hass.states.get(
        entity_id_for(
            hass,
            ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_frost_protection"),
        )
    )
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes["active"] is False
    assert "min" not in state.attributes
    assert "max" not in state.attributes


@pytest.mark.asyncio
async def test_holiday_mode_active_attribute_exposed(hass: HomeAssistant) -> None:
    """Test the 'active' attribute is exposed on the holiday mode sensor.

    start_date/end_date are separate sensor entities (see test_sensor_ata.py).
    """
    unit = create_mock_ata_unit(
        holiday_mode=ProtectionModeState(
            enabled=True,
            active=True,
            start_date="2026-07-20T18:30:53.79",
            end_date="2026-07-22T12:00:00",
        ),
    )
    mock_context = create_mock_ata_user_context(
        [create_mock_ata_building(units=[unit])]
    )
    await setup_ata_integration_custom(hass, mock_context)

    state = hass.states.get(
        entity_id_for(
            hass, ("binary_sensor", "a1b2c3d4-5678-9abc-def0-123456789abc_holiday_mode")
        )
    )
    assert state is not None
    assert state.attributes["active"] is True
    assert "start_date" not in state.attributes
    assert "end_date" not in state.attributes
