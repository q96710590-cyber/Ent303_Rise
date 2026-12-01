"""Rise's settings: the defaults from MVP.md, overridden by config.json."""

import copy
import json
import os

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

# Defaults from the Settings table in MVP.md. config.json ships with the same
# values (tests/test_config.py checks that), so testers can see what to edit.
DEFAULTS = {
    "interval_minutes": 30,
    "stand_seconds": 120,
    "partial_credit_seconds": 60,
    "remind_outside_games": True,
    "game_process_names": ["VALORANT-Win64-Shipping.exe", "VALORANT.exe"],
    "detector": {
        "window_s": 10,
        "enter_kbps": 200,
        "exit_kbps": 130,
        "enter_hold_s": 10,
        "exit_hold_s": 15,
    },
    "hotkeys": {
        "im_up": "ctrl+alt+u",
        "wrong_time": "ctrl+alt+x",
        "match_end_mark": "ctrl+alt+m",
        "test_prompt": "ctrl+alt+t",
        "simulate_toggle": "ctrl+alt+s",
    },
    "repeat_chime_s": 0,
}


def merge(defaults, overrides):
    """A copy of defaults with overrides applied; nested groups merge key by key."""
    merged = copy.deepcopy(defaults)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load(path=CONFIG_PATH):
    """The settings to use: DEFAULTS, plus whatever config.json changes.

    A missing file means defaults. A file that isn't valid JSON is an error,
    so a typo can't silently switch Rise back to the defaults.
    """
    if not os.path.exists(path):
        return copy.deepcopy(DEFAULTS)
    with open(path, encoding="utf-8") as file:
        try:
            overrides = json.load(file)
        except json.JSONDecodeError as error:
            raise SystemExit(f"{path} is not valid JSON: {error}")
    return merge(DEFAULTS, overrides)
