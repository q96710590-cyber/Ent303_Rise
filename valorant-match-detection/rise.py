"""Rise v0 entry point: reads the command line and starts the chosen mode (MVP.md, Modes).

  python rise.py                     normal mode: the real detector (admin: run_rise_admin.bat)
  python rise.py --simulate          no game: Ctrl+Alt+S toggles a pretend match
  python rise.py --fast              with either of the above: times in seconds
  python rise.py --monitor           print the game's (or --process name.exe's) traffic
  python rise.py --replay CSV        feed recorded traffic into the detector
  python rise.py --calibrate         set this PC's detector thresholds (admin and the game)
"""

import argparse
import sys

import config
import console


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="rise.py",
        description="Rise v0: asks you to stand between VALORANT matches. With no mode, runs normally.")
    parser.add_argument(
        "--simulate", action="store_true",
        help="run without a game; Ctrl+Alt+S toggles a pretend match")
    parser.add_argument(
        "--fast", action="store_true",
        help="normal or simulate mode with times in seconds (break every 30 s, stand 12 s, "
             "partial credit 6 s), for quick tests")
    parser.add_argument(
        "--monitor", action="store_true",
        help="print an app's network traffic and whole-PC traffic every second")
    parser.add_argument(
        "--process", action="append", metavar="NAME.EXE",
        help="with --monitor: process name to monitor; repeat it to add up several. "
             "Default: game_process_names in config.json")
    parser.add_argument(
        "--replay", metavar="CSV",
        help="feed recorded traffic (a fixture, a monitor.csv or a readings.csv) into the match detector")
    parser.add_argument(
        "--speed", type=float, default=1.0, metavar="N",
        help="with --replay: play N times faster than real time; 0 means no pauses (default 1)")
    parser.add_argument(
        "--calibrate", action="store_true",
        help="measure this PC's menu and match traffic and set the detector's thresholds "
             "(needs admin and the game)")
    args = parser.parse_args(argv)

    # Windows error messages come in the system language; never crash printing them.
    sys.stdout.reconfigure(errors="replace")
    # A click in the window would otherwise pause Rise (see console.py).
    console.quick_edit_off()

    modes = [args.simulate, args.monitor, args.replay, args.calibrate]
    if sum(bool(mode) for mode in modes) > 1:
        parser.error("choose one mode: --simulate, --monitor, --replay or --calibrate")
    if args.speed < 0:
        parser.error("--speed can't be negative")
    if args.fast and (args.monitor or args.replay or args.calibrate):
        parser.error("--fast works with normal mode or --simulate")
    settings = config.load()
    if args.calibrate:
        import calibrate  # ETW and the hotkeys need Windows
        return calibrate.run(settings)
    if args.replay:
        import replay
        return replay.run(args.replay, settings["detector"], args.speed)
    if args.monitor:
        import monitor  # loads the ETW sensor, which needs Windows
        return monitor.run(args.process or settings["game_process_names"])
    import app  # the prompt window, hotkeys and sensors need Windows
    return app.App(settings, app.SIMULATE if args.simulate else app.NORMAL, args.fast).run()


if __name__ == "__main__":
    sys.exit(main())
