"""Tests for loading settings."""

import json
import os
import tempfile
import unittest

import config


class ConfigTest(unittest.TestCase):
    def test_shipped_config_json_has_every_setting(self):
        # Values may differ: --calibrate rewrites the detector's thresholds.
        with open(config.CONFIG_PATH, encoding="utf-8") as file:
            shipped = json.load(file)
        self.assertEqual(shipped.keys(), config.DEFAULTS.keys())
        for group in ("detector", "hotkeys"):
            self.assertEqual(shipped[group].keys(), config.DEFAULTS[group].keys())

    def test_defaults_match_the_spec(self):
        self.assertEqual(config.DEFAULTS["interval_minutes"], 30)
        self.assertEqual(config.DEFAULTS["game_process_names"],
                         ["VALORANT-Win64-Shipping.exe", "VALORANT.exe"])
        self.assertEqual(config.DEFAULTS["detector"]["enter_kbps"], 200)
        self.assertEqual(config.DEFAULTS["detector"]["exit_kbps"], 130)

    def test_missing_file_gives_the_defaults(self):
        missing = os.path.join(tempfile.gettempdir(), "rise_no_such_config.json")
        self.assertEqual(config.load(missing), config.DEFAULTS)

    def test_file_overrides_one_setting_and_keeps_the_rest(self):
        settings = self._load_text('{"interval_minutes": 45, "detector": {"enter_kbps": 350}}')
        self.assertEqual(settings["interval_minutes"], 45)
        self.assertEqual(settings["detector"]["enter_kbps"], 350)
        self.assertEqual(settings["detector"]["exit_kbps"], 130)
        self.assertEqual(settings["stand_seconds"], 120)

    def test_loading_does_not_change_the_defaults(self):
        self._load_text('{"detector": {"enter_kbps": 350}}')
        self.assertEqual(config.DEFAULTS["detector"]["enter_kbps"], 200)

    def test_invalid_json_stops_with_a_message(self):
        with self.assertRaises(SystemExit) as raised:
            self._load_text('{"interval_minutes": 45,}')
        self.assertIn("not valid JSON", str(raised.exception))

    def _load_text(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "config.json")
            with open(path, "w", encoding="utf-8") as file:
                file.write(text)
            return config.load(path)


if __name__ == "__main__":
    unittest.main()
