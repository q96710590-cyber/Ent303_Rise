# Rise: VALORANT match detection (Windows)

**English** | [中文](README.zh-CN.md)

This folder is Derrick's part of Rise: a small Windows program that tells, from the PC's own signals, whether a VALORANT match is on. Every 30 minutes it asks you to stand for 2 minutes, but only between matches. It is separate from the macOS app in the rest of this repository.

The full plan is in [MVP.md](MVP.md). This page is the test guide for a teammate with the Chinese client (无畏契约).

## What we need from you

Derrick's laptop has tested the traffic readings, but his game has crashed since the latest 无畏契约 update, so we need a second PC to finish the game test. You'll:

1. Install Python and check Rise on your PC (about 15 minutes, no game).
2. Calibrate it to your PC (about 5 minutes, one match).
3. Play at least 3 normal matches with Rise running (1 to 2 hours), standing when it asks.
4. Send Derrick the `logs` folder and a few lines of notes.

## What Rise does, and doesn't do

Rise only reads data that Windows already keeps:

- how much network traffic the game sends and receives each second (Windows event tracing; needs administrator rights);
- whether the game is running (process names), and its CPU and disk use;
- how many seconds since you last touched the keyboard or mouse (one number, never which keys).

It never reads or changes the game's memory, injects code, hooks the keyboard or mouse, captures the screen or audio, or talks to the game. Everything it records stays on your PC, in `logs`, until you send it.

> **Please read:** Derrick's game crashed twice while Rise's calibration step was running. He thinks the latest 无畏契约 update is to blame: an older version of the game crashed the same way until an update fixed it. That isn't confirmed yet, so the steps below go from least to most involved. If the game crashes or anti-cheat (ACE) shows any warning while Rise is running, **stop and tell Derrick** instead of retrying.

## 1. Install Python and psutil (once)

1. Download Python 3.11 or newer from <https://www.python.org/downloads/>. In the installer, **tick "Add python.exe to PATH"**, then click Install Now.
2. Open a new Command Prompt (press Windows key, type `cmd`, Enter) and check:

   ```bat
   python --version
   ```

   It should say Python 3.11 or higher.
3. Install the one library Rise needs:

   ```bat
   python -m pip install psutil
   ```

   If that's very slow, use a mirror instead: `python -m pip install psutil -i https://pypi.tuna.tsinghua.edu.cn/simple`

## 2. Get the code

- **Easiest:** download <https://github.com/q96710590-cyber/Ent303_Rise/archive/refs/heads/valorant-match-detection.zip>, unzip it, and open the `valorant-match-detection` folder inside.
- **With git:** `git clone -b valorant-match-detection https://github.com/q96710590-cyber/Ent303_Rise.git`
- **If GitHub is slow or blocked:** ask Derrick to send you the folder as a zip.

All the commands below are typed in a Command Prompt **opened in the `valorant-match-detection` folder**: open the folder in File Explorer, click the address bar, type `cmd`, and press Enter.

## 3. Check Rise on your PC (no game, no admin)

1. Run the tests. The last line should say `OK`:

   ```bat
   python -m unittest discover tests
   ```

2. Start Rise in quick practice mode:

   ```bat
   python rise.py --simulate --fast
   ```

   - The console lists Rise's hotkeys. A line starting with **WARNING** means another program already uses that key: tell Derrick, or change it in `config.json` (for example `"ctrl+alt+j"`). Also check none of them clash with your own VALORANT keybinds.
   - After 30 seconds a small box appears at the top of the screen: "Time to stand up". Click **I'm up**: a 12-second countdown runs, then "Done".
   - Try the keys: **Ctrl+Alt+U** (I'm up; with no box showing it starts a break, press it again when you're back), **Ctrl+Alt+S** (pretend a match starts, which hides the box), **Ctrl+Alt+T** (test box).
   - While the box shows, type in another window, such as Notepad. Your typing should stay in that window: Rise must never take the keyboard.
3. Press **Ctrl+C** in the console to stop.

## 4. Confirm the game's process names (once)

Start 无畏契约. Open Task Manager (Ctrl+Shift+Esc), go to the **Details** tab, and look for `VALORANT-Win64-Shipping.exe` and `VALORANT.exe`. If the names are different on your PC, put yours in `config.json` under `"game_process_names"`, and tell Derrick.

