"""Reproduce the reported Ethernet gait sequence with original HighCmd."""

import argparse
from time import monotonic, sleep

from ucl.enums import GaitType, MotorModeHigh
from ucl.highCmd import highCmd
from ucl.unitreeConnection import unitreeConnection

PERIOD = 0.002
PHASES = (
    (MotorModeHigh.FORCE_STAND, GaitType.IDLE, 0.0, 3),
    (MotorModeHigh.VEL_WALK, GaitType.TROT, 0.2, 3),
    (MotorModeHigh.VEL_WALK, GaitType.TROT, 0.0, 2),
    (MotorModeHigh.FORCE_STAND, GaitType.IDLE, 0.0, 2),
)


def run_walk(connection, *, clock=monotonic, wait=sleep):
    cmd = highCmd()
    connection.send(cmd.buildCmd())
    wait(PERIOD)
    for mode, gait, speed, seconds in PHASES:
        cmd.mode, cmd.gaitType, cmd.velocity = mode, gait, [speed, 0.0]
        wire = cmd.buildCmd()
        end = clock() + seconds
        while (now := clock()) < end:
            connection.send(wire)
            wait(max(0, min(now + PERIOD, end) - clock()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", required=True, help="host Ethernet IPv4")
    parser.add_argument("--enable-motion", action="store_true")
    args = parser.parse_args()
    if not args.enable_motion:
        parser.error("--enable-motion required after clearing the area and stopping low-level control")
    connection = unitreeConnection((0, "192.168.123.161", 8082, args.local))
    with connection.sock:
        connection.sock.bind((args.local, 0))
        run_walk(connection)


if __name__ == "__main__":
    main()
