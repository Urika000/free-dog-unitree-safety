"""Offline checks with the official Go1 Python binding and saved MCU frames."""

import hashlib
import os
from pathlib import Path
import struct
from time import monotonic
import unittest

import robot_interface as sdk

from test_go1_client import telemetry

from ucl.common import genCrc
from ucl.complex import motorCmd
from ucl.unitree_safety import (
    Go1Safety, Rejected, decode_low_state, encode_native_command,
    to_native_command, to_native_state,
)


PEER = ("127.0.0.1", 8007)


class TestCollision:
    available = True

    def __init__(self):
        self.clear = True
        self.target = None

    def check_path(self, start, target):
        self.target = target
        return self.clear


class SafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        capture_dir = os.environ.get("GO1_CAPTURE_DIR")
        cls.captures = (sorted(Path(capture_dir).glob("go1_lowstate_*.bin"))
                        if capture_dir else [])
        if capture_dir and not cls.captures:
            raise ValueError(f"No Go1 captures in {capture_dir}")

    def setUp(self):
        self.collision = TestCollision()
        self.guard = Go1Safety(peer=PEER, state_timeout=1, command_timeout=1,
                               collision=self.collision, power_factor=9)
        self.capture = self.captures[0].read_bytes() if self.captures else telemetry(1)
        self.commands = [motorCmd(mode=10, q=(0, 0.8, -1.6)[i % 3],
                                  tau=-0.123, Kp=40.57, Kd=2.37) for i in range(12)]

    def build(self, packet=None, **changes):
        now = monotonic()
        inputs = dict(sender=PEER, received_at=now, commands=self.commands, command_at=now)
        inputs.update(changes)
        return self.guard.build(self.capture if packet is None else packet, **inputs)

    def test_real_state_mapping(self):
        if not self.captures:
            self.skipTest("set GO1_CAPTURE_DIR to include real Go1 captures")
        for path in self.captures:
            data = path.read_bytes()
            state = decode_low_state(data)
            native = to_native_state(sdk, state)
            self.assertEqual(native.imu.quaternion, state.imu.quaternion)
            self.assertEqual(native.bms.SOC, state.bms.SOC)
            self.assertEqual(native.tick, struct.unpack_from("<I", data, 755)[0])
            self.assertEqual(native.footForce, list(struct.unpack_from("<4h", data, 739)))
            for i, motor in enumerate(native.motorState[:12]):
                offset = 75 + i * 32
                self.assertEqual(motor.tauEst, struct.unpack_from("<h", data, offset + 11)[0] / 256)
                self.assertEqual(motor.temperature, struct.unpack_from("<b", data, offset + 23)[0])

    def test_native_wire_vector(self):
        command = to_native_command(sdk, [
            motorCmd(mode=10, q=100, dq=.125, tau=-.123, Kp=40.57, Kd=2.37)
            for _ in range(12)
        ])
        safety = sdk.Safety(sdk.LeggedType.Go1)
        safety.PositionLimit(command)
        wire = encode_native_command(command)
        # Oracle from the official C++ refineCmd with Free-Dog encrypted CRC.
        self.assertEqual(hashlib.sha256(wire).hexdigest(),
                         "6b2458671b62fa3a96e8d6467a091bc779d892eaf6e8b1b178c4650e7575d4f4")

    def test_bad_input_and_replay(self):
        cases = [
            (None, dict(sender=("127.0.0.2", 8007)), "sender"),
            (None, dict(commands=None), "missing"),
            (None, dict(received_at=monotonic() - 2), "stale telemetry"),
            (None, dict(command_at=monotonic() - 2), "stale user command"),
            (self.capture[:-1], {}, "framing"),
            (self.capture[:100] + bytes([self.capture[100] ^ 1]) + self.capture[101:], {}, "CRC"),
        ]
        for data, overrides, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(Rejected, error):
                self.build(data, **overrides)
        self.assertEqual(len(self.build()), 614)
        with self.assertRaisesRegex(Rejected, "duplicate"):
            self.build()

    def test_collision_uses_clamped_target(self):
        self.collision.clear = False
        self.commands[0].q = 100
        with self.assertRaisesRegex(Rejected, "self-collision"):
            self.build()
        self.assertAlmostEqual(self.collision.target[0], 1.047, places=6)

    def test_trip_wire_and_latch(self):
        packet = bytearray(self.capture[:807])
        tick = struct.unpack_from("<I", packet, 755)[0]
        for i in range(12):
            offset = 75 + 32 * i
            struct.pack_into("<f", packet, offset + 5, 30)
            struct.pack_into("<h", packet, offset + 11, -30 * 256)
        for i in range(6):
            struct.pack_into("<I", packet, 755, tick + i)
            packet[-4:] = genCrc(packet[:800])
            wire = self.build(packet)
            self.assertEqual([wire[22 + j * 27] for j in range(12)],
                             [10 if i < 5 else 0] * 12)
        self.assertTrue(self.guard.tripped)
        with self.assertRaisesRegex(Rejected, "latched"):
            self.build()


if __name__ == "__main__":
    unittest.main()
