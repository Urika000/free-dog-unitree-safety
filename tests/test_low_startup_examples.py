"""Verify opt-in low-level startup on loopback with synthetic MCU telemetry."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_go1_client import telemetry
from test_release_examples import load_example
from ucl.go1 import Go1Client, SendResult


class ExampleStartupTests(unittest.TestCase):
    def setUp(self):
        startup = load_example("low_startup.py")
        self.wait_for_state = startup["wait_for_low_state"]
        self.stats_type = startup["SendStats"]
        self.peer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(self.peer.close)
        self.peer.bind(("127.0.0.1", 0))
        self.peer.settimeout(1)
        self.settings = dict(local=("127.0.0.1", 0), peer=self.peer.getsockname(),
                             state_timeout=.5, command_timeout=.5)

    def test_existing_stream_never_sends_startup_packet(self):
        with Go1Client(**self.settings) as client:
            self.peer.sendto(telemetry(1), client.local_address)
            self.assertEqual(self.wait_for_state(
                client, request_telemetry=True, timeout=.2
            ).tick, 1)
            self.peer.setblocking(False)
            with self.assertRaises(BlockingIOError):
                self.peer.recv(1024)

    def test_passive_timeout_does_not_send(self):
        with Go1Client(**self.settings) as client:
            with self.assertRaisesRegex(TimeoutError, "Startup packet disabled"):
                self.wait_for_state(client, timeout=.02)
            self.peer.setblocking(False)
            with self.assertRaises(BlockingIOError):
                self.peer.recv(1024)

    def test_active_example_waits_for_valid_telemetry(self):
        main = load_example("send_safe.py")["main"]
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            targets = Path(directory) / "targets.json"
            config.write_text(json.dumps(self.settings))
            targets.write_text(json.dumps([{"q": 0.1}] * 12))
            argv = ["send_safe.py", str(config), str(targets),
                    "--enable-motion", "--request-telemetry", "--wait", ".8"]

            def mcu():
                packet, user = self.peer.recvfrom(1024)
                self.assertEqual(packet[22:562], bytes(540))
                self.peer.sendto(b"invalid", user)
                self.peer.settimeout(.03)
                with self.assertRaises(TimeoutError):
                    self.peer.recv(1024)
                self.peer.settimeout(1)
                self.peer.sendto(telemetry(1), user)
                frame = self.peer.recv(1024)
                self.assertEqual(frame[22:346:27], bytes([10]) * 12)

            with ThreadPoolExecutor(max_workers=1) as pool:
                peer_result = pool.submit(mcu)
                result = StringIO()
                with patch.object(sys, "argv", argv), redirect_stdout(result):
                    main()
                peer_result.result()
        self.assertIn("Active commands sent: 1", result.getvalue())
        self.assertIn("PowerProtect: not tripped", result.getvalue())

    def test_position_example_requests_startup_and_counts_commands(self):
        main = load_example("low_position.py")["main"]
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            config.write_text(json.dumps(self.settings))
            argv = ["low_position.py", str(config), "--enable-motion", "--request-telemetry",
                    "--wait", ".8", "--seconds", ".1", "--period", ".04"]

            def mcu():
                packet, user = self.peer.recvfrom(1024)
                self.assertEqual(packet[22:562], bytes(540))
                self.peer.sendto(telemetry(1), user)
                self.peer.settimeout(.2)
                received = 0
                while True:
                    try:
                        frame = self.peer.recv(1024)
                    except TimeoutError:
                        return received
                    self.assertEqual(frame[22:346:27], bytes([10]) * 12)
                    received += 1
                    self.peer.sendto(telemetry(received + 1), user)

            result = StringIO()
            with ThreadPoolExecutor(max_workers=1) as pool:
                peer_result = pool.submit(mcu)
                with patch.object(sys, "argv", argv), redirect_stdout(result):
                    main()
                count = peer_result.result()
        self.assertGreaterEqual(count, 2)
        self.assertIn(f"Active commands sent: {count};", result.getvalue())
        self.assertRegex(result.getvalue(), r"rate: [0-9.]+ Hz")

    def test_startup_is_attempted_once_when_peer_is_silent(self):
        with Go1Client(**self.settings) as client:
            with self.assertRaisesRegex(TimeoutError, "One mode=0 startup packet was sent"):
                self.wait_for_state(client, request_telemetry=True, timeout=.02)
            packet = self.peer.recv(1024)
            self.assertEqual(packet[22:562], bytes(540))
            self.peer.setblocking(False)
            with self.assertRaises(BlockingIOError):
                self.peer.recv(1024)

    def test_status_distinguishes_active_and_trip_packets(self):
        stats = self.stats_type()
        results = iter([SendResult.SENT, SendResult.SENT, SendResult.POWER_TRIPPED])

        class Client:
            tripped = False

            def send_safe(self, commands, *, command_at):
                result = next(results)
                self.tripped = result is SendResult.POWER_TRIPPED
                return result

        client = Client()
        with patch.dict(stats.send.__globals__, {"monotonic": iter([1., 1.01]).__next__}):
            for _ in range(3):
                stats.send(client, [], command_at=0)
        self.assertEqual(
            stats.summary(client),
            "Active commands sent: 2; rate: 100.0 Hz; PowerProtect: tripped; trip packets sent: 1"
        )
