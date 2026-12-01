"""Tests for the ETW sensor that need no admin rights (Windows only)."""

import ctypes
import sys
import unittest
from unittest import mock

from sensors.traffic_buckets import SecondBuckets

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from sensors import etw_net
    from sensors import etw_structs as w
    from sensors.etw_net import EtwError, EtwNetSensor, net_event_direction

IS_64_BIT = ctypes.sizeof(ctypes.c_void_p) == 8


@unittest.skipUnless(ON_WINDOWS and IS_64_BIT, "64-bit Windows only")
class StructureLayoutTest(unittest.TestCase):
    """Sizes and offsets worked out by hand from Microsoft's documented layouts.

    They guard against a field being added, dropped or retyped by mistake.
    """

    def test_sizes(self):
        expected = {
            w.GUID: 16,
            w.WNODE_HEADER: 48,
            w.EVENT_TRACE_PROPERTIES: 120,
            w.EVENT_TRACE_HEADER: 48,
            w.EVENT_TRACE: 88,
            w.TRACE_LOGFILE_HEADER: 280,
            w.EVENT_TRACE_LOGFILEW: 448,
            w.EVENT_DESCRIPTOR: 16,
            w.EVENT_HEADER: 80,
            w.ETW_BUFFER_CONTEXT: 4,
            w.EVENT_RECORD: 112,
            w.NetEventStart: 8,
        }
        for structure, size in expected.items():
            self.assertEqual(ctypes.sizeof(structure), size, structure.__name__)

    def test_offsets_of_the_fields_the_sensor_reads(self):
        self.assertEqual(w.EVENT_HEADER.TimeStamp.offset, 16)
        self.assertEqual(w.EVENT_HEADER.ProviderId.offset, 24)
        self.assertEqual(w.EVENT_HEADER.EventDescriptor.offset, 40)
        self.assertEqual(w.EVENT_DESCRIPTOR.Opcode.offset, 5)
        self.assertEqual(w.EVENT_RECORD.UserDataLength.offset, 86)
        self.assertEqual(w.EVENT_RECORD.UserData.offset, 96)
        self.assertEqual(w.EVENT_TRACE_LOGFILEW.ProcessTraceMode.offset, 28)
        self.assertEqual(w.EVENT_TRACE_LOGFILEW.EventRecordCallback.offset, 424)
        self.assertEqual(w.EVENT_TRACE_PROPERTIES.LogFileMode.offset, 64)
        self.assertEqual(w.EVENT_TRACE_PROPERTIES.EnableFlags.offset, 72)
        self.assertEqual(w.EVENT_TRACE_PROPERTIES.LoggerNameOffset.offset, 116)

    def test_guid_bytes_are_in_windows_memory_order(self):
        guid = w.make_guid(w.TCPIP_GUID)
        self.assertEqual(guid.Data1, 0x9A280AC0)
        self.assertEqual(guid.Data2, 0xC8E0)
        self.assertEqual(guid.Data3, 0x11D1)
        self.assertEqual(bytes(guid.Data4), bytes.fromhex("84e200c04fb998a2"))
        self.assertEqual(bytes(guid), w.guid_bytes(w.TCPIP_GUID))


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class NetEventDirectionTest(unittest.TestCase):
    def setUp(self):
        self.tcp = w.guid_bytes(w.TCPIP_GUID)
        self.udp = w.guid_bytes(w.UDPIP_GUID)

    def test_send_events_ipv4_and_ipv6(self):
        for event_class in (self.tcp, self.udp):
            self.assertEqual(net_event_direction(event_class, 10), "send")
            self.assertEqual(net_event_direction(event_class, 26), "send")

    def test_receive_events_ipv4_and_ipv6(self):
        for event_class in (self.tcp, self.udp):
            self.assertEqual(net_event_direction(event_class, 11), "receive")
            self.assertEqual(net_event_direction(event_class, 27), "receive")

    def test_other_tcp_events_are_not_counted(self):
        # 12 connect, 13 disconnect, 14 retransmit, 18 TCP copy, 17 fail
        for event_type in (12, 13, 14, 17, 18, 28, 30, 34):
            self.assertIsNone(net_event_direction(self.tcp, event_type))

    def test_other_event_classes_are_not_counted(self):
        other = w.guid_bytes("68fdd900-4a3e-11d1-84f4-0000f80464e3")
        self.assertIsNone(net_event_direction(other, 10))


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class ReadTimingTest(unittest.TestCase):
    """read() with a fake clock and a fake flush, so no admin rights are needed."""

    def setUp(self):
        self.sensor = EtwNetSensor()
        self.ticks = self.sensor._ticks_per_second
        self.sensor._session = (etw_net.SESSION_NAME, etw_net.SESSION_GUID)
        self.sensor._first_second = 100
        self.sensor._buckets = SecondBuckets(100)
        self.now = 0.0
        self.flushes = []
        self.sleeps = []
        self.flush_result = w.ERROR_SUCCESS
        patches = [
            mock.patch.object(etw_net, "_performance_counter", lambda: int(self.now * self.ticks)),
            mock.patch.object(etw_net, "flush_session", self._flush),
            mock.patch.object(etw_net.time, "sleep", self._sleep),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def _flush(self, name, guid):
        self.flushes.append(self.now)
        return self.flush_result

    def _sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def test_flushes_then_hands_out_every_second_that_had_ended(self):
        self.sensor._buckets.add(101, pid=7, sent=125, received=0)
        self.now = 102.02
        self.assertEqual(self.sensor.read(), (2, {7: (125, 0)}))  # seconds 100 and 101
        self.assertEqual(self.flushes, [102.02])
        self.assertEqual(self.sleeps, [0.2])  # the tuned wait starts at its shortest

    def test_a_second_still_under_way_at_the_flush_waits_for_the_next_read(self):
        self.now = 101.99
        self.assertEqual(self.sensor.read(), (1, {}))  # second 100 only, though 101 has ended by now

    def test_falls_back_to_the_timer_when_windows_refuses_the_flush(self):
        self.flush_result = w.ERROR_ACCESS_DENIED
        self.now = 103.02
        self.assertEqual(self.sensor.read(), (1, {}))  # 1.3 s rule: only second 100
        self.assertIn("Windows error 5", self.sensor.flush_error)
        self.assertEqual(self.sleeps, [])
        self.now = 104.02
        self.sensor.read()
        self.assertEqual(len(self.flushes), 1)  # never asks again

    def test_next_read_is_just_after_the_next_whole_second(self):
        self.now = 102.5
        self.assertAlmostEqual(self.sensor.seconds_until_next_read(), 0.52)

    def test_waits_longer_after_late_events(self):
        self.now = 101.02
        self.sensor.read()  # hands out second 100
        self.sensor.events_seen = 100
        for _ in range(5):
            self.sensor._buckets.add(100, pid=7, sent=1, received=0)  # 5 of 100 late
        self.now = 102.02
        self.sensor.read()
        self.assertEqual(self.sleeps[-1], 0.3)

    def test_late_events_are_counted(self):
        self.now = 101.02
        self.sensor.read()  # hands out second 100
        self.sensor._buckets.add(100, pid=7, sent=1, received=0)
        self.assertEqual(self.sensor.late_events, 1)


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class NotAdminTest(unittest.TestCase):
    def test_start_reports_that_admin_is_needed(self):
        if ctypes.windll.shell32.IsUserAnAdmin():
            self.skipTest("running as administrator")
        sensor = EtwNetSensor()
        with self.assertRaises(EtwError) as raised:
            sensor.start()
        self.assertTrue(raised.exception.needs_admin)
        self.assertFalse(sensor.is_running())
        sensor.stop()  # must be harmless when nothing was started


if __name__ == "__main__":
    unittest.main()
