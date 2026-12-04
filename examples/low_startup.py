"""Shared startup and counters for the low-level samples."""

import argparse
from math import isfinite
from time import monotonic, sleep

from ucl.go1 import SendResult


def positive_seconds(value):
    seconds = float(value)
    if not isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("expected a finite positive duration")
    return seconds


def add_startup_options(parser):
    parser.add_argument("--request-telemetry", action="store_true",
                        help="allow one mode=0 startup packet if no fresh LowState is available")
    parser.add_argument("--wait", type=positive_seconds, default=1.0,
                        help="maximum LowState startup wait in seconds (default: 1)")


def wait_for_low_state(go1, *, request_telemetry=False, timeout=1.0):
    """Wait for validated LowState and optionally ask the MCU to start once."""
    timeout = positive_seconds(timeout)
    deadline = monotonic() + timeout
    state = go1.read_telemetry()
    if state is not None:
        return state
    if request_telemetry:
        go1.request_telemetry()
    while (remaining := deadline - monotonic()) > 0:
        sleep(min(0.002, remaining))
        if monotonic() >= deadline:
            break
        state = go1.read_telemetry()
        if state is not None:
            return state
    startup = ("One mode=0 startup packet was sent." if request_telemetry
               else "Startup packet disabled. To authorize it, use --request-telemetry with --enable-motion.")
    raise TimeoutError(
        f"No fresh LowState received within {timeout:g} s. {startup} "
        "Check Ethernet, the configured UDP endpoints, and the MCU mode."
    )


class SendStats:
    """Summarize locally accepted UDP sends for one sample run."""

    def __init__(self):
        self.commands = 0
        self.trip_packets = 0
        self._first = self._last = None

    def send(self, go1, commands, *, command_at):
        result = go1.send_safe(commands, command_at=command_at)
        if result is SendResult.SENT:
            self.commands += 1
            self._last = monotonic()
            if self._first is None:
                self._first = self._last
        elif result is SendResult.POWER_TRIPPED:
            self.trip_packets += 1
        return result

    def summary(self, go1):
        rate = "n/a"
        if self.commands > 1 and self._last > self._first:
            rate = f"{(self.commands - 1) / (self._last - self._first):.1f} Hz"
        protection = "tripped" if go1.tripped else "not tripped"
        return (f"Active commands sent: {self.commands}; rate: {rate}; "
                f"PowerProtect: {protection}; trip packets sent: {self.trip_packets}")
