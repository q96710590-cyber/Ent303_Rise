# Rise v0: spec

Updated 25 Nov 2026: a timing goal for the prompt (The loop, step 3), the 11 Nov test (Evidence so far), the wrong-time hotkey is now Ctrl+Alt+X, and I'm up without a prompt starts an open break (The loop, step 8; scenarios 8 to 12). Updated 5 Nov 2026: no keyboard or mouse logic, a 30-minute interval, testers always stand when asked.

## What v0 is

Rise is a Windows companion app for PC gamers who play long sessions. When you've been sitting too long, it asks you to stand for 2 minutes, but never during a match. You stay at your desk, so if a queue pops you just sit down and play.

v0 answers two questions, with our team as the testers:

1. Can Rise tell in real time, from signals on the PC, whether a VALORANT match is on?
2. Does a 2-minute stand fit between matches: does the prompt come at good moments, and can we stand without changing how we queue?

Prompts are live from day one. There is no shadow mode: testers are teammates who expect rough edges, and a "wrong time" hotkey records every mistake.

Testers always stand when prompted, unless a match starts first, so every prompt fully tests the flow. The flip side: v0 can't show whether other players would stand. That needs testers from outside the team, later.

Rise has four pillars: motivation, tracking sitting, when to remind, and what to do. v0 builds two of them in their simplest form: **when to remind** (between matches) and **tracking sitting** (a sitting clock). "What to do" is just standing for 2 minutes, and motivation comes later.

## Who and where

