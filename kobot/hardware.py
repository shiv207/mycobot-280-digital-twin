"""Jetson Nano serial playback. This module never opens a port on import."""

import os
import sys
import time
from threading import Lock

from .score import ORBIT, READY, check_envelope, joint_angles


DEFAULT_PORT = "/dev/ttyTHS1"
DEFAULT_BAUD = 1000000
COMMAND_INTERVAL = 0.1
READBACK_INTERVAL = 0.25
MAX_TIMING_SLIP = 0.35
START_TOLERANCE = 4.0
TRACKING_TOLERANCE = 12.0
FINISH_TOLERANCE = 3.0


class Telemetry:
    def __init__(self):
        self.lock = Lock()
        self.state = {"mode": "hardware", "status": "Connecting", "time": 0, "angles": None}

    def publish(self, **changes):
        with self.lock:
            self.state.update(changes)

    def snapshot(self):
        with self.lock:
            return dict(self.state)


def open_robot(port, baud):
    try:
        from pymycobot.mycobot280 import MyCobot280
    except ImportError as error:
        raise RuntimeError("Install the Jetson SDK with: python3 -m pip install -r requirements-hardware.txt") from error

    robot = MyCobot280(port, baud, timeout=0.08)
    try:
        # The pinned SDK doesn't expose pySerial's write and exclusive settings.
        robot._serial_port.write_timeout = 0.12
        if os.name == "posix":
            robot._serial_port.exclusive = True
    except Exception:
        robot.close()
        raise
    return robot


def deviation(left, right):
    return max(abs(a - b) for a, b in zip(left, right))


def read_pose(robot):
    return joint_angles(robot.get_angles())


def check_start(angles):
    check_envelope(angles)
    if deviation(angles, READY) > START_TOLERANCE:
        raise RuntimeError(
            "Ready pose required. Measured {}; set the arm to {} before executing."
            .format(list(angles), list(READY))
        )


def perform(robot, tempo, speed, telemetry, clock=time.monotonic, wait=time.sleep):
    """Stream one pass with angle feedback. The caller owns the serial connection."""
    if not 0.25 <= tempo <= 1.0 or type(speed) is not int or not 1 <= speed <= 30:
        raise ValueError("Hardware tempo must be 0.25–1.0 and SDK speed must be 1–30.")
    if robot.is_controller_connected() != 1 or robot.is_power_on() != 1 or robot.is_all_servo_enable() != 1:
        raise RuntimeError("The controller and all six powered servos must be available.")
    if robot.is_moving() != 0:
        raise RuntimeError("The arm must be stationary before starting.")
    fault = robot.get_error_information()
    if fault != 0:
        raise RuntimeError("Controller fault or missing fault status: {}.".format(fault))

    angles = read_pose(robot)
    telemetry.publish(angles=angles, status="Checking ready pose")
    check_start(angles)

    original_mode = robot.get_fresh_mode()
    if original_mode not in (0, 1):
        raise RuntimeError("Could not read the controller's motion mode.")
    mode_changed = original_mode == 0
    started = False
    completed = False

    try:
        if mode_changed:
            robot.set_fresh_mode(1)
            if robot.get_fresh_mode() != 1:
                raise RuntimeError("Could not select the controller's refresh mode.")

        telemetry.publish(status="Performing")
        start = clock()
        next_command = start
        next_readback = start + READBACK_INTERVAL
        target = READY
        while True:
            now = clock()
            if now < next_command:
                wait(next_command - now)
                now = clock()
            if now - next_command > MAX_TIMING_SLIP:
                raise RuntimeError("Command timing stalled during playback.")

            elapsed = min((now - start) * tempo, ORBIT.duration)
            if now >= next_readback:
                angles = read_pose(robot)
                check_envelope(angles)
                telemetry.publish(angles=angles, time=elapsed)
                if deviation(angles, target) > TRACKING_TOLERANCE:
                    raise RuntimeError("Measured motion fell outside the tracking tolerance.")
                if clock() - now > MAX_TIMING_SLIP:
                    raise RuntimeError("Joint feedback stalled during playback.")
                next_readback = now + READBACK_INTERVAL

            target = ORBIT.sample(elapsed)
            started = True
            robot.send_angles([round(angle, 2) for angle in target], speed, _async=True)
            sent_at = clock()
            if sent_at - now > MAX_TIMING_SLIP:
                raise RuntimeError("Serial writes stalled during playback.")
            if elapsed >= ORBIT.duration:
                break
            next_command = max(now + COMMAND_INTERVAL, sent_at + COMMAND_INTERVAL / 2)

        deadline = clock() + 3.0
        while clock() < deadline:
            angles = read_pose(robot)
            check_envelope(angles)
            telemetry.publish(angles=angles, time=ORBIT.duration, status="Settling")
            if deviation(angles, READY) <= FINISH_TOLERANCE and robot.is_moving() == 0:
                completed = True
                telemetry.publish(status="Complete")
                return
            wait(0.1)
        raise RuntimeError("The arm did not settle at the closing pose.")
    finally:
        if started and not completed:
            try:
                robot.stop()
            except Exception as error:
                print("Could not send stop over serial: {}".format(error), file=sys.stderr)
        if mode_changed:
            try:
                robot.set_fresh_mode(original_mode)
                if robot.get_fresh_mode() != original_mode:
                    raise RuntimeError("The controller did not confirm the previous motion mode.")
            except Exception as error:
                print("Could not restore the controller mode: {}".format(error), file=sys.stderr)
