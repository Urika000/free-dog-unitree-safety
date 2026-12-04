"""Send one set of explicit joint targets using an existing telemetry stream."""

import argparse
import json
from pathlib import Path
from time import monotonic, sleep

from ucl.complex import motorCmd
from ucl.go1 import Go1Client


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path, help="organizer's Go1Client settings JSON")
    parser.add_argument("targets", type=Path, help="12 entries with q, dq, tau, Kp and Kd")
    parser.add_argument("--enable-motion", action="store_true")
    parser.add_argument("--request-telemetry", action="store_true")
    parser.add_argument("--wait", type=float, default=1.0, help="telemetry wait in seconds")
    args = parser.parse_args()
    if not args.enable_motion:
        parser.error("--enable-motion required after securing the robot")
    settings = json.loads(args.config.read_text())
    settings["local"] = tuple(settings["local"])
    settings["peer"] = tuple(settings["peer"])
    targets = json.loads(args.targets.read_text())
    with Go1Client(**settings) as go1:
        if args.request_telemetry:
            go1.request_telemetry()
        deadline = monotonic() + args.wait
        while go1.read_telemetry() is None and monotonic() < deadline:
            sleep(0.005)
        commands = [motorCmd(mode=10, **target) for target in targets]
        print(go1.send_safe(commands, command_at=monotonic()).value)


if __name__ == "__main__":
    main()