## 5. Play one match without Rise

Play one normal match **without Rise running**. This tells us your game is stable on its own, so that a later crash points at Rise. If the game crashes here, Rise isn't the cause: tell Derrick and stop.

## 6. Calibrate Rise to your PC (admin, one match)

Different PCs and networks have different traffic levels, so Rise measures yours.

1. Start 无畏契约 and stay in the menus.
2. In the Command Prompt in the Rise folder, run the line below. Windows asks "Do you want to allow this app to make changes?": click **Yes**. A new black window titled *Administrator* opens; Rise runs in there.

   ```bat
   run_rise_admin.bat --calibrate
   ```

3. Follow what it says:
   - Stay in the menus, **don't queue**, and press **Enter** in Rise's window. It measures 60 seconds.
   - Then queue for a match (Deathmatch is fine). **Once you've spawned in**, press **Ctrl+Alt+M** (no need to leave the game). It measures 120 seconds of play. Keep playing.
4. Rise prints the two new thresholds and saves them in `config.json`. If it warns that the levels are too close, make sure you were really in a match, and try once more.

## 7. The real test (admin, 3+ matches)

1. **Before you start playing**, start Rise normally. Click **Yes** to Windows, as before:

   ```bat
   run_rise_admin.bat
   ```

2. **Display test, in the menus:** with VALORANT in **Fullscreen**, press **Ctrl+Alt+T**. A "Test prompt" box should show at the top of the screen for 5 seconds, while the game keeps running normally. If the box doesn't show, or the game minimises, switch VALORANT to **Windowed Fullscreen** and try again. Note which one worked.
3. **Play 3 or more Unrated or Swiftplay matches.** Include at least one long stretch where you're dead and spectating. Queue as you normally would.
4. **When Rise asks you to stand** (about every 30 minutes, between matches), always stand. Click **I'm up** or press **Ctrl+Alt+U**. If a match starts while you're standing, sit down and play: the box hides by itself.
5. **Press Ctrl+Alt+M** when each match's end screen appears. This tells us when matches really ended.
6. **Press Ctrl+Alt+X** whenever the box appears at a bad moment, such as during a match.
7. **Leaving your desk** (food, a call)? Press **Ctrl+Alt+U** as you leave: the box says "On a break". Press it again when you're back. (If the stand box is already showing, press it twice as you leave.)
8. When you're done, press **Ctrl+C** in Rise's window. Closing the window also works.

## 8. Send the results to Derrick

1. In the Rise folder, open `logs`. The newest folder is your session. Add a file `notes.txt` to it with a few lines:
   - Did the stand prompts come at good moments?
   - Did standing get in the way of queuing?
   - Did the test box show in Fullscreen, or only in Windowed Fullscreen?
   - Did the game crash, lag or behave oddly at any point?
2. Right-click the whole `logs` folder, choose **Send to > Compressed (zipped) folder**, and send the zip to Derrick.

The logs hold numbers only: traffic per second, CPU and disk use, idle seconds, and Rise's own events. There are no screenshots, keystrokes, chats or window titles.

## Hotkeys

| Keys | What it does |
| --- | --- |
| Ctrl+Alt+U | I'm up. With no box showing, it starts a break; press it again when you're back |
| Ctrl+Alt+X | Wrong time: the box appeared at a bad moment |
| Ctrl+Alt+M | A match just ended (press it at the end screen) |
| Ctrl+Alt+T | Show a test box for 5 seconds |
| Ctrl+Alt+S | Practice mode (`--simulate`) only: pretend a match starts or ends |

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `'python' is not recognized` | Reinstall Python with "Add python.exe to PATH" ticked, then open a new Command Prompt |
| Rise says "no per-process traffic" or "Access is denied" | It wasn't started as administrator: use `run_rise_admin.bat` |
| A hotkey **WARNING** | Another program uses that key: change it in `config.json` |
| The game crashes while Rise is running | Stop Rise (Ctrl+C), write down the time and the step, **don't retry**, and send Derrick the `logs` folder |
| Anti-cheat (ACE) shows any warning | Stop Rise at once and tell Derrick |
| Anything else odd | Ctrl+C stops Rise completely. Send Derrick a photo of Rise's window and the `logs` folder |
