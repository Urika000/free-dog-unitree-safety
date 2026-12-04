"""Go1 low-level protection using the official Unitree Python binding."""

from enum import Enum
from math import isfinite
from numbers import Integral, Real
import struct
from time import monotonic

import crcmod

from ucl.common import encryptCrc
from ucl.complex import motorCmd
from ucl.lowState import lowState


_HEAD = b"\xfe\xef\xff"
_TRAILER = b"\xfe\xef" + bytes(11)
_crc = crcmod.mkCrcFun(0x104C11DB7, initCrc=0xFFFFFFFF, rev=False)
_MOTOR_WIRE = struct.Struct("<BffhHHIII")
_COMMAND_FIELDS = ("mode", "q", "dq", "tau", "Kp", "Kd")
_STATE_FIELDS = ("mode", "q", "dq", "ddq", "tauEst", "q_raw", "dq_raw",
                 "ddq_raw", "temperature", "reserve")


class Rejected(ValueError):
    """No command packet was produced."""


def _wire_crc(packet):
    count = len(packet) // 4 - 1
    words = struct.unpack_from(f"<{count}I", packet)
    return struct.pack("<I", _crc(struct.pack(f">{count}I", *words)))


def decode_low_state(packet):
    """Decode a checked Go1 datagram, including the observed MCU trailer."""
    if len(packet) == 820 and packet[807:] == _TRAILER:
        packet = packet[:807]
    if len(packet) != 807 or packet[:3] != _HEAD:
        raise Rejected("invalid LowState framing")
    if packet[-4:] != _wire_crc(packet):
        raise Rejected("invalid LowState CRC")
    state = lowState()
    state.parseData(packet)
    imu = state.imu
    values = [*imu.quaternion, *imu.gyroscope, *imu.accelerometer, *imu.rpy]
    for motor in state.motorState:
        values.extend(getattr(motor, name) for name in _STATE_FIELDS[1:8])
    if not all(map(isfinite, values)):
        raise Rejected("non-finite LowState")
    return state


def to_native_state(sdk, state):
    native = sdk.LowState()
    native.head = [0xFE, 0xEF]
    for name in ("levelFlag", "frameReserve", "bandWidth", "footForce",
                 "footForceEst", "tick", "wirelessRemote"):
        setattr(native, name, getattr(state, name))
    for name in ("SN", "version"):
        setattr(native, name, struct.unpack("<2I", getattr(state, name)))
    for name in ("reserve", "crc"):
        setattr(native, name, int.from_bytes(getattr(state, name), "little"))
    for name in ("quaternion", "gyroscope", "accelerometer", "rpy", "temperature"):
        setattr(native.imu, name, getattr(state.imu, name))
    for name in ("version_h", "version_l", "bms_status", "SOC", "current",
                 "cycle", "BQ_NTC", "MCU_NTC", "cell_vol"):
        setattr(native.bms, name, getattr(state.bms, name))
    motors = native.motorState
    for target, source in zip(motors, state.motorState):
        for name in _STATE_FIELDS:
            setattr(target, name, getattr(source, name))
    native.motorState = motors
    return native


def to_native_command(sdk, commands):
    """Map 12 Free-Dog motorCmds in FR, FL, RR, RL order into official LowCmd."""
    try:
        commands = tuple(commands)
    except TypeError as error:
        raise Rejected("expected 12 motor commands") from error
    if len(commands) != 12:
        raise Rejected("expected 12 motor commands")
    native = sdk.LowCmd()
    native.head = [0xFE, 0xEF]
    native.levelFlag = 0xFF
    native.bandWidth = 0xC03A
    motors = native.motorCmd
    for target, source in zip(motors, commands):
        if not isinstance(source, motorCmd):
            raise Rejected("expected Free-Dog motorCmd values")
        mode = source.mode.value if isinstance(source.mode, Enum) else source.mode
        values = (source.q, source.dq, source.tau, source.Kp, source.Kd)
        if not isinstance(mode, Integral) or mode != 10 or not all(
                isinstance(value, Real) for value in values):
            raise Rejected("expected finite servo commands with nonnegative gains")
        try:
            values = tuple(map(float, values))
        except OverflowError as error:
            raise Rejected("motor command outside float32 representation") from error
        if not all(map(isfinite, values)) or min(values[3:]) < 0:
            raise Rejected("expected finite servo commands with nonnegative gains")
        for name, value in zip(_COMMAND_FIELDS, (int(mode), *values)):
            setattr(target, name, value)
        if not all(isfinite(getattr(target, name)) for name in _COMMAND_FIELDS[1:]):
            raise Rejected("motor command outside float32 representation")
        tau, kp, kd = _fixed_point(target)
        if not (-32768 <= tau <= 32767 and 0 <= kp <= 65535 and 0 <= kd <= 65535):
            raise Rejected("motor command outside wire representation")
    for motor in motors[12:]:
        motor.mode, motor.q, motor.dq = 10, 2.146e9, 16000
    native.motorCmd = motors
    return native


