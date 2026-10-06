"""Execute actual shutdown actions with HA conditions and mocked switch I/O."""
from copy import deepcopy
from datetime import timedelta
import os
from pathlib import Path
import tempfile
import unittest

import yaml

try:
    from homeassistant import loader
    from homeassistant.bootstrap import async_load_base_functionality
    from homeassistant.config_entries import ConfigEntries
    from homeassistant.core import Context, HomeAssistant, State
    from homeassistant.helpers import config_validation as cv
    from homeassistant.helpers.script import Script
    from homeassistant.util import dt as dt_util
except ImportError:
    if os.environ.get('REQUIRE_HA_RUNTIME') == '1':
        raise
    HA_AVAILABLE = False
else:
    HA_AVAILABLE = True

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(HA_AVAILABLE, 'Home Assistant runtime is not installed')
class VictronBlackStartTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        self.hass.config_entries = ConfigEntries(self.hass, {})
        self.hass.config.skip_pip = True
        self.assertTrue(await async_load_base_functionality(self.hass))
        self.calls = []
        for domain, services in {'switch': ['turn_off', 'turn_on'], 'script': ['notify']}.items():
            for service in services:
                self.hass.services.async_register(domain, service, self.record)
        self.set('switch.victron_quattro', 'on')
        self.set('switch.inverter_only_charging', 'off')
        self.set('input_boolean.summer', 'off')
        self.set('input_boolean.winter', 'on')
        self.set('input_boolean.victron_automatic_shutdown_enabled', 'on')
        self.set('sensor.battery_voltage', '49')
        self.set('binary_sensor.victron_grid_connected', 'on', changed_age=180)

    async def asyncTearDown(self):
        await self.hass.async_stop(force=True)
        self.temp.cleanup()

    def set(self, entity, state, *, changed_age=0, report_age=0):
        now = dt_util.utcnow()
        # Insert measured age explicitly; time is never advanced on a real HA.
        self.hass.states._states[entity] = State(
            entity, state, {}, last_changed=now - timedelta(seconds=changed_age),
            last_updated=now - timedelta(seconds=report_age),
            last_reported=now - timedelta(seconds=report_age))

    async def record(self, call):
        if call.domain == 'switch':
            self.calls.append((call.service, dict(call.data)))

    def rule(self, number):
        return yaml.safe_load(next((ROOT / 'config').glob(f'{number:03d}_*.yaml')).read_text())[0]

    async def run_rule(self, number):
        rule = self.rule(number)
        sequence = [{'condition': 'and', 'conditions': deepcopy(rule['conditions'])}] if rule['conditions'] else []
        sequence += deepcopy(rule['actions'])
        script = Script(self.hass, cv.SCRIPT_SCHEMA(sequence), f'rule-{number}', 'automation')
        await script.async_run({}, context=Context())

    async def test_shutdown_requires_explicit_opt_in_even_with_replayed_grid(self):
        # A replay may refresh last_reported without changing a longstanding ON.
        self.set('binary_sensor.victron_grid_connected', 'on', changed_age=3600)
        for state in ('off', 'unknown', 'unavailable'):
            self.set('input_boolean.victron_automatic_shutdown_enabled', state)
            for number in (121, 122, 125):
                if number == 121:
                    self.import_scenario()
                else:
                    self.set('switch.inverter_only_charging', 'off')
                await self.run_rule(number)
                self.assertEqual(self.calls, [], (state, number))
        self.hass.states.async_remove('input_boolean.victron_automatic_shutdown_enabled')
        await self.run_rule(125)
        self.assertEqual(self.calls, [])

    async def test_blackout_blocks_reserve_and_winter_schedule(self):
        for state in ('off', 'unknown', 'unavailable'):
            self.set('binary_sensor.victron_grid_connected', state, changed_age=600)
            for number in (122, 125):
                await self.run_rule(number)
                self.assertEqual(self.calls, [], (state, number))

    async def test_missing_zero_and_invalid_voltage_never_switch_off(self):
        for value in ('unknown', 'unavailable', '0', '-1', 'nan', 'inf', '71'):
            self.set('sensor.battery_voltage', value)
            for number in (122, 125):
                await self.run_rule(number)
                self.assertEqual(self.calls, [], (value, number))

    async def test_stale_battery_or_grid_never_switches_off(self):
        for entity, value in (('sensor.battery_voltage', '49'), ('binary_sensor.victron_grid_connected', 'on')):
            self.set(entity, value, changed_age=600, report_age=91)
            for number in (122, 125):
                await self.run_rule(number)
                self.assertEqual(self.calls, [], (entity, number))
            self.set(entity, value, changed_age=180)

    async def test_new_grid_sample_cannot_arm_shutdown(self):
        self.set('binary_sensor.victron_grid_connected', 'on', changed_age=30)
        for number in (122, 125):
            await self.run_rule(number)
            self.assertEqual(self.calls, [])

    async def test_valid_grid_and_low_voltage_preserve_reserve_policy(self):
        await self.run_rule(122)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], 'turn_off')
        self.assertIn('switch.victron_quattro', self.calls[0][1]['entity_id'])

    async def test_valid_grid_preserves_winter_schedule(self):
        self.set('sensor.battery_voltage', '54')
        await self.run_rule(125)
        self.assertEqual([call[0] for call in self.calls], ['turn_off', 'turn_on', 'turn_on'])

    async def test_voltage_recovered_while_timer_pending_does_not_switch_off(self):
        self.set('sensor.battery_voltage', '52')
        await self.run_rule(122)
        self.assertEqual(self.calls, [])

    async def test_existing_opt_out_and_summer_guards_remain(self):
        self.set('switch.inverter_only_charging', 'on')
        await self.run_rule(122)
        self.set('input_boolean.summer', 'on')
        await self.run_rule(125)
        self.assertEqual(self.calls, [])

    async def test_low_voltage_still_requires_five_minutes(self):
        self.assertEqual(self.rule(122)['triggers'][0]['for'], {'minutes': 5})

    def import_scenario(self):
        self.set('switch.inverter_only_charging', 'on')
        self.set('switch.victron_quattro', 'on', changed_age=600)
        self.set('sensor.home_123_1s', '400')
        self.set('sensor.current_solar_production', '0')

    async def test_import_policy_cannot_bypass_blackout_guard(self):
        self.import_scenario()
        for grid in ('off', 'unknown', 'unavailable'):
            self.set('binary_sensor.victron_grid_connected', grid, changed_age=600)
            await self.run_rule(121)
            self.assertEqual(self.calls, [], grid)

    async def test_import_policy_requires_fresh_current_values(self):
        for entity, value in (('sensor.home_123_1s', '400'), ('sensor.current_solar_production', '0')):
            self.import_scenario()
            self.set(entity, value, changed_age=600, report_age=91)
            await self.run_rule(121)
            self.assertEqual(self.calls, [], entity)
        for entity, value in (('sensor.home_123_1s', '0'), ('sensor.current_solar_production', 'unknown')):
            self.import_scenario()
            self.set(entity, value)
            await self.run_rule(121)
            self.assertEqual(self.calls, [], entity)

    async def test_valid_import_policy_retains_fifteen_minute_threshold(self):
        self.import_scenario()
        self.assertEqual(self.rule(121)['triggers'][0]['for'], {'minutes': 15})
        await self.run_rule(121)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], 'turn_off')


if __name__ == '__main__':
    unittest.main()
