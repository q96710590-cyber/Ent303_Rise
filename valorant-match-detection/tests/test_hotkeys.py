"""Tests for reading hotkey settings (Windows only: hotkeys.py loads user32)."""

import sys
import unittest

import config

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from hotkeys import MOD_NOREPEAT, describe, parse_hotkey


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class ParseHotkeyTest(unittest.TestCase):
    def test_ctrl_alt_letter(self):
        self.assertEqual(parse_hotkey("ctrl+alt+u"), (0x0002 | 0x0001 | MOD_NOREPEAT, ord("U")))

    def test_spaces_case_and_function_keys(self):
        self.assertEqual(parse_hotkey(" Shift + Win + F5 "), (0x0004 | 0x0008 | MOD_NOREPEAT, 0x74))
        self.assertEqual(parse_hotkey("alt+7")[1], ord("7"))

    def test_every_default_hotkey_is_usable(self):
        for keys in config.DEFAULTS["hotkeys"].values():
            parse_hotkey(keys)

    def test_rejects_keys_that_would_take_over_typing_or_are_reserved(self):
        for bad in ("u", "ctrl+alt+", "hyper+u", "ctrl+alt+enter", "ctrl+f12"):
            with self.assertRaises(ValueError, msg=bad):
                parse_hotkey(bad)

    def test_describe(self):
        self.assertEqual(describe("ctrl+alt+u"), "Ctrl+Alt+U")
        self.assertEqual(describe("ctrl+shift+f5"), "Ctrl+Shift+F5")


if __name__ == "__main__":
    unittest.main()
