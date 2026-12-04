"""Release regressions with synthetic frames and local sockets."""

from contextlib import redirect_stdout
import hashlib
from io import StringIO
from math import radians
from pathlib import Path
import runpy
import socket
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ucl.go1 import SendResult
from ucl.highCmd import highCmd
from ucl.lowCmd import lowCmd
from ucl.unitreeConnection import unitreeConnection

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
NEUTRAL = "3fd88be9fa1e300838f357bbe97c47b11cdbc1d168b47fe1b235eaa30bcc0a2d"
STAND = "71eed551e501ce5370082d8b83e05423382ec4b968a3ccbe53640644f4abe94e"
WALK = "ad245612bcd1df457b2270ae39f34ae8c604cb05a712924c31762107ce8274bd"
STOP = "5da10d10815374d5444ba2a1edb5bba038ca57de05fc3eb8f2908154e9b70582"

def load_example(filename, **kwargs):
    with patch.object(sys, "path", [str(EXAMPLES), *sys.path]):
        return runpy.run_path(str(EXAMPLES / filename), **kwargs)


class ReleaseTests(unittest.TestCase):
    def test_original_low_and_high_vectors(self):
        for command, size, flag, digest in (
            (lowCmd(), 614, 255, "2d8c3319a8d664f6ae4ee596aae530f6f44e188a05ed2b405d112ba683392b3d"),
            (highCmd(), 129, 0, NEUTRAL),
        ):
            packet = command.buildCmd()
            self.assertEqual((len(packet), packet[2]), (size, flag))
            self.assertEqual(hashlib.sha256(packet).hexdigest(), digest)

    def test_high_sequence_loopback(self):
        walk = runpy.run_path(str(EXAMPLES / "high_walk.py"))["run_walk"]
        transitions = []
        time_ms = 0

        def wait(seconds):
            nonlocal time_ms
            time_ms += max(1, round(1000 * seconds))

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
            receiver.bind(("127.0.0.1", 0))
            receiver.settimeout(1)
            connection = unitreeConnection((0, *receiver.getsockname(), "127.0.0.1"))
            with connection.sock:
                def send(packet):
                    connection.send(packet)
                    digest = hashlib.sha256(receiver.recv(1024)).hexdigest()
                    if not transitions or transitions[-1][1] != digest:
                        transitions.append((time_ms, digest))

                walk(SimpleNamespace(send=send),
                     clock=lambda: time_ms / 1000, wait=wait)
        self.assertEqual([digest for _, digest in transitions], [NEUTRAL, STAND, WALK, STOP, STAND])
        for (elapsed, _), expected in zip(transitions, (0, 2, 3002, 6002, 8002)):
            self.assertLessEqual(abs(elapsed - expected), 3)

    def test_high_telemetry_file(self):
        data = bytearray(1087)
        data[:2] = b"\xfe\xef"
        data[885], data[890] = 2, 1
        struct.pack_into("<f", data, 911, 0.25)
        result = StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            capture = Path(tmp) / "high.bin"
            capture.write_bytes(data)
            script = EXAMPLES / "read_high_telemetry.py"
            with patch.object(sys, "argv", [str(script), "--capture", str(capture)]):
                with redirect_stdout(result):
                    runpy.run_path(str(script), run_name="__main__")
        self.assertIn("mode 2 gait 1 velocity [0.25", result.getvalue())

    def test_motion_examples_require_consent(self):
        for file, args in (
            ("high_walk.py", ["--local", "127.0.0.1"]),
            ("send_safe.py", ["unused.json", "unused.json"]),
            ("low_position.py", ["unused.json", "--period", ".01", "--seconds", ".01"]),
        ):
            with self.subTest(file=file), patch.object(sys, "argv", [file, *args]):
                with self.assertRaises(SystemExit) as result:
                    load_example(file, run_name="__main__")
                self.assertEqual(result.exception.code, 2)
        step = load_example("rl_policy.py")["step"]
        with self.assertRaises(PermissionError):
            step(None, None)

    def test_hold_ramp_and_rl_template_with_simulated_client(self):
        main = load_example("low_position.py")["main"]
        state = SimpleNamespace(motorState=[SimpleNamespace(q=0.25)] * 12)
        time_seconds = 0
        sent = []

        def wait(seconds):
            nonlocal time_seconds
            time_seconds += seconds

        class Client:
            tripped = False

            def __init__(self, **settings):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                pass

            def read_telemetry(self):
                return state

            def send_safe(self, commands, *, command_at):
                sent.append(commands)
                return SendResult.SENT

        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text('{"local": ["127.0.0.1", 0], "peer": ["127.0.0.1", 8007]}')
            argv = ["low_position.py", str(config), "--enable-motion", "--seconds", ".004",
                    "--period", ".002"]
            simulated = {"Go1Client": Client, "monotonic": lambda: time_seconds, "sleep": wait}
            with patch.dict(main.__globals__, simulated), patch.object(sys, "argv", argv):
                with redirect_stdout(StringIO()):
                    main()
            self.assertTrue(all(m.q == 0.25 for frame in sent for m in frame))
            with patch.dict(main.__globals__, simulated):
                with patch.object(sys, "argv", [*argv, "--joint", "0", "--delta-deg", "2"]):
                    with redirect_stdout(StringIO()):
                        main()
        self.assertAlmostEqual(sent[-1][0].q, 0.25 + radians(2))
        self.assertEqual(sent[-1][1].q, 0.25)
        self.assertEqual((sent[-1][0].Kp, sent[-1][0].Kd), (5, 0.5))
        step = load_example("rl_policy.py")["step"]
        self.assertIs(step(Client(), lambda state: sent[-1], enable_motion=True), SendResult.SENT)
