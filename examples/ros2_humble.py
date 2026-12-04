"""ROS 2 Humble example. User command callback sends once per message."""

import argparse
import json
from pathlib import Path
from time import monotonic

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Float64MultiArray

from ucl.complex import motorCmd
from ucl.go1 import Go1Client, SendResult
from ucl.unitree_safety import Rejected

if __package__:
    from .low_startup import SendStats, add_startup_options, wait_for_low_state
else:
    from low_startup import SendStats, add_startup_options, wait_for_low_state



JOINTS = [f"{leg}_{joint}" for leg in ("FR", "FL", "RR", "RL")
          for joint in ("hip", "thigh", "calf")]


class Go1Node(Node):
    def __init__(self, go1, telemetry_period, *, enable_motion=False):
        super().__init__("go1_free_dog")
        self.go1 = go1
        self.stats = SendStats()
        self.publisher = self.create_publisher(JointState, "joint_states", 1)
        if enable_motion:
            self.create_subscription(Float64MultiArray, "go1_targets", self.on_targets, 1)
        self.create_timer(telemetry_period, self.publish_state)

    def publish_state(self):
        state = self.go1.read_telemetry()
        if state is None:
            return
        msg = JointState()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.name = JOINTS
        msg.position = [motor.q for motor in state.motorState[:12]]
        msg.velocity = [motor.dq for motor in state.motorState[:12]]
        msg.effort = [motor.tauEst for motor in state.motorState[:12]]
        self.publisher.publish(msg)

    def on_targets(self, msg):
        received_at = monotonic()
        if len(msg.data) != 60:
            self.get_logger().warning("Expected 12 sets of q, dq, tau, Kp and Kd")
            return
        commands = [motorCmd(10, *msg.data[i:i + 5]) for i in range(0, 60, 5)]
        try:
            result = self.stats.send(self.go1, commands, command_at=received_at)
        except (Rejected, OSError) as exc:
            self.get_logger().warning(str(exc))
            return
        if result is SendResult.POWER_TRIPPED:
            self.get_logger().error("Unitree power protection latched")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--telemetry-period", type=float, required=True)
    parser.add_argument("--enable-motion", action="store_true")
    add_startup_options(parser)
    args, ros_args = parser.parse_known_args()
    if args.request_telemetry and not args.enable_motion:
        parser.error("--request-telemetry requires --enable-motion")
    settings = json.loads(args.config.read_text())
    settings["local"] = tuple(settings["local"])
    settings["peer"] = tuple(settings["peer"])
    rclpy.init(args=ros_args)
    try:
        with Go1Client(**settings) as go1:
            if args.enable_motion:
                try:
                    wait_for_low_state(go1, request_telemetry=args.request_telemetry, timeout=args.wait)
                except OSError as exc:
                    print(SendStats().summary(go1))
                    parser.exit(1, f"{exc}\n")
            node = Go1Node(go1, args.telemetry_period, enable_motion=args.enable_motion)
            try:
                rclpy.spin(node)
            finally:
                if args.enable_motion:
                    print(node.stats.summary(go1))
                node.destroy_node()
    finally:
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
