"""Regression tests for the Control4 climate native temperature interface."""

import unittest
from unittest.mock import AsyncMock, patch

from homeassistant.components.climate.const import HVACMode
from homeassistant.const import UnitOfTemperature

from custom_components.control4.climate import Control4Climate


def climate_with_attributes(attributes, setup=None):
    """Create an entity without connecting to a Control4 controller."""
    entity = object.__new__(Control4Climate)
    entity._extra_state_attributes = attributes
    entity._thermostat_setup = setup or {}
    return entity


class Control4ClimateNativeTemperatureTest(unittest.TestCase):
    def test_celsius_heat_values_remain_native(self):
        entity = climate_with_attributes(
            {
                "SCALE": "C",
                "HVAC_MODE": "Heat",
                "TEMPERATURE_C": 22.5,
                "SETPOINT_HEAT_C": 20.5,
                "SETPOINT_COOL_C": 25,
            },
            {"current_temperature_resolution_c": 0.5},
        )

        self.assertEqual(entity.native_temperature_unit, UnitOfTemperature.CELSIUS)
        self.assertEqual(entity.native_current_temperature, 22.5)
        self.assertEqual(entity.native_target_temperature, 20.5)
        self.assertIsNone(entity.native_target_temperature_low)
        self.assertIsNone(entity.native_target_temperature_high)
        self.assertEqual(entity.precision, 0.5)

    def test_fahrenheit_cool_values_remain_native(self):
        entity = climate_with_attributes(
            {
                "SCALE": "F",
                "HVAC_MODE": "Cool",
                "TEMPERATURE_F": 72,
                "SETPOINT_HEAT_F": 68,
                "SETPOINT_COOL_F": 76,
            },
            {"setpoint_cool_resolution_f": 1},
        )

        self.assertEqual(entity.native_temperature_unit, UnitOfTemperature.FAHRENHEIT)
        self.assertEqual(entity.native_current_temperature, 72)
        self.assertEqual(entity.native_target_temperature, 76)
        self.assertIsNone(entity.native_target_temperature_low)
        self.assertIsNone(entity.native_target_temperature_high)
        self.assertEqual(entity.target_temperature_step, 1)

    def test_auto_mode_exposes_native_range_not_single_target(self):
        entity = climate_with_attributes(
            {
                "SCALE": "C",
                "HVAC_MODE": "Auto",
                "HEAT_SETPOINT_C": 20,
                "COOL_SETPOINT_C": 24,
            }
        )

        self.assertEqual(entity.hvac_mode, HVACMode.HEAT_COOL)
        self.assertIsNone(entity.native_target_temperature)
        self.assertEqual(entity.native_target_temperature_low, 20)
        self.assertEqual(entity.native_target_temperature_high, 24)


class Control4ClimateNativeSetpointTest(unittest.IsolatedAsyncioTestCase):
    async def test_auto_mode_deadband_compares_native_values(self):
        entity = climate_with_attributes(
            {"SCALE": "C", "HVAC_MODE": "Auto", "SETPOINT_COOL_C": 24}
        )

        with (
            patch.object(Control4Climate, "_set_heat_setpoint", new_callable=AsyncMock) as heat,
            patch.object(Control4Climate, "_set_cool_setpoint", new_callable=AsyncMock) as cool,
        ):
            await entity.async_set_temperature(target_temp_low=23, target_temp_high=24)

        heat.assert_awaited_once_with(23)
        cool.assert_awaited_once_with(25)

    async def test_fahrenheit_setpoint_uses_fahrenheit_command(self):
        entity = climate_with_attributes({"SCALE": "F"})
        api = AsyncMock()

        with patch.object(Control4Climate, "create_api_object", return_value=api):
            await entity._set_heat_setpoint(71)

        api.set_heat_setpoint_f.assert_awaited_once_with(71)
        api.set_heat_setpoint_c.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
