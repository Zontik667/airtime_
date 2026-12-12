"""Find every person in an uploaded video, follow each one, pick the jumper.

MediaPipe is asked for several poses per frame.  Detections are linked from
frame to frame into *tracks* (one per person).  Every track gets its own
JumpDetector, so a bystander can never steal the measurement: the person who
actually jumps is the one whose detector reports a jump.

Selection (explainable, no network, no API key):
  1. people with a detected jump come first, best Confidence wins;
  2. ties and "nobody jumped" are decided by prominence: how long the person
     is in view, how large they are, how close to the centre of the frame.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from airtime_detection import L_HIP, L_SHOULDER, R_HIP, R_SHOULDER, Frame, JumpDetector

MAX_PEOPLE = 6            # people kept in the result
MIN_TRACK_FRAMES = 10     # shorter tracks are noise (reflections, posters, passers-by)
MAX_AGE = 15              # frames a track may be unseen before it is closed
TORSO = (L_SHOULDER, R_SHOULDER, L_HIP, R_HIP)


def body_box(pts: np.ndarray) -> tuple[float, float, float, float]:
    """x0, y0, x1, y1 in pixels around the landmarks that are likely visible."""
    use = pts[:, 2] > 0.3
    xy = pts[use, :2] if use.sum() >= 6 else pts[:, :2]
    (x0, y0), (x1, y1) = xy.min(0), xy.max(0)
    pad = 0.06 * max(x1 - x0, y1 - y0)
    return float(x0 - pad), float(y0 - pad), float(x1 + pad), float(y1 + pad)


@dataclass
class Track:
    id: int
    detector: JumpDetector
    first_frame: int
    center: np.ndarray
    size: float
    last_seen: int
    frames: dict = field(default_factory=dict)   # frame index -> (33, 3) px
    boxes: dict = field(default_factory=dict)    # frame index -> (x0, y0, x1, y1) px
    sizes: list = field(default_factory=list)
    centers_x: list = field(default_factory=list)


class PersonTracker:
    """Greedy nearest-neighbour tracker, scaled by body size."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.tracks: list[Track] = []
        self.index = -1

    @staticmethod
    def _feature(pts: np.ndarray) -> tuple[np.ndarray, float]:
        centre = pts[list(TORSO), :2].mean(0)
        x0, y0, x1, y1 = body_box(pts)
        return centre, max(y1 - y0, x1 - x0, 1.0)

    def update(self, detections: list[np.ndarray], t: float,
               cam_dx: float, cam_dy: float) -> None:
        """Link this frame's poses to tracks and advance every track's detector."""
        self.index += 1
        feats = [self._feature(p) for p in detections]
        pairs = []
        for ti, tr in enumerate(self.tracks):
            age = self.index - tr.last_seen
            if age > MAX_AGE:
                continue
            for di, (c, s) in enumerate(feats):
                ratio = s / tr.size
                if not 0.5 <= ratio <= 2.0:
                    continue
                cost = float(np.linalg.norm(c - tr.center)) / tr.size
                if cost < 0.5 + 0.08 * age:
                    pairs.append((cost, ti, di))
        taken_t, taken_d, match = set(), set(), {}
        for cost, ti, di in sorted(pairs):
            if ti not in taken_t and di not in taken_d:
                taken_t.add(ti)
                taken_d.add(di)
                match[ti] = di
        for di in range(len(detections)):
            if di not in taken_d:
                det = JumpDetector()
                det.index = self.index - 1      # frame numbers stay global
                tr = Track(len(self.tracks), det, self.index,
                           feats[di][0], feats[di][1], self.index)
                self.tracks.append(tr)
                match[len(self.tracks) - 1] = di

        for ti, tr in enumerate(self.tracks):
            di = match.get(ti)
            pts = None
            if di is not None:
                pts = detections[di]
                tr.center, tr.size = feats[di]
                tr.last_seen = self.index
                tr.frames[self.index] = pts
                tr.boxes[self.index] = body_box(pts)
                tr.sizes.append(tr.size)
                tr.centers_x.append(float(tr.center[0]))
            tr.detector.update(Frame(t, pts, self.w, self.h, cam_dx, cam_dy))

    def finish(self) -> list[Track]:
        for tr in self.tracks:
            tr.detector.flush()
        return self.tracks


# ------------------------------------------------------------------ choosing
def prominence(tr: Track, total: int, w: int, h: int) -> float:
    """0..1: present for long, large in frame, near the horizontal centre."""
    if not tr.frames:
        return 0.0
    presence = len(tr.frames) / max(total, 1)
    size = min(1.0, float(np.median(tr.sizes)) / (0.7 * h))
    off = abs(float(np.median(tr.centers_x)) / w - 0.5) * 2
    return presence * (0.4 + 0.6 * size) * (1 - 0.4 * off)


def person_summary(tr: Track, total: int, w: int, h: int) -> dict:
    best = max(tr.detector.jumps, key=lambda j: j.confidence, default=None)
    return {
        "id": tr.id,
        "frames_present": len(tr.frames),
        "presence": round(len(tr.frames) / max(total, 1), 3),
        "jumps": len(tr.detector.jumps),
        "best_air_time_ms": None if best is None else round(best.air_time_ms, 1),
        "best_height_cm": None if best is None else round(best.height_cm, 1),
        "best_confidence": None if best is None else best.confidence,
        "prominence": round(prominence(tr, total, w, h), 3),
    }


def rank(tracks: list[Track], total: int, w: int, h: int) -> list[Track]:
    """Best candidate first."""
    def score(tr: Track) -> float:
        jumps = tr.detector.jumps
        prom = prominence(tr, total, w, h)
        if jumps:
            return 1000 + max(j.confidence for j in jumps) + 100 * prom
        return 100 * prom
    return sorted(tracks, key=score, reverse=True)


def keep_real_people(tracks: list[Track]) -> list[Track]:
    return [t for t in tracks if len(t.frames) >= MIN_TRACK_FRAMES]
