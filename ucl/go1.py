"""Caller-driven low-level Go1 client over the Free-Dog UDP transport."""

from enum import Enum
import socket
import struct
from threading import Lock
from time import monotonic, time

from ucl.unitreeConnection import unitreeConnection
from ucl.unitree_safety import (
    Go1Safety, Rejected, decode_low_state, encode_native_command,
)


# Linux x86_64/aarch64 use the same 64-bit timeval layout.
_TIMESTAMP = getattr(socket, "SO_TIMESTAMP", 29)
_TIMEVAL = struct.Struct("=qq")


class SendResult(Enum):
    SENT = "sent"
    POWER_TRIPPED = "power_tripped"


class Go1Client:
    """Open one UDP session. The caller schedules reads and sends."""

    def __init__(self, *, local, peer, state_timeout, command_timeout,
                 power_factor=9, collision=None):
        peer = (socket.gethostbyname(peer[0]), peer[1])
        self._guard = Go1Safety(peer=peer, state_timeout=state_timeout,
                                command_timeout=command_timeout,
                                power_factor=power_factor, collision=collision)
        self._peer = peer
        self._state_timeout = state_timeout
        self._lock = Lock()
        self._latest = None
        self._clock_offset = time() - monotonic()
        self._connection = unitreeConnection((local[1], peer[0], peer[1], local[0]))
        self._socket = self._connection.sock
        try:
            self._socket.setsockopt(socket.SOL_SOCKET, _TIMESTAMP, 1)
            self._socket.bind(local)
            self._socket.setblocking(False)
        except BaseException:
            self._socket.close()
            raise

    @property
    def local_address(self):
        return self._socket.getsockname()

    @property
    def tripped(self):
        return self._guard.tripped

    def close(self):
        with self._lock:
            self._socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _poll(self):
        # Bound work per call even if another sender floods the socket.
        for _ in range(64):
            try:
                packet, ancillary, flags, sender = self._socket.recvmsg(
                    820, socket.CMSG_SPACE(_TIMEVAL.size)
                )
            except BlockingIOError:
                break
            if sender != self._peer or flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC):
                continue
            stamp = next((data for level, kind, data in ancillary
                          if level == socket.SOL_SOCKET and kind == _TIMESTAMP), None)
            if stamp is None or len(stamp) != _TIMEVAL.size:
                continue
            seconds, microseconds = _TIMEVAL.unpack(stamp)
            wall_stamp = seconds + microseconds / 1e6
            wall_now, now = time(), monotonic()
            if wall_stamp > wall_now:
                continue
            received_at = min(wall_stamp - self._clock_offset, now - (wall_now - wall_stamp))
            if not 0 <= now - received_at <= self._state_timeout:
                continue
            try:
                state = decode_low_state(packet)
            except Rejected:
                continue
            if self._latest is not None:
                previous_tick = self._latest[2]
                if not 0 < (state.tick - previous_tick) % (1 << 32) < (1 << 31):
                    continue
            self._latest = packet, received_at, state.tick

        if self._latest is not None and monotonic() - self._latest[1] <= self._state_timeout:
            return self._latest
        return None

    def read_telemetry(self):
        """Return the latest fresh LowState or None, without sending anything."""
        with self._lock:
            latest = self._poll()
            return decode_low_state(latest[0]) if latest is not None else None

    def send_safe(self, commands, *, command_at):
        """Send one checked frame. command_at is the monotonic target creation time."""
        with self._lock:
            if self._guard.tripped:
                raise Rejected("Unitree power protection latched")
            latest = self._poll()
            if latest is None:
                raise Rejected("missing or stale telemetry")
            packet, received_at, _ = latest
            wire = self._guard.build(packet, sender=self._peer, received_at=received_at,
                                     commands=commands, command_at=command_at)
            self._connection.send(wire)
            return SendResult.POWER_TRIPPED if self._guard.tripped else SendResult.SENT

    def request_telemetry(self):
        """Explicitly send a mode-0 LowCmd to start exchange with an idle MCU."""
        with self._lock:
            if self._guard.tripped:
                raise Rejected("Unitree power protection latched")
            # This packet is for explicit startup, with all drive fields zero.
            import robot_interface as sdk

            cmd = sdk.LowCmd()
            cmd.head = [0xFE, 0xEF]
            cmd.levelFlag = 0xFF
            cmd.bandWidth = 0xC03A
            self._connection.send(encode_native_command(cmd))