- **Users:** PC gamers on long sessions who are happy to move as long as they're not mid-match.
- **Game:** VALORANT, starting with the Chinese client (无畏契约). The global client should behave similarly but is untested.
- **Dev and test laptop (Derrick's):** Windows with the Chinese client. Used for building and for real-match tests, so logs can be read straight after a match.
- **Second PC (a teammate's):** Windows with the Chinese client. Used to check that the detector holds on another PC and network; the teammate sends log folders back.

## The loop

1. **Sitting clock:** counts seconds since your last break. It starts when Rise starts. v0 has no away detection, so the clock keeps counting while you're away from the PC.
2. **Due:** a break is due when the clock reaches the interval: 30 minutes by default (a setting).
3. **Wait for the gap:** when a break is due and the detector says NOT_IN_MATCH, Rise shows the prompt. If a match is on, or the detector is UNSURE, it waits.
   - **Timing goal:** when a break falls due during a match, the prompt should appear as soon as the match ends, ideally before the player can queue again. Players stand when Rise prompts, not when they queue, so an early prompt lets them choose to delay their next queue. Network traffic alone may not get there: see the 11 Nov test in Evidence so far.
4. **Prompt:** a small always-on-top window plus a chime: "Time to stand up: 2 minutes", with an **I'm up** button and hotkey.
5. **Countdown:** I'm up on the prompt starts a 2:00 countdown. At 0:00 the break is complete, the clock resets to zero, and the prompt shows "Done" for 3 seconds, then closes.
6. **Match starts while the prompt, countdown or an open break (step 8) is showing:** the prompt hides at once.
   - If you had been standing for at least 60 seconds, the break counts as partial and the clock resets. An open break of 2 minutes or more counts as complete.
   - Otherwise the break is still due, and the prompt comes back after the match.
7. **Outside games:** when VALORANT isn't running you're not in a match, so due breaks are shown too (setting `remind_outside_games`, on by default).
8. **I'm up works any time,** not only after a prompt, so players can take a break before being asked, for example as they leave the desk. Without a prompt it starts an **open break**:
   - The window shows "On a break · 12:34" with an **I'm back** button. The break lasts until I'm back (the button, or the I'm up hotkey again) or until a match starts.
   - It counts as complete after 2 minutes, as partial after 60 seconds, and otherwise not at all. The clock restarts when it ends, and there are no prompts during it.
   - I'm up during a countdown turns the countdown into an open break, for a tester who is prompted and then leaves for longer.
   - Why: with only the 2-minute countdown, a tester who leaves for lunch comes back to a prompt that has waited at the empty desk, and the away time counts as sitting. This is manual, not away detection.
9. **No "Not now" and no dismiss button.** The prompt stays until you stand or a match starts.

## Detecting matches

The main signal is the game's own network traffic: high while connected to a live match, low in menus. Everything else is logged so we can judge it later.

### Sensors (once a second)

| Signal | How | Needs admin | Used in v0 |
| --- | --- | --- | --- |
| Game network traffic, kbit/s, send + receive, summed over all game processes | Windows event tracing (ETW), kernel TCP/IP and UDP/IP events | Yes | Detector input |
| Whole-PC network traffic, kbit/s | `psutil.net_io_counters()` | No | Fallback for development only |
| Game running | `psutil.process_iter()`, matched by process name | No | Detector input |
| Game CPU % | `psutil.Process.cpu_percent()` | No | Logged only |
| Game I/O counters (read, write, other bytes/s) | `psutil.Process.io_counters()` | No | Logged only: shows whether we could drop admin later |
| Seconds since last keyboard or mouse input (one number, never which keys) | `GetLastInputInfo` | No | Logged only, with no rule attached: lets us correct sitting figures for time away, and design an away rule from data later |

**Game process names** are a setting. On Derrick's laptop (checked 11 Nov in Task Manager's Details tab), the Chinese client runs `VALORANT-Win64-Shipping.exe`, `VALORANT.exe` and `val_helper_main.exe`. The first two are the defaults. `val_helper_main.exe` is left out until `--monitor` shows whether it carries match traffic. Confirm the names on the teammate's laptop too. The global client is believed to use the same two names; check before relying on it. If a psutil call fails with "access denied" (anti-cheat may protect the process), log it and carry on.

### ETW notes for the implementer

- Use Python `ctypes`. The only ETW library on PyPI, pywintrace, was last released in 2019.
- Start a real-time kernel trace with `EVENT_TRACE_FLAG_NETWORK_TCPIP`. Prefer a private system-logger session (`EVENT_TRACE_SYSTEM_LOGGER_MODE`, Windows 8+; up to 8 can run at once) named `RiseNetTrace`, so it can't clash with other tools. If that fails, fall back to the `NT Kernel Logger` session. Both need admin.
- Read TCP/IP and UDP/IP send and receive events: IPv4 types 10 and 11, IPv6 types 26 and 27. In each event's data, the first two fields are `PID` (uint32) and `size` (uint32). Attribute bytes by that PID, not by the event header's process ID: Microsoft notes that some network events are logged by other threads.
- Stop the session on exit. On startup, stop any stale `RiseNetTrace` session left by a crash.
- Check figures against Microsoft's documentation before relying on them, and check the output against Task Manager's per-app Network column.

### Detector

- Every second, compute `m10`: the median of the last 10 seconds of game traffic (kbit/s).
- States: `IN_MATCH`, `NOT_IN_MATCH`, `UNSURE`.
  - Game not running → `NOT_IN_MATCH`.
  - Game running but the traffic sensor has no data or has stopped → `UNSURE`.
  - Switch to `IN_MATCH` when `m10 ≥ enter` for 10 consecutive seconds.
  - Switch to `NOT_IN_MATCH` when `m10 ≤ exit` for 15 consecutive seconds.
  - Otherwise keep the current state. When the game starts, the state is `UNSURE` until the first switch.
- Emit `MATCH_STARTED` and `MATCH_ENDED` events on switches.
- **Default thresholds:** `enter` = 200 kbit/s, `exit` = 130 kbit/s. They come from our 21 Oct test: 10-second medians were at most 100 in the lobby and at least 300 in the match. Single readings overlapped (lobby spikes to 1,100, match dips to 200), which is why the detector uses medians.
- **Per-PC calibration (manual in v0):** `python rise.py --calibrate` measures 60 seconds in the menus (lobby level L) and then 120 seconds in a match (match level M). It writes `enter = L + 0.5 × (M − L)` and `exit = L + 0.25 × (M − L)` to config.json and prints them. If M < 2 × L, it warns that the levels are too close for reliable detection.
- **Automatic per-PC learning comes in v0.1.** It waits until logs from two PCs show how these levels vary. The risky case is Rise starting mid-match and learning the wrong level.
- **The fallback when not admin** runs the same detector on whole-PC traffic, prints a warning, and marks rows as `pc-wide`. Use it only for development; real-match tests need admin.

### Unknowns the logs must answer

- Does traffic stay high while a player is dead and spectating in round-based modes? If not, v0.1 adds the game's CPU as a second signal, since the game keeps drawing the match while you spectate.
- Agent select and loading: in our test, loading looked like the lobby. A prompt there is harmless, because the player is at the desk and the prompt hides when the match starts.
- How traffic levels differ between Derrick's laptop and the teammate's.

## The prompt window

- A tkinter window, always on top, top-centre of the main screen, about 420 × 140 px, large text, no taskbar entry.
- Text: "Time to stand up: 2 minutes" and "34 min since your last break" (live value; not "sitting for", because Rise can't tell sitting from being away), with an **I'm up** button.
- During the countdown: "Standing… 1:23 left".
- During an open break: "On a break · 12:34", with an **I'm back** button.
- A chime when it appears (winsound). An optional repeat chime every N seconds while waiting: setting `repeat_chime_s`, 0 = off (the default).
- **It must never take keyboard focus from the game.** Show it without activating it, for example by giving the window `WS_EX_NOACTIVATE` via ctypes. If a fullscreen game loses focus, it may minimise.
- It hides at once when a match starts.
- Display test: check whether it appears over VALORANT in Fullscreen mode. Windows' fullscreen optimisations often let overlays show, but true exclusive fullscreen blocks them. If it doesn't appear, testers use Windowed Fullscreen.

## Hotkeys

Global hotkeys via `RegisterHotKey`, which is not a keyboard hook. All are configurable. Check they don't clash with the testers' VALORANT keybinds.

| Keys | Action |
| --- | --- |
| Ctrl+Alt+U | I'm up: start the 2-minute countdown when prompted, otherwise an open break; during an open break, I'm back |
| Ctrl+Alt+X | Wrong time: the prompt appeared during a match, or anything felt wrong. Logged with current readings. (Not Ctrl+Alt+W: on Derrick's laptop another program already holds it, most likely WeChat, whose show/hide shortcut defaults to Ctrl+Alt+W.) |
| Ctrl+Alt+M | Tester mark: "a match just ended" (ground truth for scoring the detector) |
| Ctrl+Alt+T | Show a test prompt (for the display test) |
| Ctrl+Alt+S | Simulate mode only: toggle in match / not in match |

## Modes

- **Normal** (`python rise.py`): real sensors, needs admin for ETW.
- **Simulate** (`--simulate`): no game needed. Ctrl+Alt+S toggles the match state. Used to build and test the loop without playing.
- **Replay** (`--replay <csv> [--speed N]`): feeds recorded traffic into the detector. Used by tests.
- **Monitor** (`--monitor [--process name.exe]`): prints game traffic and whole-PC traffic every second. Check it first with any app (a browser, a video call) against Task Manager, then with the game.
- **Calibrate** (`--calibrate`): see Detector.
- **Fast** (`--fast`, with normal or simulate mode): interval and stand time in seconds (interval 30 s, stand 12 s, partial credit 6 s) for quick loop tests.

## Settings (config.json)

| Setting | Default |
| --- | --- |
| `interval_minutes` | 30 |
| `stand_seconds` | 120 |
| `partial_credit_seconds` | 60 |
| `remind_outside_games` | true |
| `game_process_names` | `["VALORANT-Win64-Shipping.exe", "VALORANT.exe"]` (confirmed for the Chinese client on Derrick's laptop) |
| `detector.window_s` | 10 |
| `detector.enter_kbps` / `detector.exit_kbps` | 200 / 130 |
| `detector.enter_hold_s` / `detector.exit_hold_s` | 10 / 15 |
| `hotkeys` | see Hotkeys |
| `repeat_chime_s` | 0 |

## Logs

One folder per session, for example `logs/2026-11-05_203012/`:

- **readings.csv**, one row per second: `t`, `wall_time`, `game_running`, `game_kbps`, `game_send_kbps`, `game_recv_kbps`, `source` (etw / pc-wide / simulate), `pc_kbps`, `game_cpu` (% of the whole CPU, as in Task Manager), `game_io_read_kbps`, `game_io_write_kbps`, `game_io_other_kbps`, `idle_s`, `m10`, `state`, `enter_kbps`, `exit_kbps`, `sitting_s`, `due`, `prompt_visible`, `window` (HIDDEN / ASKING / STANDING / AWAY / DONE), `countdown_s`. Send and receive are kept apart because upload looked like the sharper match signal on 11 Nov.
- **events.csv**: `t`, `wall_time`, `event`, `details`. Events: `APP_START`, `APP_STOP`, `MATCH_STARTED`, `MATCH_ENDED`, `PROMPT_SHOWN`, `PROMPT_HIDDEN`, `STAND_STARTED`, `STAND_OPENED` (a countdown became an open break), `IM_BACK`, `STAND_COMPLETED`, `STAND_PARTIAL`, `WRONG_TIME`, `TESTER_MATCH_END`, `SENSOR_ERROR`, `CALIBRATED`.
- `t` is seconds since Rise started, in both files.
- **summary.txt**, written on exit (Ctrl+C, or closing the console window):
  - session length and the longest stretch without a break (it can include time away from the PC; `idle_s` shows when)
  - breaks completed and partial, prompts shown, wrong-time flags
  - tester match-end marks against detected match ends (counted as matched within 60 seconds) and the average delay
- A copy of config.json.
- Simulate-mode sessions go in folders ending `_simulate`, and `--calibrate` writes `logs/<time>_calibrate/` with its readings (`calibration.csv`) and the `CALIBRATED` event.
- **Privacy:** no screenshots, audio, keystrokes or window titles. The only input data is the time since the last input. Logs stay on the PC; add `logs/` to `.gitignore`.

## Tech

- Python 3.11+ on Windows 10/11. One dependency: `psutil`. Everything else is standard library: `ctypes` (ETW, hotkeys, idle time, window style), `tkinter`, `winsound`, `csv`, `json`, `statistics`, `unittest`.
- Layout as built:

```
rise.py                     entry point and modes
app.py                      normal and simulate mode: the loop, window, hotkeys and logs together
calibrate.py                --calibrate
monitor.py                  --monitor
replay.py                   --replay
sensors/etw_net.py          per-process traffic via ETW (admin)
sensors/etw_structs.py      the Windows declarations ETW needs
sensors/traffic_buckets.py  per-second byte totals: pure logic
sensors/system.py           psutil readings (game processes, CPU, I/O, whole-PC traffic) and idle time
sensors/sampler.py          one reading a second from all sensors, on its own thread
detector.py                 match detector: pure logic, no Windows calls
loop.py                     sitting clock and break rules: pure logic, fake-clock friendly
ui.py                       prompt window
hotkeys.py                  RegisterHotKey thread
logger.py                   CSV logs and summary
console.py                  keeps the console window from pausing Rise
config.py, config.json      settings and their defaults
run_rise_admin.bat          starts Rise elevated, passing on any arguments (for real-match tests)
tests/                      unittest; fixtures/ holds recorded data
```

- `detector.py` and `loop.py` must not call Windows APIs, so their tests run on any OS.

## Rules (non-negotiable)

- Read-only system data only. Never read or write game memory, inject code, hook the keyboard or mouse (no `SetWindowsHookEx`), capture the screen or audio, or use unofficial game interfaces. Anti-cheat (ACE in China, Vanguard elsewhere) treats those as cheating behaviour.
- Never open the game's process with more access than `PROCESS_QUERY_LIMITED_INFORMATION`.
- The prompt never takes keyboard focus from the game.
- `UNSURE` means no prompt.

## Build stages

Each stage ends with something runnable. Finish and test a stage before starting the next.

1. **Traffic monitor.** `--monitor --process <name.exe>` prints per-process kbit/s via ETW, plus whole-PC traffic. Done when its 2-minute average for an app is within 10% of the same 2 minutes in Task Manager's per-app Network column, or in Resource Monitor's Network tab, which shows bytes per second per process.
2. **Detector.** `detector.py` with unit tests. Replay `tests/fixtures/valorant_cn_deathmatch_2026-10-21.csv` at 1 Hz: the lobby recording first, then the deathmatch recording, as one stream. With the default settings the state should go from `UNSURE` to `NOT_IN_MATCH` about 23 s into the lobby recording, then to `IN_MATCH` about 15 s into the deathmatch recording, with no other switches. Allow ±2 s, depending on how the window and holds are counted. A reference simulation of these rules produced exactly those times.
3. **Loop and prompt (simulate mode).** Covers the sitting clock, due breaks, the prompt, the countdown, partial credit, hiding when a match starts, and the hotkeys. Fake-clock tests cover every scenario below. Then check the window and hotkeys by hand.
4. **Full app.** Normal mode, logs and summary, `--calibrate`, `run_rise_admin.bat`. Then the game test below.

## Scenarios (fake-clock tests; interval 30 min, stand 2 min, partial credit 60 s)

The detector is mocked: each scenario gives the states directly. Times are minutes:seconds from app start.

| # | Situation | Expected |
| --- | --- | --- |
| 1 | Not in a match the whole time | Prompt at 30:00 |
| 2 | Match from 20:00 to 45:00 | No prompt during the match; prompt at 45:00 |
| 3 | Prompt at 30:00; I'm up at 30:30 | Countdown; break complete at 32:30; next prompt at 62:30 |
| 4 | Prompt at 30:00; I'm up at 30:10; match starts at 31:30 | Prompt hides at 31:30; 80 s stood, so a partial break counts and the clock resets at 31:30 |
| 5 | Prompt at 30:00; I'm up at 30:10; match starts at 30:40 | Prompt hides; 30 s is too short, so the break is still due; prompt returns when the match ends |
| 6 | Prompt at 30:00, no response; match from 31:00 to 60:00 | Prompt hides at 31:00 and returns at 60:00 |
| 7 | Detector `UNSURE` from 25:00 to 40:00, otherwise not in a match | No prompt until 40:00; prompt at 40:00 |
| 8 | I'm up at 10:00 with no prompt showing; I'm back at 12:30 | Open break; complete at 12:30 (2:30 ≥ 2:00); next prompt at 42:30 |
| 9 | I'm up at 10:00; I'm back at 130:00 (two hours away) | No prompts while away; break complete at 130:00; next prompt at 160:00; longest stretch without a break is 10:00, not 130:00 |
| 10 | I'm up at 10:00; I'm back at 10:30 | 30 s doesn't count; prompt at 30:00 as if nothing happened |
| 11 | I'm up at 10:00; match from 11:30 to 20:00 | The match ends the open break: 90 s counts as partial; clock resets at 11:30; next prompt at 41:30 |
| 12 | Prompt at 30:00; I'm up at 30:10; I'm up again at 31:00; I'm back at 45:00 | The countdown becomes an open break at 31:00; complete at 45:00; next prompt at 75:00 |

## Game test checklist (Derrick's laptop first, then the teammate's)

1. Install Python 3.11+ and run `pip install psutil`. On the teammate's laptop, also copy this folder over.
2. Confirm the game's process names in Task Manager's Details tab and put them in config.json.
3. Run `run_rise_admin.bat --monitor` for 2 minutes in the menus and 2 minutes in a match, and compare with Task Manager. Then run `--calibrate`.
4. Display test: in VALORANT's Fullscreen mode, press Ctrl+Alt+T. Note whether the prompt appears and whether the game keeps focus. If not, switch to Windowed Fullscreen and retry.
5. Keep the default 30-minute interval. Play 3 or more round-based matches (Unrated or Swiftplay), including at least one long stretch dead and spectating. Queue as you normally would. When a prompt shows, always stand; if a match starts mid-break, sit down and play.
6. Press Ctrl+Alt+M when each match's end screen appears, and Ctrl+Alt+X whenever a prompt shows at a bad moment.
7. After the session, add a `notes.txt` to its log folder with a line or two: did prompts come at good moments, and did standing get in the way of queuing?
8. On Derrick's laptop, ask Claude Code to read the log folder. On the teammate's, zip it and send it back.

## v0 is done when

- All four stages are built and every test passes.
- On Derrick's laptop, per-app traffic matches Task Manager (within 10% over 2 minutes).
- Across 3+ round-based matches there are no prompts during matches: wrong-time flags are 0, or each one is explained by the logs.
- Every tester-marked match end is detected within 30 seconds.
- Each session writes a summary that includes the longest stretch without a break.
- The teammate's laptop has at least one logged session, so v0.1 can compare traffic levels across two PCs.

## What we'll measure

- **Longest stretch without a break per session:** the number that tracks the actual problem. It can include time away from the PC; `idle_s` lets us estimate and subtract that afterwards.
- Breaks completed (and partial) as a share of prompts shown. Testers always stand, so this shows how often a match cuts a break short, not whether players are willing.
- Wrong-time flags per hour of play.
- Match ends detected against tester marks, and the delay.

## Not in v0

- "Not now"/snooze, a dismiss button, shadow mode
- Away detection, or any other rule based on keyboard or mouse input. v0 only logs the time since the last input
- Other games, macOS, accounts or cloud sync, stats screens, an installer or .exe packaging
- Specific exercises such as squats: science-based moves come after v0
- Progressive overload, for example frequency (new users start at 60 minutes and step down towards 30), then duration (2 → 3 minutes), then intensity (standing → squats). v0's 30 minutes is a test setting, not a decision about where new users start
- Motivation features: profile, friends, leaderboards
- Calendar link
- Confirming that users actually moved, for example opt-in webcam checks or rep counting
- Other queue-based games: Apex Legends, Overwatch, Marvel Rivals, Rainbow Six Siege, League of Legends, Dota 2, Fortnite
- Screen checks, streamer features, the cat mascot, the learner segment

## Evidence so far

- **21 Oct 2026 test:** Chinese VALORANT deathmatch, party voice on. A phone filmed Task Manager's per-app Network column, and readings were taken every 0.5 s and checked by eye.
  - Lobby (28 s): 0.1 Mbps or less 84% of the time, with brief spikes to 0.3, 0.5 and 1.1.
  - Match (37.5 s): 0.2–1.6 Mbps, median 0.4.
  - 10-second medians: lobby at most 0.1, match at least 0.3.
  - Loading (about the first second) read like the lobby.
  - VALORANT's CPU: about 10% in the lobby, about 25% in the match.
- **11 Nov 2026 test:** one Chinese VALORANT deathmatch on Derrick's laptop, recorded once a second by Rise's `--monitor` (ETW).
  - Menus about 6 kbit/s. Match: 10-second medians 274–475 kbit/s, typically about 400, in line with 21 Oct. Single seconds dipped as low as 73, but never stayed below 130 for more than 2 seconds in a row.
  - Match end: after the winning kill, players can still move for about 6 s before the end screen. Match traffic carried on for a few seconds after the end screen, then stopped. The tester queued again about 12 s after the end screen.
  - Replayed through the detector, the default settings report the match end about 31 s after the end screen, about 19 s after the requeue. The shortest settings tried (3-second median, 3-second exit hold) report it about 1 s after the requeue. These timings include Rise's reading delay of about 2 s, and allow for the tester having read times off the monitor's display, which runs 2–3 s behind. So with traffic alone, the prompt can at best tie with a player who queues straight away.
  - Upload alone separated match from menus more cleanly than total traffic. In the match, the game uploaded at least 34 kbit/s every second (median 144). In the menus, upload was below 40 kbit/s in 98 of 104 seconds.
- **25 Nov 2026, Derrick's laptop, admin `--monitor` on Edge:**
  - Rise's 60-second average matched Resource Monitor within 2% at 1 and 2 minutes (build stage 1's check).
  - Asking Windows to flush the trace on demand was accepted, but 93% of events still arrived more than 0.2 s after it. Rise now tunes its wait after each flush between 0.2 and 0.9 s, and the monitor's summary reports how late events arrive.
  - 28 Nov rerun: even at the 0.9 s limit, 94% came late. Events arrived 1 to 2 s after the end of their second (half within 1.0 s, 99% within 2.0 s), so the flush doesn't help on this laptop and readings are about 1 to 2 s behind, as before. Harmless for the detector (10-second medians). The teammate's `--monitor` summary will show whether their PC is the same.
- **Not yet tested:** round-based modes, being dead and spectating, agent select, other PCs and networks.
- **Fixture:** `tests/fixtures/valorant_cn_deathmatch_2026-10-21.csv`
  - columns: `recording`, `t_seconds`, `valorant_network_mbps`, `valorant_cpu_percent`, `phase`
  - one row every 0.5 s
  - values are Task Manager readings rounded to 0.1 Mbps (1 Mbps = 1,000 kbit/s)
  - For replay, take every other row to get 1 Hz. The first second of the deathmatch recording is marked `loading (likely)`.

## Open questions for v0's logs

- Does traffic stay high while dead and spectating?
- Can the no-admin I/O counters see the game's traffic? Compare `game_io_other_kbps` with the ETW figure.
- Does the prompt show over Fullscreen?
- Does 30 minutes feel right, and does a 2-minute stand fit around queuing? (`notes.txt` and wrong-time flags)
- Does the prompt arrive before testers queue again? Compare `PROMPT_SHOWN` with the tester's match-end mark, and say in `notes.txt`.
- How much of each stretch without a break was time away from the PC? (`idle_s`)
