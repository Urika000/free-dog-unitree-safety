"""Probe the official Go1 Safety binding in isolated, socket-free processes."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from ucl.common import genCrc
from ucl.lowState import lowState


FIELDS = ("mode", "q", "dq", "tau", "Kp", "Kd", "reserve")


def snapshot(cmd):
    return [dict((field, getattr(motor, field)) for field in FIELDS)
            for motor in cmd.motorCmd]


def run_case(sdk, case, captures):
    safety = sdk.Safety(sdk.LeggedType.Go1)
    cmd, state = sdk.LowCmd(), sdk.LowState()
    cmd.levelFlag = state.levelFlag = 0xff
    motors, feedback = cmd.motorCmd, state.motorState
    for i, motor in enumerate(motors):
        motor.mode = 10
        motor.q, motor.dq, motor.tau, motor.Kp, motor.Kd = (
            (0., 0.8, -1.6)[i % 3], 0.125, -0.5, 40.5, 2.3)
        feedback[i].q = motor.q
    cmd.motorCmd, state.motorState = motors, feedback

    def call(method, *args):
        before = snapshot(cmd)
        result = method(cmd, *args)
        after = snapshot(cmd)
        changes = {i: {f: after[i][f] for f in FIELDS if before[i][f] != after[i][f]}
                   for i in range(len(after)) if before[i] != after[i]}
        return {"return": result, "changes": changes}

    if case == "limit":
        for i, motor in enumerate(motors):
            motor.q = (100., -100., 2.146e9)[i % 3]
            if i >= 6:
                motor.mode = 0
        cmd.motorCmd = motors
        return call(safety.PositionLimit)
    if case == "position":
        baseline = call(safety.PositionProtect, state, 0.087)
        motors[0].q = 100
        cmd.motorCmd = motors
        far_target = call(safety.PositionProtect, state, 0.087)
        feedback[0].q = 100
        state.motorState = feedback
        outside = call(safety.PositionProtect, state, 0.087)
        feedback[0].q = 0.98
        state.motorState = feedback
        margin_larger = call(safety.PositionProtect, state, 0.087)
        margin_smaller = call(safety.PositionProtect, state, 0.01)
        feedback[0].q = 0
        state.motorState = feedback
        recovered = call(safety.PositionProtect, state, 0.087)
        return dict(baseline=baseline, far_target=far_target, outside=outside,
                    margin_larger=margin_larger, margin_smaller=margin_smaller, recovered=recovered)
    if case.startswith("power"):
        factor = int(case[5:])
        for motor in feedback[:12]:
            motor.dq, motor.tauEst = 30, -30
        for motor in feedback[12:]:
            motor.dq, motor.tauEst = 100, 100
        state.motorState = feedback
        loaded = []
        for _ in range(12):
            for motor in motors[:12]:
                motor.mode = 10
            cmd.motorCmd = motors
            loaded.append(call(safety.PowerProtect, state, factor))
        fresh = sdk.Safety(sdk.LeggedType.Go1)
        for motor in motors[:12]:
            motor.mode = 10
        cmd.motorCmd = motors
        fresh_result = call(fresh.PowerProtect, state, factor)
        for motor in feedback[:12]:
            motor.dq = 0
        state.motorState = feedback
        no_velocity = [call(safety.PowerProtect, state, factor)["return"] for _ in range(12)]
        for motor in feedback[:12]:
            motor.dq, motor.tauEst = 30, 0
        state.motorState = feedback
        no_torque = [call(fresh.PowerProtect, state, factor)["return"] for _ in range(12)]
        moderate = sdk.Safety(sdk.LeggedType.Go1)
        for motor in feedback[:12]:
            motor.dq, motor.tauEst = 5, 5
        state.motorState = feedback
        moderate_results = [call(moderate.PowerProtect, state, factor)["return"]
                            for _ in range(6)]
        return dict(moderate=moderate_results, loaded=[entry["return"] for entry in loaded],
                    first_trip=next((entry for entry in loaded if entry["return"] < 0), None),
                    fresh=fresh_result, no_velocity=no_velocity, no_torque=no_torque)

    results = []
    for path in sorted(captures.glob("go1_lowstate_*.bin")):
        packet = path.read_bytes()
        if len(packet) == 820 and packet[807:] == b"\xfe\xef" + bytes(11):
            packet = packet[:807]
        if len(packet) != 807 or packet[:3] != b"\xfe\xef\xff" or packet[-4:] != genCrc(packet[:800]):
            raise ValueError(f"{path.name}: invalid LowState")
        decoded = lowState()
        decoded.parseData(packet)
        for target, source in zip(feedback, decoded.motorState):
            target.q, target.dq, target.tauEst = source.q, source.dq, source.tauEst
        state.motorState = feedback
        for target, source in zip(motors, feedback):
            target.q, target.mode = source.q, 10
        cmd.motorCmd = motors
        limit = call(safety.PositionLimit)
        power = call(safety.PowerProtect, state, 9)
        position = call(safety.PositionProtect, state, 0.087)
        results.append(dict(file=path.name, limit=limit, power=power, position=position))
    if not results:
        raise ValueError("no Go1 captures found")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path, help="directory with real LowState captures")
    parser.add_argument("--child-prefix", help="optional executable prefix, e.g. qemu-aarch64-static")
    cases = ("limit", "position", "power1", "power9", "real")
    parser.add_argument("--case", choices=cases, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.case:
        import robot_interface as sdk

        print(json.dumps(run_case(sdk, args.case, args.captures)), flush=True)
        return 0
    failed = False
    for case in cases if args.captures else cases[:-1]:
        prefix = [args.child_prefix] if args.child_prefix else []
        captures = ["--captures", str(args.captures)] if args.captures else []
        try:
            child = subprocess.run(
                [*prefix, sys.executable, "-m", "tools.safety_poc",
                 *captures, "--case", case],
                timeout=20, capture_output=True, text=True,
            )
        except subprocess.TimeoutExpired:
            print(f"{case}: timeout", flush=True)
            failed = True
            continue
        print(f"{case}: exit={child.returncode}\n{child.stdout}{child.stderr}", flush=True)
        failed |= child.returncode != 0
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
