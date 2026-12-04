"""Decode one original 1087-byte HighState frame."""

import argparse
from pathlib import Path

from ucl.highCmd import highCmd
from ucl.highState import highState
from ucl.unitreeConnection import unitreeConnection


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--capture", type=Path)
    source.add_argument("--local", help="host Ethernet IPv4")
    parser.add_argument("--port", type=int, default=8090, help="local UDP port")
    parser.add_argument("--request-telemetry", action="store_true")
    parser.add_argument("--enable-motion", action="store_true")
    args = parser.parse_args()
    if args.request_telemetry and (not args.local or not args.enable_motion):
        parser.error("--request-telemetry requires --local and --enable-motion")
    if args.capture:
        packet = args.capture.read_bytes()
    else:
        peer = ("192.168.123.161", 8082)
        connection = unitreeConnection((args.port, *peer, args.local))
        with connection.sock:
            connection.sock.bind((args.local, args.port))
            if args.request_telemetry:
                connection.send(highCmd().buildCmd())
            packet, sender = connection.sock.recvfrom(2048)
            if sender[0] != peer[0]:
                parser.exit(1, "Unexpected HighState sender\n")
    if len(packet) != 1087 or packet[:2] != b"\xfe\xef":
        parser.exit(1, "Expected an original 1087-byte HighState frame\n")
    state = highState()
    state.parseData(packet)
    print("mode", state.mode, "gait", state.gaitType, "velocity", state.velocity)


if __name__ == "__main__":
    main()