def _fixed_point(motor):
    return int(motor.tau * 256), int(motor.Kp * 32), int(motor.Kd * 16)


def encode_native_command(command):
    """Serialize official LowCmd values onto the Free-Dog UDP wire."""
    packet = bytearray(614)
    struct.pack_into("<4B4IH", packet, 0, *command.head, command.levelFlag,
                     command.frameReserve, *command.SN, *command.version,
                     command.bandWidth)
    for index, motor in enumerate(command.motorCmd):
        try:
            _MOTOR_WIRE.pack_into(packet, 22 + index * _MOTOR_WIRE.size,
                                  motor.mode, motor.q, motor.dq,
                                  *_fixed_point(motor), *motor.reserve)
        except (OverflowError, ValueError, struct.error) as error:
            raise Rejected("motor command outside wire representation") from error
    packet[562:566] = bytes([command.bms.off, *command.bms.reserve])
    packet[566:606] = bytes(command.wirelessRemote)
    struct.pack_into("<I", packet, 606, command.reserve)
    packet[-4:] = encryptCrc(_wire_crc(packet))
    return bytes(packet)


class Go1Safety:
    """One single-threaded control session with a persistent Unitree Safety."""

    def __init__(self, *, peer, state_timeout, command_timeout, collision=None, power_factor=9):
        import robot_interface as sdk

        if type(power_factor) is not int or not 1 <= power_factor <= 10:
            raise ValueError("power_factor must be an integer from 1 to 10")
        for timeout in (state_timeout, command_timeout):
            if not isfinite(timeout) or timeout <= 0:
                raise ValueError("timeouts must be finite and positive")
        if collision is not None and not collision.available:
            raise ValueError("a working collision checker is required")
        self._sdk = sdk
        self._safety = sdk.Safety(sdk.LeggedType.Go1)
        self._peer = peer
        self._state_timeout = state_timeout
        self._command_timeout = command_timeout
        self._collision = collision
        self._power_factor = power_factor
        self._tick = None
        self._tripped = False

    @property
    def tripped(self):
        """Whether the last native power trip latched this session."""
        return self._tripped

    def _check_age(self, received_at, command_at):
        now = monotonic()
        if not all(isinstance(stamp, Real) and isfinite(stamp)
                   for stamp in (received_at, command_at)):
            raise Rejected("invalid monotonic timestamp")
        if not 0 <= now - received_at <= self._state_timeout:
            raise Rejected("stale telemetry")
        if not 0 <= now - command_at <= self._command_timeout:
            raise Rejected("stale user command")

    def build(self, packet, *, sender, received_at, commands, command_at):
        """Return one checked UDP packet. Timestamps use the local monotonic clock."""
        if self._tripped:
            raise Rejected("Unitree power protection latched")
        if sender != self._peer:
            raise Rejected("unexpected telemetry sender")
        if commands is None or command_at is None:
            raise Rejected("missing user command")
        self._check_age(received_at, command_at)
        state = decode_low_state(packet)
        if self._tick is not None and not 0 < (state.tick - self._tick) % (1 << 32) < (1 << 31):
            raise Rejected("duplicate or out-of-order telemetry")
        native = to_native_command(self._sdk, commands)
        self._safety.PositionLimit(native)
        state_native = to_native_state(self._sdk, state)
        self._check_age(received_at, command_at)
        self._tick = state.tick
        result = self._safety.PowerProtect(native, state_native, self._power_factor)
        if result < 0:
            self._tripped = True
        elif self._collision is not None:
            start = [motor.q for motor in state.motorState[:12]]
            target = [motor.q for motor in native.motorCmd[:12]]
            if not self._collision.check_path(start, target):
                raise Rejected("self-collision check failed")
        wire = encode_native_command(native)
        if not self._tripped:
            self._check_age(received_at, command_at)
        return wire
