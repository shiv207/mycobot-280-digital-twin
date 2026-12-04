"""Choreography and the joint trajectory used by both players."""

from bisect import bisect_right
from math import copysign, isfinite
from typing import NamedTuple


# Deliberately tighter than the published joint limits and the SDK's limits.
JOINTS = (
    ("Base", 65),
    ("Shoulder", 55),
    ("Elbow", 75),
    ("Wrist pitch", 65),
    ("Wrist swivel", 60),
    ("Tool roll", 90),
)
MAX_RATE = 38.0  # degrees/second at normal tempo


class Movement(NamedTuple):
    start: float
    name: str
    description: str


MOVEMENTS = (
    Movement(0, "Unfold", "Rise from stillness"),
    Movement(9, "Ribbon", "Sweep from side to side"),
    Movement(21, "Pirouette", "Turn through the wrist"),
    Movement(33, "Reverence", "Bow and return"),
)


class Pose(NamedTuple):
    time: float
    angles: tuple


READY = (0, -16, 28, -12, 10, 0)
KEYFRAMES = (
    Pose(0, READY),
    Pose(2.5, (-9, -31, 36, 8, 20, -14)),
    Pose(5.5, (-25, -42, 18, 31, 35, -37)),
    Pose(9, (-43, -29, 44, -11, 19, -49)),
    Pose(12, (-22, 20, 63, -37, -24, -27)),
    Pose(15, (24, 26, 52, -46, -39, 16)),
    Pose(18.5, (51, -17, 39, -9, -6, 48)),
    Pose(21, (38, -36, 28, 27, 32, 63)),
    Pose(24, (5, -47, 43, 42, 48, 22)),
    Pose(27, (-34, -30, 57, 7, 25, -42)),
    Pose(30, (-18, -14, 37, -25, -24, -70)),
    Pose(33, (13, 4, 51, -28, -30, -38)),
    Pose(36, (15, 36, 59, -39, -15, 4)),
    Pose(38, (12, 36, 59, -39, -15, 4)),
    Pose(41, (4, -1, 42, -18, 3, 9)),
    Pose(44, READY),
)


class Segment(NamedTuple):
    start: float
    duration: float
    coefficients: tuple

    def sample(self, time):
        u = (time - self.start) / self.duration
        return tuple(((d * u + c) * u + b) * u + a for a, b, c, d in self.coefficients)

    def peak_rate(self):
        rates = []
        for _, b, c, d in self.coefficients:
            candidates = [abs(b), abs(b + 2 * c + 3 * d)]
            if d:
                turning_point = -c / (3 * d)
                if 0 < turning_point < 1:
                    candidates.append(abs(b + turning_point * (2 * c + 3 * d * turning_point)))
            rates.append(max(candidates) / self.duration)
        return max(rates)


def joint_angles(values):
    """Normalize a complete numeric reply, rejecting partial and non-finite data."""
    if not isinstance(values, (list, tuple)) or len(values) != len(JOINTS):
        raise ValueError("Expected six joint angles from J1 through J6.")
    if any(type(angle) not in (int, float) or not isfinite(angle) for angle in values):
        raise ValueError("Joint angles must be finite numbers.")
    return tuple(values)


def check_envelope(values):
    for index, (angle, (name, limit)) in enumerate(zip(joint_angles(values), JOINTS), 1):
        if abs(angle) > limit:
            raise ValueError("J{} ({}) exceeds the dance envelope of ±{}°.".format(index, name, limit))


def knot_slopes(times, values):
    """PCHIP tangents preserve waypoint bounds and pass smoothly through monotone runs."""
    widths = [end - start for start, end in zip(times, times[1:])]
    secants = [(end - start) / width for start, end, width in zip(values, values[1:], widths)]
    slopes = [0.0]
    for left, right, before, after in zip(secants, secants[1:], widths, widths[1:]):
        if not left or not right or copysign(1, left) != copysign(1, right):
            slopes.append(0.0)
            continue
        first_weight = 2 * after + before
        second_weight = after + 2 * before
        slopes.append((first_weight + second_weight) / (first_weight / left + second_weight / right))
    return [*slopes, 0.0]


class Score:
    def __init__(self, frames, movements):
        self.frames = tuple(frames)
        self.movements = tuple(movements)
        self.times = tuple(frame.time for frame in self.frames)
        if (
            len(self.frames) < 2
            or self.times[0] != 0
            or any(not isfinite(t) for t in self.times)
            or any(end <= start for start, end in zip(self.times, self.times[1:]))
        ):
            raise ValueError("Keyframe times must start at zero and increase.")
        self.duration = self.times[-1]
        if (
            not self.movements
            or self.movements[0].start != 0
            or any(movement.start not in self.times[:-1] for movement in self.movements)
            or any(right.start <= left.start for left, right in zip(self.movements, self.movements[1:]))
        ):
            raise ValueError("Movements must start at zero and follow keyframe order.")
        for frame in self.frames:
            check_envelope(frame.angles)
        if self.frames[0].angles != self.frames[-1].angles:
            raise ValueError("The opening and closing poses must match.")

        slopes = tuple(knot_slopes(self.times, values) for values in zip(*(frame.angles for frame in self.frames)))
        segments = []
        for index, (start, end) in enumerate(zip(self.frames, self.frames[1:])):
            duration = end.time - start.time
            coefficients = []
            for start_angle, end_angle, slope in zip(start.angles, end.angles, slopes):
                delta = end_angle - start_angle
                left = slope[index] * duration
                right = slope[index + 1] * duration
                coefficients.append((start_angle, left, 3 * delta - 2 * left - right, -2 * delta + left + right))
            segments.append(Segment(start.time, duration, tuple(coefficients)))
        self.segments = tuple(segments)
        self.peak_rate = max(segment.peak_rate() for segment in self.segments)
        if self.peak_rate > MAX_RATE:
            raise ValueError("The score exceeds {:.0f}°/s at normal tempo.".format(MAX_RATE))

    def sample(self, time):
        if not isfinite(time):
            raise ValueError("Sample time must be finite.")
        if time <= 0:
            return self.frames[0].angles
        if time >= self.duration:
            return self.frames[-1].angles
        return self.segments[bisect_right(self.times, time) - 1].sample(time)

    def as_dict(self):
        return {
            "duration": self.duration,
            "joints": [{"name": name, "limit": limit} for name, limit in JOINTS],
            "movements": [movement._asdict() for movement in self.movements],
            "segments": [segment._asdict() for segment in self.segments],
            "keyframes": self.times,
        }


ORBIT = Score(KEYFRAMES, MOVEMENTS)
