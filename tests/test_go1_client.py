"""Loopback-only transport and protection checks."""

import socket
import struct
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from ucl.common import genCrc
from ucl.complex import motorCmd
from ucl.go1 import Go1Client, SendResult
from ucl.unitree_safety import Rejected


def telemetry(tick, *, load=False):
    packet = bytearray(807)
    packet[:3] = b"\xfe\xef\xff"
    struct.pack_into("<f", packet, 22, 1)
    for i in range(12):
        struct.pack_into("<Bffhh", packet, 75 + i * 32, 10,
                         (0., .8, -1.6)[i % 3], 30. if load else 0.,
                         0, -30 * 256 if load else 0)
    struct.pack_into("<I", packet, 755, tick)
    packet[-4:] = genCrc(packet[:800])
    return bytes(packet)


class MissingBindingTests(unittest.TestCase):
    def test_guard_refuses_to_open_transport_without_robot_interface(self):
        with patch.dict("sys.modules", {"robot_interface": None}):
            with patch("ucl.go1.unitreeConnection") as transport:
                with self.assertRaises(ModuleNotFoundError):
                    Go1Client(local=("127.0.0.1", 0), peer=("127.0.0.1", 8007),
                              state_timeout=0.1, command_timeout=0.1)
                transport.assert_not_called()


class Go1ClientTests(unittest.TestCase):
    def setUp(self):
        self.peer = self.enter(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        self.peer.bind(("127.0.0.1", 0))
        self.peer.settimeout(0.5)
        self.client = self.enter(Go1Client(local=("127.0.0.1", 0), peer=self.peer.getsockname(),
                                          state_timeout=0.1, command_timeout=0.1))
        self.commands = [motorCmd(mode=10, q=(0, .8, -1.6)[i % 3]) for i in range(12)]

    def enter(self, resource):
        value = resource.__enter__()
        self.addCleanup(resource.__exit__, None, None, None)
        return value

    def emit(self, tick, *, load=False):
        self.peer.sendto(telemetry(tick, load=load), self.client.local_address)

    def send(self):
        return self.client.send_safe(self.commands, command_at=monotonic())

    def assert_no_output(self):
        self.peer.setblocking(False)
        try:
            with self.assertRaises(BlockingIOError):
                self.peer.recv(1024)
        finally:
            self.peer.settimeout(0.5)

    def test_idle_telemetry_and_explicit_start(self):
        self.assertIsNone(self.client.read_telemetry())
        self.assert_no_output()
        self.client.request_telemetry()
        wire = self.peer.recv(1024)
        self.assertEqual(len(wire), 614)
        self.assertEqual(wire[22:562], bytes(540))
        self.emit(1)
        self.assertEqual(self.client.read_telemetry().tick, 1)
        self.assert_no_output()

    def test_freshness_uses_kernel_receive_time_and_no_replay(self):
        self.emit(1)
        sleep(0.15)
        with self.assertRaisesRegex(Rejected, "stale telemetry"):
            self.send()
        self.assert_no_output()

        self.emit(2)
        with self.assertRaisesRegex(Rejected, "stale user command"):
            self.client.send_safe(self.commands, command_at=monotonic() - 0.2)
        with self.assertRaisesRegex(Rejected, "missing user command"):
            self.client.send_safe(None, command_at=monotonic())
        self.assert_no_output()
        self.assertIs(self.send(), SendResult.SENT)
        self.peer.recv(1024)

        self.emit(2)
        self.emit(1)
        with self.assertRaisesRegex(Rejected, "duplicate"):
            self.send()
        self.assert_no_output()

        self.emit(3)
        sleep(0.15)
        self.assert_no_output()
        self.assertIsNone(self.client.read_telemetry())

    def test_trip_transmits_native_damping_once(self):
        for tick in range(1, 7):
            self.emit(tick, load=True)
            result = self.send()
            wire = self.peer.recv(1024)
            self.assertEqual(wire[22:346:27], bytes([10 if tick < 6 else 0]) * 12)
            self.assertIs(result, SendResult.SENT if tick < 6 else SendResult.POWER_TRIPPED)
        self.assertTrue(self.client.tripped)
        self.emit(7)
        with self.assertRaisesRegex(Rejected, "latched"):
            self.send()
        self.assert_no_output()

    def test_close_does_not_send_a_command(self):
        self.emit(1)
        self.assertIs(self.send(), SendResult.SENT)
        self.peer.recv(1024)
        self.client.close()
        self.assert_no_output()

    def test_wrong_sender_and_invalid_command(self):
        stranger = self.enter(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        stranger.sendto(telemetry(1), self.client.local_address)
        self.assertIsNone(self.client.read_telemetry())
        self.emit(2)
        self.commands[0].Kp = float("nan")
        with self.assertRaisesRegex(Rejected, "finite servo"):
            self.send()
        self.commands[0].Kp = 1e5
        with self.assertRaisesRegex(Rejected, "wire representation"):
            self.send()
        self.assert_no_output()
        self.commands[0].Kp = 20
        self.assertIs(self.send(), SendResult.SENT)
        self.peer.recv(1024)
