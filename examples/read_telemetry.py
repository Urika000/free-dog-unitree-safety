"""Read one saved or live LowState frame."""

import argparse
import json
from pathlib import Path

from ucl.go1 import Go1Client
from ucl.unitree_safety import decode_low_state

if __package__:
    from .low_startup import add_startup_options, wait_for_low_state
else:
    from low_startup import add_startup_options, wait_for_low_state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--capture", type=Path)
    source.add_argument("--config", type=Path)
    parser.add_argument("--enable-motion", action="store_true")
    add_startup_options(parser)
    args = parser.parse_args()
    if args.request_telemetry and (not args.config or not args.enable_motion):
        parser.error("--request-telemetry requires --config and --enable-motion")
    if args.capture:
        state = decode_low_state(args.capture.read_bytes())
    else:
        settings = json.loads(args.config.read_text())
        settings["local"] = tuple(settings["local"])
        settings["peer"] = tuple(settings["peer"])
        with Go1Client(**settings) as go1:
            try:
                state = wait_for_low_state(
                    go1, request_telemetry=args.request_telemetry, timeout=args.wait
                )
            except OSError as exc:
                parser.exit(1, f"{exc}\n")
    print("tick", state.tick, "q", [motor.q for motor in state.motorState[:12]])


if __name__ == "__main__":
    main()
