"""Hold the measured pose, or ramp a single joint while holding the others."""

import argparse
import json
from math import isfinite, radians
from pathlib import Path
from time import monotonic, sleep

from ucl.complex import motorCmd
from ucl.go1 import Go1Client, SendResult


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--period", type=float, required=True)
    parser.add_argument("--joint", type=int, choices=range(12))
    parser.add_argument("--delta-deg", type=float)
    parser.add_argument("--enable-motion", action="store_true")
    args = parser.parse_args()
    if not args.enable_motion:
        parser.error("--enable-motion required after securing the robot")
    if not all(isfinite(x) and x > 0 for x in (args.seconds, args.period)):
        parser.error("seconds and period must be positive and finite")
    if (args.joint is None) != (args.delta_deg is None):
        parser.error("specify both --joint and --delta-deg to ramp")
    if args.delta_deg is not None and not isfinite(args.delta_deg):
        parser.error("delta must be finite")

    settings = json.loads(args.config.read_text())
    settings["local"], settings["peer"] = tuple(settings["local"]), tuple(settings["peer"])
    with Go1Client(**settings) as go1:
        deadline = monotonic() + 1
        state = go1.read_telemetry()
        while state is None and monotonic() < deadline:
            sleep(0.002)
            state = go1.read_telemetry()
        if state is None:
            parser.exit(1, "No fresh LowState received\n")
        initial = [motor.q for motor in state.motorState[:12]]
        start = monotonic()
        while True:
            now = monotonic()
            progress = min(1.0, (now - start) / args.seconds)
            target = initial.copy()
            if args.joint is not None:
                target[args.joint] += radians(args.delta_deg) * progress**2 * (3 - 2 * progress)
            commands = [motorCmd(mode=10, q=q, Kp=5, Kd=0.5) for q in target]
            if go1.send_safe(commands, command_at=now) is SendResult.POWER_TRIPPED:
                parser.exit(1, "Unitree power protection latched\n")
            if progress == 1.0:
                break
            sleep(max(0, min(now + args.period, start + args.seconds) - monotonic()))


if __name__ == "__main__":
    main()
