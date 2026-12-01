# Rise v0: instructions for Claude Code

Read MVP.md before doing anything. It is the spec, and it records decisions the team has already made. If something in it looks wrong or unbuildable, say so and explain why before changing course.

## Context

- Windows-only Python app: Python 3.11+, `psutil`, otherwise the standard library.
- This laptop (Derrick's) is both the dev PC and the main test PC.
- Build and test each stage with `--simulate`, `--replay`, `--fast` and `--monitor` first. For traffic checks without the game, monitor any app, such as a browser or a video call. Use the game only for real-match checks: the user plays while Rise logs, and you read the session's log folder afterwards when asked.
- A teammate's laptop is the second test PC, for comparing traffic levels across PCs. They send back a zipped log folder; analyse it when asked.

## Rules

- Follow "Rules (non-negotiable)" in MVP.md: read-only system data only; no game memory, code injection, keyboard or mouse hooks, screen or audio capture, or unofficial game interfaces.
- Don't run elevated yourself. The ETW traffic sensor needs admin rights: when it needs testing, ask the user to run `run_rise_admin.bat` (or `python rise.py ...` from an administrator terminal), then read the console output or the log folder.
- Build in the stages listed in MVP.md. Finish and test each stage before starting the next, and tell the user what to check by hand at the end of each one.
- Stay inside v0's scope. "Not in v0" in MVP.md lists what to leave out, even when it looks like an easy win, such as away detection or a snooze button. If you think something there is needed, explain why and ask first.
- Keep `detector.py` and `loop.py` free of Windows calls so their tests run anywhere, and test them with a fake clock.
- Prefer small, readable files. Explain each new file in a sentence; the team has to maintain this code.
- When a Windows API detail matters (ETW structures, flags, event layouts, window styles), check Microsoft's documentation instead of guessing, and say what you checked.
- Never commit `logs/`: it holds personal data. Keep it in `.gitignore`.

## Commands (once they exist)

- `python rise.py --monitor --process <name.exe>`: traffic check against Task Manager
- `python rise.py --simulate [--fast]`: run the loop without a game (Ctrl+Alt+S toggles the match)
- `python rise.py --replay tests/fixtures/valorant_cn_deathmatch_2026-10-21.csv`
- `python rise.py --calibrate`: per-PC thresholds (needs the game)
- `python -m unittest discover tests`
