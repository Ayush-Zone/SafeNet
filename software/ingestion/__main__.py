"""Run the local telemetry receiver and replayer."""

import argparse
import logging
import socket
import sys
from pathlib import Path

from .telemetry import receive_packets, replay_packets
from .session import record_session, simulate


def main() -> int:
    parser = argparse.ArgumentParser(description="BIT Mesra synthetic telemetry demo")
    commands = parser.add_subparsers(dest="command", required=True)
    receiver = commands.add_parser("receive", help="Receive UDP packets and append valid samples")
    receiver.add_argument("--output", type=Path, default=Path("data/local/capture.jsonl"))
    receiver.add_argument("--count", type=int, help="Stop after this many valid packets")
    replayer = commands.add_parser("replay", help="Send a synthetic fixture or recorded samples")
    replayer.add_argument("source", type=Path)
    session = commands.add_parser("session", help="Record original datagrams and export sensor CSVs")
    session.add_argument("folder", type=Path, help="New folder for this recording")
    session.add_argument("--seconds", type=int, required=True)
    session.add_argument("--camera", type=int, help="Optional OpenCV webcam index")
    simulator = commands.add_parser("simulate", help="Send paced synthetic 50 Hz IMU and 1 Hz GSR")
    simulator.add_argument("--seconds", type=int, default=60)
    for command in (receiver, replayer, session, simulator):
        command.add_argument("--host", default="127.0.0.1", help="IPv4 address (default: loopback)")
        command.add_argument("--port", type=int, default=5500)
    args = parser.parse_args()
    if args.command in ("simulate", "session") and args.seconds <= 0:
        parser.error("--seconds must be positive")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.command == "receive" and args.count is not None and args.count < 1:
        parser.error("--count must be positive")

    logging.basicConfig(format="%(levelname)s: %(message)s")
    try:
        if args.command == "simulate":
            simulate((args.host, args.port), args.seconds)
            print(f"Sent {args.seconds * 50} synthetic packets")
        elif args.command == "replay":
            count = replay_packets(args.source, (args.host, args.port))
            print(f"Replayed {count} packet(s) to {args.host}:{args.port}")
        else:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
                listener.bind((args.host, args.port))
                if args.command == "session":
                    summary = record_session(listener, args.folder, args.seconds, args.camera)
                    print(f"Recorded {summary['datagrams']} datagrams. See {args.folder / 'metadata.json'}")
                    return 0
                print(f"Listening on {args.host}:{args.port}", flush=True)
                count = receive_packets(listener, args.output, limit=args.count)
                print(f"Recorded {count} packet(s) in {args.output}")
    except KeyboardInterrupt:
        print("\nStopped.")
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
