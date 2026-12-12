"""Takeoff / landing detection from foot landmarks.

One streaming detector is used for both uploaded video and the live camera.

Idea
----
While the athlete stands still, the image position of every heel and toe is
recorded: that is where the floor is *under that particular point*, so camera
tilt and perspective are absorbed.  A foot touches the floor while its heel OR
toe is still near that level.  The athlete is airborne only when BOTH feet
have left it AND the hips have risen (which rejects leg lifts and knee tucks
performed without a jump).
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

G = 9.81

# MediaPipe Pose landmark indices
NOSE = 0
L_SHOULDER, R_SHOULDER = 11, 12
L_HIP, R_HIP = 23, 24
L_ANKLE, R_ANKLE = 27, 28
L_HEEL, R_HEEL = 29, 30
L_TOE, R_TOE = 31, 32
CONTACT = (L_HEEL, L_TOE, R_HEEL, R_TOE)  # order: left pair, right pair

MIN_AIR_S = 0.12
MAX_AIR_S = 1.20
QUIET_S = 0.35          # standing still needed to learn the floor level
MIN_VISIBILITY = 0.5


def jump_height_cm(air_time_s: float) -> float:
    """h = g*T^2/8 (flight-time method), in centimetres."""
    return G * air_time_s ** 2 / 8 * 100


@dataclass
class Frame:
    t: float                 # seconds, taken from the source frame timestamp
    pts: np.ndarray | None   # (33, 3): x_px, y_px, visibility; None = no body
    w: int
    h: int
    cam_dx: float = 0.0      # accumulated background shift, px
    cam_dy: float = 0.0


@dataclass
class Sample:
    t: float
    y: np.ndarray            # 4 contact-point y values (camera compensated)
    hip: float
    size: float              # shoulder-to-ankle length, px
    vis: float
    cam: float
    inside: bool


@dataclass
class Jump:
    takeoff: float
    landing: float
    takeoff_frame: int
    landing_frame: int
    air_time_ms: float
    height_cm: float
    resolution_ms: float
    takeoff_est: float
    landing_est: float
    air_time_est_ms: float
    confidence: float
    confidence_parts: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["fps"] = round(1000 / self.resolution_ms, 2) if self.resolution_ms else 0
        d["height_est_cm"] = jump_height_cm(self.air_time_est_ms / 1000)
        return d


class JumpDetector:
    """Feed frames in time order with update(); it returns a list of events."""

    def __init__(self):
        self.history: deque[tuple[int, Sample]] = deque()
        self.base_y: np.ndarray | None = None
        self.base_hip = self.size = self.noise = 0.0
        self.base_cam = 0.0
        self.state = "no_body"
        self.index = -1
        self.jumps: list[Jump] = []
        self.rejected: list[str] = []
        self._reset_flight()
        self._lost = 0

    def _reset_flight(self):
        self.air: list[tuple[int, Sample]] = []
        self.land: list[tuple[int, Sample]] = []
        self.before: tuple[int, Sample] | None = None
        self.gaps = 0
        self.announced = False

    # ------------------------------------------------------------------ input
    def _sample(self, f: Frame) -> Sample | None:
        p = f.pts
        if p is None:
            return None
        feet_vis = float(np.mean(p[list(CONTACT), 2]))
        if feet_vis < MIN_VISIBILITY or p[[L_HIP, R_HIP], 2].mean() < MIN_VISIBILITY:
            return None
        sh = p[[L_SHOULDER, R_SHOULDER], :2].mean(0)
        hip = p[[L_HIP, R_HIP], :2].mean(0)
        ank = p[[L_ANKLE, R_ANKLE], :2].mean(0)
        size = float(np.linalg.norm(sh - hip) + np.linalg.norm(hip - ank))
        if size < 0.12 * f.h:
            return None
        xy = p[list(CONTACT), :2]
        inside = bool(np.all((xy[:, 0] >= 0) & (xy[:, 0] <= f.w) &
                             (xy[:, 1] >= 0) & (xy[:, 1] <= f.h - 2)))
        return Sample(f.t, p[list(CONTACT), 1] - f.cam_dy, float(hip[1] - f.cam_dy),
                      size, feet_vis, math.hypot(f.cam_dx, f.cam_dy), inside)

    # --------------------------------------------------------------- baseline
    def _learn_floor(self):
        """Refresh the floor level from the last QUIET_S seconds if still."""
        if not self.history:
            return
        now = self.history[-1][1].t
        win = [s for _, s in self.history if now - s.t <= QUIET_S + 1e-6]
        if len(win) < 5 or now - win[0].t < QUIET_S * 0.85:
            return
        ys = np.array([s.y for s in win])
        hips = np.array([s.hip for s in win])
        size = float(np.median([s.size for s in win]))
        spread = np.percentile(ys, 90, axis=0) - np.percentile(ys, 10, axis=0)
        if spread.max() > 0.03 * size or np.ptp(hips) > 0.05 * size:
            return
        if not all(s.inside for s in win):
            return
        med = np.median(ys, axis=0)
        # A new level far above the old one, without the hips agreeing, would be
        # a frozen mid-air pose; only accept upright standing.
        hip = float(np.median(hips))
        if med.mean() - hip < 0.3 * size:
            return
        self.base_y, self.base_hip, self.size = med, hip, size
        self.noise = float(np.median(np.abs(ys - med)) * 1.4826)
        self.base_cam = win[-1].cam

    def _clearance(self, s: Sample) -> tuple[float, float]:
        """Height of the lowest point of each foot above its floor level, px."""
        d = self.base_y - s.y
        return float(min(d[0], d[1])), float(min(d[2], d[3]))

    @property
    def threshold(self) -> float:
        """Clearance that proves the foot is off the floor (flight detection)."""
        return max(3.5 * self.noise, 0.018 * self.size, 2.0)

    @property
    def edge_threshold(self) -> float:
        """Tighter level used to place the exact takeoff and landing frames, so
        the safety margin above does not shorten the measured air time."""
        return min(self.threshold, max(2.0 * self.noise, 0.005 * self.size, 1.0))

    # ----------------------------------------------------------------- update
    def update(self, frame: Frame) -> list[dict]:
        self.index += 1
        events: list[dict] = []
        s = self._sample(frame)

        if s is None:
            self._lost += 1
            if self.air:
                self.gaps += 1
                if self._lost > 6:
                    self._reject("Feet or body were lost during the flight.", events)
            elif self._lost > 3:
                self.state = "no_body"
                self.history.clear()
                if self._lost > 30:
                    self.base_y = None
            return events
        self._lost = 0

        item = (self.index, s)
        if not self.air:
            self.history.append(item)
            while s.t - self.history[0][1].t > 1.0:
                self.history.popleft()

        if self.base_y is None:
            self.state = "calibrating"
            self._learn_floor()
            if self.base_y is not None:
                self.state = "ready"
                events.append({"type": "ready"})
            return events

        thr = self.threshold
        left, right = self._clearance(s)
        clear = min(left, right)
        hip_rise = self.base_hip - s.hip

        if not self.air:
            if clear > thr and hip_rise > 0.02 * self.size:
                self.history.pop()
                self.air = [item]
                # walk back to the frame where the foot really left the floor
                while (self.history and len(self.air) < 8 and
                       min(self._clearance(self.history[-1][1])) > self.edge_threshold
                       and item[1].t - self.history[-1][1].t <= 0.08):
                    self.air.insert(0, self.history.pop())
                self.before = self.history[-1] if self.history else None
                self.state = "airborne"
            else:
                self.state = "ready"
                self._learn_floor()
            return events

        # ---- airborne
        if clear > thr:
            if self.land:            # single-frame glitch, still in the air
                self.air += self.land
                self.land = []
            self.air.append(item)
            if not self.announced and len(self.air) >= 2:
                self.announced = True
                events.append({"type": "takeoff", "t": self.air[0][1].t})
            if s.t - self.air[0][1].t > MAX_AIR_S:
                self._reject("Feet stayed above the floor level too long. The camera "
                             "probably moved or you stepped onto something.", events)
                self.base_y = None
        elif not self.announced and len(self.air) < 2:  # noise, not a takeoff
            self._cancel(item)
        else:
            self.land.append(item)
            if len(self.land) >= 2 and s.t - self.land[0][1].t >= 0.05:
                self._land(events)
        return events

    def flush(self) -> list[dict]:
        """Call at end of a video: a landing seen on the very last frame counts."""
        events: list[dict] = []
        if len(self.air) >= 2 and self.land:
            self._land(events)
        elif len(self.air) >= 2:
            self._reject("The video ends before the landing.", events)
        return events

    def _land(self, events: list):
        """Choose the first contact frame among the frames after the flight."""
        low = self.edge_threshold
        for k, (_, s) in enumerate(self.land):
            h = min(self._clearance(s))
            stopped = (k + 1 < len(self.land) and
                       h - min(self._clearance(self.land[k + 1][1])) < 0.5 * low)
            if h <= low or stopped:
                break
        self.air += self.land[:k]
        self.land = self.land[k:]
        events.append({"type": "landing", "t": self.land[0][1].t})
        self._finish(events)

    def _cancel(self, item):
        for it in self.air + [item]:
            self.history.append(it)
        self._reset_flight()
        self.state = "ready"

    def _reject(self, reason: str, events: list):
        self.rejected.append(reason)
        events.append({"type": "rejected", "reason": reason})
        self.history.clear()
        self._reset_flight()
        self.state = "calibrating"

    # ----------------------------------------------------------------- result
    def _edge_estimate(self, inner: list[Sample], outer_t: float, edge_t: float) -> float:
        """Extrapolate foot height to the floor using the two nearest airborne
        frames; the answer is clamped to the unobserved inter-frame interval."""
        if len(inner) < 2:
            return (outer_t + edge_t) / 2
        a, b = inner[0], inner[1]
        ha, hb = min(self._clearance(a)), min(self._clearance(b))
        slope = (hb - ha) / (b.t - a.t) if b.t != a.t else 0
        if abs(slope) < 1e-6:
            return (outer_t + edge_t) / 2
        t0 = a.t - ha / slope
        lo, hi = sorted((outer_t, edge_t))
        return float(min(max(t0, lo), hi))

    def _finish(self, events: list):
        first_i, first = self.air[0]
        land_i, landing = self.land[0]
        air = [s for _, s in self.air]
        T = landing.t - first.t
        before = self.before[1] if self.before else first
        hip_rise = self.base_hip - min(s.hip for s in air)

        if T < MIN_AIR_S:
            return self._reject("Movement was too short to be a jump.", events)
        if hip_rise < max(0.04 * self.size, 3 * self.noise):
            return self._reject("Feet moved but the body did not rise: not counted "
                                "as a jump.", events)

        dt_to = max(first.t - before.t, 1e-6)
        dt_la = max(landing.t - self.air[-1][1].t, 1e-6)
        resolution = (dt_to + dt_la) / 2
        to_est = self._edge_estimate(air[:2], before.t, first.t)
        la_est = self._edge_estimate(air[::-1][:2], landing.t, self.air[-1][1].t)

        warnings: list[str] = []
        # 1. landmark visibility around the two events
        vis = float(np.mean([before.vis, first.vis, air[-1].vis, landing.vis]))
        # 2. how clearly the feet separated from the floor
        peak = max(min(self._clearance(s)) for s in air)
        separation = min(1.0, max(0.0, (peak / self.threshold - 1) / 3))
        if separation < 0.4:
            warnings.append("Feet rose only slightly above the floor level; contact "
                            "detection is uncertain from this camera angle.")
        # 3. does the hip path look like free fall?
        fit = 0.5
        if len(air) >= 5:
            t = np.array([s.t for s in air]) - first.t
            y = np.array([s.hip for s in air])
            coef = np.polyfit(t, y, 2)
            ss = float(np.sum((y - y.mean()) ** 2))
            r2 = 1 - float(np.sum((y - np.polyval(coef, t)) ** 2)) / ss if ss else 0
            fit = max(0.0, r2) if coef[0] > 0 else 0.0
            if fit < 0.8:
                warnings.append("The hip path during flight does not look like free "
                                "fall; check the takeoff and landing frames.")
        # 4. time resolution (33 ms per frame or coarser scores low)
        timing = max(0.0, min(1.0, 1 - (resolution - 1 / 240) / (1 / 15 - 1 / 240)))
        if resolution > 0.025:
            warnings.append(f"One frame is {resolution*1000:.0f} ms. Record at 60 FPS "
                            "or higher for a finer measurement.")
        # 5. same floor level before and after, steady camera
        land_s = [s for _, s in self.land]
        shift = abs(float(np.median([min(self._clearance(s)) for s in land_s])))
        level = max(0.0, 1 - shift / (0.08 * self.size))
        cam = max(abs(s.cam - self.base_cam) for s in air + land_s)
        steady = max(0.0, 1 - cam / (0.05 * self.size))
        if cam > 0.015 * self.size:
            warnings.append("The camera moved during the jump. Fix it on a tripod.")
        if not all(s.inside for s in air + land_s):
            warnings.append("Feet touched the edge of the frame.")
            vis *= 0.6
        if self.gaps:
            warnings.append(f"Body tracking dropped on {self.gaps} frame(s) in flight.")
        dts = np.diff([before.t] + [s.t for s in air] + [landing.t])
        if len(dts) > 2 and dts.max() > 2.5 * np.median(dts):
            warnings.append("Frames are missing or unevenly spaced during the flight.")

        parts = {"visibility": vis, "contact_separation": separation,
                 "flight_path": fit, "time_resolution": timing,
                 "floor_level": level, "camera_steadiness": steady}
        weights = {"visibility": .25, "contact_separation": .2, "flight_path": .2,
                   "time_resolution": .15, "floor_level": .1, "camera_steadiness": .1}
        score = sum(parts[k] * w for k, w in weights.items())
        score *= 0.5 + 0.5 * min(vis, steady, max(separation, 0.2)) ** 0.5
        score *= max(0.5, 1 - 0.1 * self.gaps)

        jump = Jump(
            takeoff=first.t, landing=landing.t,
            takeoff_frame=first_i, landing_frame=land_i,
            air_time_ms=T * 1000, height_cm=jump_height_cm(T),
            resolution_ms=resolution * 1000,
            takeoff_est=to_est, landing_est=la_est,
            air_time_est_ms=(la_est - to_est) * 1000,
            confidence=round(100 * min(score, 0.99), 0),
            confidence_parts={k: round(v, 2) for k, v in parts.items()},
            warnings=warnings,
        )
        self.jumps.append(jump)
        events.append({"type": "result", "jump": jump.to_dict(),
                       "index": len(self.jumps) - 1})
        self.history.clear()
        self.history.extend(self.land)
        self._reset_flight()
        self.state = "ready"
