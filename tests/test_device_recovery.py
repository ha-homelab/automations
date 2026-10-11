"""Exercise independent device commands in isolated HA with mocked services.

The optional runtime is the deployed Home Assistant version. These tests create
their own state machine and never connect to devices or a live HA API. Only the
three-second recovery timer is shortened, after checking its production value.
"""
import asyncio
from copy import deepcopy
from datetime import timedelta
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    import yaml
    from homeassistant import loader
    from homeassistant.bootstrap import async_load_base_functionality
    from homeassistant.config_entries import ConfigEntries
    from homeassistant.core import Context, HomeAssistant, State
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers import config_validation as cv
    from homeassistant.helpers.script import Script
    from homeassistant.setup import async_setup_component
except ImportError:
    if os.environ.get('REQUIRE_HA_RUNTIME') == '1':
        raise
    HA_AVAILABLE = False
else:
    HA_AVAILABLE = True

ROOT = Path(os.environ.get('DEVICE_RECOVERY_TEST_ROOT', Path(__file__).resolve().parents[1]))


@unittest.skipUnless(HA_AVAILABLE, 'Requires the deployed Home Assistant runtime')
class IndependentDeviceRecoveryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='independent-device-test-')
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        self.hass.config_entries = ConfigEntries(self.hass, {})
        self.hass.config.skip_pip = True
        self.assertTrue(await async_load_base_functionality(self.hass))
        self.calls = []
        self.failures = set()
        self.release_first = asyncio.Event()
        self.release_first.set()
        self.first_started = asyncio.Event()
        for domain in ['light', 'switch']:
            self.hass.services.async_register(domain, 'turn_on', self.turn_on)
        self.hass.services.async_register('script', 'notify_mqtt_log', self.notify)
        self.set('input_boolean.man_at_work', 'on')
        self.set('switch.heater_one', 'on')
        self.set('switch.heater_two', 'on')
        solar = self.source(106)
        recovery = solar['triggers'][1]
        self.assertEqual(recovery['for'], {'seconds': 3})
        recovery['for'] = {'milliseconds': 30}
        self.assertTrue(await async_setup_component(self.hass, 'automation', {'automation': [solar]}))
        await self.hass.async_start()
        await self.hass.async_block_till_done()

    async def asyncTearDown(self):
        self.release_first.set()
        await self.hass.async_stop(force=True)
        self.temp.cleanup()

    def source(self, number):
        return yaml.safe_load(next((ROOT / 'config').glob(f'{number:03d}_*.yaml')).read_text())[0]

    def set(self, entity_id, state):
        self.hass.states.async_set(entity_id, state)

    async def notify(self, call):
        pass

    async def turn_on(self, call):
        entities = call.data['entity_id']
        entities = [entities] if isinstance(entities, str) else entities
        for entity in entities:
            self.calls.append((entity, deepcopy(dict(call.data))))
            if len(self.calls) == 1:
                self.first_started.set()
                await self.release_first.wait()
            if entity in self.failures:
                raise HomeAssistantError('Simulated unavailable device')
            self.set(entity, 'on')

    async def solar_check(self):
        await self.hass.services.async_call('automation', 'trigger', {
            'entity_id': 'automation.solar_keep_the_selected_solar_switches_enabled',
            'skip_condition': False,
        }, blocking=True)

    def targets(self):
        return [entity for entity, _ in self.calls]

    async def test_already_on_switches_receive_no_repeated_commands(self):
        for _ in range(3):
            await self.solar_check()
        self.assertEqual(self.calls, [])

    async def test_off_switches_receive_one_command_each(self):
        self.set('switch.heater_one', 'off')
        self.set('switch.heater_two', 'off')
        await self.solar_check()
        await self.solar_check()
        self.assertEqual(self.targets(), ['switch.heater_one', 'switch.heater_two'])

    async def test_unavailable_switch_does_not_block_its_sibling(self):
        self.set('switch.heater_one', 'unavailable')
        self.set('switch.heater_two', 'off')
        await self.solar_check()
        self.assertEqual(self.targets(), ['switch.heater_two'])

    async def test_unknown_switch_is_not_assumed_to_be_off(self):
        self.set('switch.heater_one', 'unknown')
        await self.solar_check()
        self.assertEqual(self.calls, [])

    async def test_failed_first_switch_does_not_block_its_sibling(self):
        self.set('switch.heater_one', 'off')
        self.set('switch.heater_two', 'off')
        self.failures.add('switch.heater_one')
        await self.solar_check()
        self.assertEqual(self.targets(), ['switch.heater_one', 'switch.heater_two'])

    async def test_disabled_owner_guard_blocks_periodic_and_recovery_checks(self):
        self.set('input_boolean.man_at_work', 'off')
        self.set('switch.heater_one', 'off')
        self.set('switch.heater_two', 'off')
        await self.solar_check()
        await asyncio.sleep(0.08)
        self.assertEqual(self.calls, [])

    async def test_owner_guard_is_rechecked_between_device_commands(self):
        self.set('switch.heater_one', 'off')
        self.set('switch.heater_two', 'off')
        self.release_first.clear()
        task = asyncio.create_task(self.solar_check())
        await asyncio.wait_for(self.first_started.wait(), 1)
        self.set('input_boolean.man_at_work', 'off')
        self.release_first.set()
        await task
        self.assertEqual(self.targets(), ['switch.heater_one'])

    async def test_returning_off_switch_recovers_without_waiting_for_the_minute(self):
        self.set('switch.heater_one', 'unavailable')
        await self.hass.async_block_till_done()
        self.set('switch.heater_one', 'off')
        await asyncio.sleep(0.08)
        self.assertEqual(self.targets(), ['switch.heater_one'])

    async def test_returning_on_switch_does_not_trigger_a_command(self):
        self.set('switch.heater_one', 'unavailable')
        await self.hass.async_block_till_done()
        self.set('switch.heater_one', 'on')
        await asyncio.sleep(0.08)
        self.assertEqual(self.calls, [])

    async def test_brief_off_state_is_not_commanded_after_it_disappears(self):
        # Control the deadline, not the state listener: a throttled runner can
        # resume a 5 ms sleep after the real 30 ms recovery timer has expired.
        with patch('homeassistant.helpers.event.async_call_later') as schedule:
            self.set('switch.heater_one', 'off')
            await self.hass.async_block_till_done()
            schedule.assert_called_once()
            self.assertIs(schedule.call_args.args[0], self.hass)
            self.assertEqual(schedule.call_args.args[1], timedelta(milliseconds=30))
            schedule.return_value.assert_not_called()
            self.assertEqual(self.calls, [])

            self.set('switch.heater_one', 'unavailable')
            await self.hass.async_block_till_done()
            schedule.return_value.assert_called_once_with()
            self.assertEqual(self.calls, [])

    async def test_independent_motion_lights_continue_after_each_device_failure(self):
        rooms = {
            33: ['switch.dining_wall_light_2', 'switch.dining_arc_lamp', 'light.adining_lamp_m'],
            40: ['light.hall_1_m', 'light.hall_2_m'],
            83: ['light.porch_one', 'light.porch_two'],
        }
        for number, targets in rooms.items():
            config = self.source(number)
            for failed in targets:
                with self.subTest(room=number, failed=failed):
                    self.calls.clear()
                    self.failures = {failed}
                    script = Script(self.hass, cv.SCRIPT_SCHEMA(config['actions']),
                                    f'motion_{number}', 'automation', script_mode=config['mode'])
                    await script.async_run({'trigger': {'to_state': State('binary_sensor.test', 'on')}},
                                           context=Context())
                    self.assertEqual(self.targets(), targets)
                    for entity in targets:
                        if entity != failed:
                            self.assertEqual(self.hass.states.get(entity).state, 'on')


if __name__ == '__main__':
    unittest.main(verbosity=2)
