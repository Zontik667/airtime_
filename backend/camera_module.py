"""Live camera session.

The browser runs MediaPipe (no video leaves the device) and sends landmarks with
the camera frame timestamp over a WebSocket. The same detector as for uploaded
video processes them here.
"""
from __future__ import annotations

import math
import secrets
from collections import OrderedDict

import numpy as np

from airtime_detection import Frame, JumpDetector

# finished live jumps waiting for "Save Result": id -> jump dict
RESULTS: "OrderedDict[str, dict]" = OrderedDict()
MAX_PENDING = 500


class LiveSession:
    def __init__(self):
        self.detector = JumpDetector()
        self.last_t = -math.inf

    def process(self, msg: dict) -> list[dict]:
        """msg = {t: seconds, w, h, lm: [[x, y, visibility] * 33] | null}"""
        t, w, h = float(msg["t"]), int(msg["w"]), int(msg["h"])
        if not (math.isfinite(t) and 0 < w <= 10000 and 0 < h <= 10000):
            raise ValueError("bad frame header")
        if t <= self.last_t:
            return []
        self.last_t = t
        pts = None
        if msg.get("lm") is not None:
            pts = np.asarray(msg["lm"], dtype=float)
            if pts.shape != (33, 3) or not np.isfinite(pts).all():
                raise ValueError("bad landmarks")
            pts = pts * np.array([w, h, 1.0])
        events = self.detector.update(Frame(t, pts, w, h))
        for e in events:
            if e["type"] == "result":
                key = secrets.token_urlsafe(16)
                e["result_id"] = key
                RESULTS[key] = e["jump"]
                while len(RESULTS) > MAX_PENDING:
                    RESULTS.popitem(last=False)
        return events
