"""Offline regression tests for speaker feedback. No serial or audio device needed."""
import unittest
from dataclasses import replace
from unittest.mock import Mock

from firmware.tests.gui_common import ForceDataSource
from psychopy_apparatus.hardware.speaker import (
    BEHAVIORS, SpeakerController, SpeakerSettings, ToneSettings, TriggerSettings,
)


class SpeakerTests(unittest.TestCase):
    def setUp(self):
        self.engine = Mock()
        self.engine.is_active.return_value = False
        self.settings = SpeakerSettings(
            TriggerSettings("Value >= threshold A", 20, 40, 0.5, 250),
            ToneSettings("sine", 440, 300, 0.3, False, 0, 50, 220, 880),
        )
        self.ctrl = SpeakerController(self.settings, self.engine)

    def test_hold_and_live_edit(self):
        self.assertFalse(self.ctrl.update(19, 0).condition_active)
        self.engine.is_active.return_value = True
        self.assertEqual(self.ctrl.update(20, 1).transition, "START")
        tone = replace(self.settings.tone, frequency_hz=520, volume=0.4, waveform="square")
        self.ctrl.configure(replace(self.settings, tone=tone))
        self.assertIsNone(self.ctrl.update(30, 5).transition)
        self.engine.update_continuous_tone.assert_called_with(520, 0.4, "square")
        self.engine.stop_all.assert_not_called()
        self.engine.is_active.return_value = False
        self.assertEqual(self.ctrl.update(19.9, 6).transition, "STOP")
        self.engine.stop_tone.assert_called_once()

    def test_one_shot_cooldown(self):
        self.ctrl.configure(replace(self.settings, behavior=BEHAVIORS[0]))
        for now, value in [(0, 20), (.05, 0), (.1, 21), (.4, 21), (.5, 0), (.6, 20)]:
            self.ctrl.update(value, now)
        self.assertEqual(self.engine.start_tone.call_count, 2)

    def test_file_and_invalid_configuration(self):
        with self.assertRaises(ValueError):
            self.ctrl.configure(replace(self.settings, output="file"))
        self.assertEqual(self.ctrl.settings, self.settings)
        self.ctrl.configure(replace(self.settings, output="file", path="test.wav",
                                    behavior=BEHAVIORS[0]))
        self.ctrl.update(21)
        self.engine.play_file.assert_called_once_with("test.wav", 0.3)

    def test_mute_and_disable(self):
        self.ctrl.update(25)
        self.ctrl.mute()
        self.ctrl.update(25)
        self.ctrl.disable()
        self.ctrl.update(25)
        self.assertEqual(self.engine.update_continuous_tone.call_count, 2)
        self.ctrl.close()
        self.engine.close.assert_called_once()

    def test_channels_and_timeout(self):
        inputs = ForceDataSource()
        inputs.hardware = True
        inputs.publish(1, 25)
        now = inputs.live[1][0]
        self.assertIsNone(inputs.read(0, now))
        self.assertEqual(inputs.read(1, now), 25)
        self.assertIsNone(inputs.read(1, now + 3))
        inputs.reset()
        self.assertIsNone(inputs.read(1, now))


if __name__ == "__main__":
    unittest.main()
