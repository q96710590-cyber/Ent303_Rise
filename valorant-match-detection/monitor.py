"""The --monitor mode (build stage 1): one app's network traffic, once a second.

Per-process figures come from ETW (needs admin) and the whole-PC figure from
psutil. Everything printed is also saved to logs/<time>_monitor/, so a run can
be compared with Task Manager or Resource Monitor afterwards. Lines reach the
console through a BackgroundPrinter, so a paused console can't stop readings.
"""

import csv
import os
import time
from collections import deque
from datetime import datetime

from console import BackgroundPrinter
from sensors.etw_net import EtwError, EtwNetSensor
from sensors.system import PcTraffic, find_pids
from sensors.traffic_buckets import kbps

CSV_COLUMNS = ["t", "wall_time", "pids", "send_kbps", "recv_kbps", "game_kbps",
               "source", "pc_kbps"]
HEADER = ("     t  pids      send      recv     total | 60 s average | 2 min average |  whole PC\n"
          "     s          kbit/s    kbit/s    kbit/s |        B/s   |      kbit/s   |    kbit/s")
BYTES_PER_KBIT = 125  # 1 kbit/s = 125 bytes/s


def bytes_for_pids(by_pid, pids):
    """Total (sent, received) bytes of the given process IDs."""
    sent = sum(by_pid[pid][0] for pid in pids if pid in by_pid)
    received = sum(by_pid[pid][1] for pid in pids if pid in by_pid)
    return sent, received


def mean_of_last(values, count):
    """Mean of the last `count` values, or of all of them if there are fewer."""
    recent = list(values)[-count:]
    return sum(recent) / len(recent) if recent else 0.0


def run(process_names, log_root="logs"):
    folder = os.path.join(log_root, datetime.now().strftime("%Y-%m-%d_%H%M%S") + "_monitor")
    os.makedirs(folder)
    printer = BackgroundPrinter()
    try:
        with open(os.path.join(folder, "monitor.txt"), "w", encoding="utf-8") as text_file, \
                open(os.path.join(folder, "monitor.csv"), "w", newline="", encoding="utf-8") as csv_file:

            def say(text=""):
                printer.show(text)
                text_file.write(text + "\n")
                text_file.flush()

            rows = csv.writer(csv_file)
            rows.writerow(CSV_COLUMNS)
            _monitor(process_names, say, rows, csv_file)
            say(f"Saved to {folder}")
    finally:
        printer.close()
    return 0


def _monitor(process_names, say, rows, csv_file):
    names = ", ".join(process_names)
    say(f"Rise traffic monitor: {names}")
    sensor = EtwNetSensor()
    try:
        sensor.start()
    except EtwError as error:
        sensor = None
        say(f"WARNING: no per-process traffic. {error}")
        if error.needs_admin:
            say("Per-process traffic needs administrator rights: use run_rise_admin.bat --monitor ...")
        say("Showing whole-PC traffic only.")
    else:
        say(f"Per-process traffic from ETW session '{sensor.session_name}'. Readings are about"
            " 1 to 2 s behind; the summary at the end shows how late Windows delivers them here.")
    say("Press Ctrl+C to stop.")
    say()
    say(HEADER)

    pc = PcTraffic()
    recent = deque(maxlen=120)  # total kbit/s of the app, one entry per second
    t = app_bytes = 0
    pc_kbps_sum = 0.0
    next_tick = time.monotonic() + 1
    told_about_flush = False
    try:
        while True:
            if sensor:  # read just after each whole second, when it's ready
                time.sleep(sensor.seconds_until_next_read())
            else:
                time.sleep(max(0.0, next_tick - time.monotonic()))
                next_tick = max(next_tick + 1, time.monotonic())
            seconds, by_pid = sensor.read() if sensor else (1, {})
            if sensor and not sensor.is_running():
                say("The ETW trace stopped unexpectedly.")
                break
            if sensor and sensor.flush_error and not told_about_flush:
                say(f"WARNING: Windows refused to flush the trace ({sensor.flush_error}). "
                    "Readings are now about 2 seconds behind.")
                told_about_flush = True
            if seconds == 0:
                continue  # ETW has no complete second yet
            pids = find_pids(process_names)
            pc_kbps = sum(pc.read())
            t += seconds
            pc_kbps_sum += pc_kbps * seconds
            wall_time = datetime.now().isoformat(timespec="seconds")
            if sensor is None:
                say(f"{t:6d} {len(pids):5d}         -         -         - |"
                    f"          -   |           -   | {pc_kbps:9.1f}")
                rows.writerow([t, wall_time, len(pids), "", "", "", "pc-wide", f"{pc_kbps:.1f}"])
            else:
                sent, received = bytes_for_pids(by_pid, pids)
                app_bytes += sent + received
                send_kbps, recv_kbps = kbps(sent, seconds), kbps(received, seconds)
                total_kbps = send_kbps + recv_kbps
                recent.extend([total_kbps] * seconds)
                say(f"{t:6d} {len(pids):5d} {send_kbps:9.1f} {recv_kbps:9.1f} {total_kbps:9.1f} |"
                    f" {mean_of_last(recent, 60) * BYTES_PER_KBIT:10,.0f}   |"
                    f" {mean_of_last(recent, 120):11.1f}   | {pc_kbps:9.1f}")
                rows.writerow([t, wall_time, len(pids), f"{send_kbps:.1f}", f"{recv_kbps:.1f}",
                               f"{total_kbps:.1f}", "etw", f"{pc_kbps:.1f}"])
            csv_file.flush()
    except KeyboardInterrupt:
        pass
    finally:
        if sensor:
            sensor.stop()

    say()
    say(f"Stopped after {t} s of readings.")
    if t == 0:
        return
    if sensor:
        last = mean_of_last(recent, 120)
        say(f"{names}, last {min(t, 120)} s: {last:.1f} kbit/s = {last / 1000:.3f} Mbps"
            f" = {last * BYTES_PER_KBIT:,.0f} B/s")
        whole = kbps(app_bytes, t)
        say(f"{names}, whole run: {whole:.1f} kbit/s = {whole / 1000:.3f} Mbps"
            f" = {whole * BYTES_PER_KBIT:,.0f} B/s")
        say(f"ETW: {sensor.events_seen:,} network events counted, {sensor.events_lost:,} lost,"
            f" {sensor.buffers_lost:,} buffers lost.")
        late_share = sensor.late_events / sensor.events_seen if sensor.events_seen else 0
        say(f"Late events (counted in the following second): {sensor.late_events:,}"
            f" ({late_share:.1%}). On-demand flush: "
            f"{'refused, ' + sensor.flush_error if sensor.flush_error else 'accepted'}.")
        lags = [sensor.arrival_lag_s(share) for share in (0.5, 0.95, 0.99)]
        if None not in lags:
            say("Events arrived this long after the end of their second: half within"
                f" {lags[0]:.2f} s, 95% within {lags[1]:.2f} s, 99% within {lags[2]:.2f} s.")
        say(f"Rise's wait after each flush, tuned to this PC: {sensor.tuner.wait_s:.2f} s.")
        if sensor.callback_errors:
            say(f"WARNING: {sensor.callback_errors:,} events could not be read.")
        if sensor.uses_event_times is False:
            say("WARNING: ETW's time stamps looked wrong, so events were timed on arrival;"
                " single readings are less exact.")
    say(f"Whole PC, whole run: {pc_kbps_sum / t:.1f} kbit/s")
