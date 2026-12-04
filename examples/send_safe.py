"""Send one set of explicit joint targets after receiving fresh telemetry."""

import argparse
import json
from pathlib import Path
from time import monotonic

from ucl.complex import motorCmd
from ucl.go1 import Go1Client, SendResult
from ucl.unitree_safety import Rejected

if __package__:
    from .low_startup import SendStats, add_startup_options, wait_for_low_state
else:
    from low_startup import SendStats, add_startup_options, wait_for_low_state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path, help="organizer's Go1Client settings JSON")
    parser.add_argument("targets", type=Path, help="12 entries with q, dq, tau, Kp and Kd")
    parser.add_argument("--enable-motion", action="store_true")
    add_startup_options(parser)
    args = parser.parse_args()
    if not args.enable_motion:
        parser.error("--enable-motion required after securing the robot")
    settings = json.loads(args.config.read_text())
    settings["local"] = tuple(settings["local"])
    settings["peer"] = tuple(settings["peer"])
    targets = json.loads(args.targets.read_text())
    with Go1Client(**settings) as go1:
        stats = SendStats()
        try:
            wait_for_low_state(go1, request_telemetry=args.request_telemetry, timeout=args.wait)
            commands = [motorCmd(mode=10, **target) for target in targets]
            if stats.send(go1, commands, command_at=monotonic()) is SendResult.POWER_TRIPPED:
                parser.exit(1, "Unitree power protection latched\n")
        except (OSError, Rejected) as exc:
            parser.exit(1, f"{exc}\n")
        finally:
            print(stats.summary(go1))


if __name__ == "__main__":
    main()
