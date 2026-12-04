"""Show the original Unitree position clamp without opening a socket."""

import argparse

import robot_interface as sdk

from ucl.complex import motorCmd
from ucl.unitree_safety import to_native_command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("q", type=float, nargs=12, help="joint positions in radians")
    args = parser.parse_args()
    command = to_native_command(sdk, [motorCmd(mode=10, q=q) for q in args.q])
    sdk.Safety(sdk.LeggedType.Go1).PositionLimit(command)
    print([motor.q for motor in command.motorCmd[:12]])


if __name__ == "__main__":
    main()
