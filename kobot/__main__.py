"""Preview and run the dance with python3 -m kobot."""

import argparse
import signal
import sys
from contextlib import ExitStack, closing
from threading import Event, Thread

from .hardware import DEFAULT_BAUD, DEFAULT_PORT, Telemetry, check_start, open_robot, perform, read_pose
from .score import ORBIT, READY
from .studio_server import StudioServer


def listen_port(value):
    port = int(value)
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 0 and 65535.")
    return port


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command")
    serve = subcommands.add_parser("serve", help="Open the local browser simulator.")
    serve.add_argument("--port", type=listen_port, default=8000, help="HTTP port, or 0 to let the OS choose.")
    inspect = subcommands.add_parser("inspect", help="Read the current pose from the robot.")
    run = subcommands.add_parser("run", help="Validate the score or play it on the robot.")
    for command in (inspect, run):
        command.add_argument("--port", default=DEFAULT_PORT, help="Jetson serial device.")
        command.add_argument("--baud", type=int, default=DEFAULT_BAUD, help="Jetson serial baud rate.")
    run.add_argument("--execute", action="store_true", help="Allow physical motion.")
    run.add_argument("--tempo", type=float, default=0.5, help="Playback rate from 0.25 to 1.0.")
    run.add_argument("--speed", type=int, default=20, help="SDK speed setting from 1 to 30.")
    run.add_argument("--monitor", type=listen_port, metavar="HTTP_PORT", help="Serve measured angles during execution.")
    args = parser.parse_args()
    if args.command == "run":
        if not 0.25 <= args.tempo <= 1.0 or not 1 <= args.speed <= 30:
            parser.error("Tempo must be 0.25–1.0 and SDK speed must be 1–30.")
        if args.monitor is not None and not args.execute:
            parser.error("--monitor requires --execute.")
    if args.command is None:
        args.command, args.port = "serve", 8000
    return args


def run_hardware(args):
    telemetry = Telemetry()
    with ExitStack() as cleanup:
        if args.monitor is not None:
            server = cleanup.enter_context(StudioServer(args.monitor, telemetry.snapshot))
            Thread(target=server.serve_forever, daemon=True).start()
            cleanup.callback(server.shutdown)
            print("Read-only digital twin at {}".format(server.url), flush=True)
        with closing(open_robot(args.port, args.baud)) as robot:
            perform(robot, args.tempo, args.speed, telemetry)
        print("Dance complete. Closing pose verified.")
        if args.monitor is not None:
            print("Press Ctrl-C to close the read-only monitor.", flush=True)
            try:
                Event().wait()
            except KeyboardInterrupt:
                pass


def request_stop(signum, frame):
    raise KeyboardInterrupt


def main():
    args = parse_args()
    signal.signal(signal.SIGTERM, request_stop)
    try:
        if args.command == "serve":
            with StudioServer(args.port) as server:
                print("Digital twin at {}".format(server.url), flush=True)
                server.serve_forever()
        elif args.command == "inspect":
            robot = open_robot(args.port, args.baud)
            try:
                angles = read_pose(robot)
                print("Measured J1–J6: {}\nReady pose:     {}".format(list(angles), list(READY)))
                check_start(angles)
            finally:
                robot.close()
            print("Within the opening pose tolerance.")
        elif args.execute:
            run_hardware(args)
        else:
            print("Dance with {} movements and {} keyframes".format(len(ORBIT.movements), len(ORBIT.frames)))
            print("Duration: {:.1f} s at {:.2f}× | Peak target rate: {:.1f}°/s".format(
                ORBIT.duration / args.tempo, args.tempo, ORBIT.peak_rate * args.tempo
            ))
            print("Ready pose J1–J6: {}".format(list(READY)))
            print("Dry run. Serial port unopened.")
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except Exception as error:
        print("Error: {}".format(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
