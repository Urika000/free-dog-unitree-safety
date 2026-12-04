"""Measure call-count and wall-time response of Unitree Safety, without UDP."""

import argparse
from statistics import median
from time import monotonic, sleep

import robot_interface as sdk


def measure(hz):
    safe = sdk.Safety(sdk.LeggedType.Go1)
    cmd, state = sdk.LowCmd(), sdk.LowState()
    motors = state.motorState
    for motor in motors[:12]:
        motor.dq, motor.tauEst = 30, -30
    state.motorState = motors
    times = []
    start = monotonic()
    for i in range(10):
        sleep(max(0, start + i / hz - monotonic()))
        times.append(monotonic())
        if safe.PowerProtect(cmd, state, 9) < 0:
            return i + 1, (times[-1] - times[0]) * 1000
    raise RuntimeError("expected native power trip")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hz", nargs="+", type=int, default=[10, 20, 50, 100, 200, 500, 1000])
    args = parser.parse_args()
    if min(args.hz) <= 0:
        parser.error("frequencies must be positive")
    print("Hz / calls until first trip / milliseconds since first loaded call")
    for hz in args.hz:
        samples = [measure(hz) for _ in range(3)]
        assert all(count == 6 for count, _ in samples), samples
        times = [elapsed for _, elapsed in samples]
        print(f"{hz:4} / 6 / {median(times):7.2f} [{min(times):.2f}, {max(times):.2f}]", flush=True)


if __name__ == "__main__":
    main()
