"""Uploaded video: probe, decode with real timestamps, detect, make preview."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from airtime_detection import CONTACT
from person_tracker import (MAX_PEOPLE, PersonTracker, Track, keep_real_people,
                            person_summary, rank)
from pose_detection import PoseDetector

MAX_SIDE = 960
MAX_SECONDS = 90
MAX_FRAMES = 7200
# People MediaPipe may report per frame. 1 = old behaviour (fastest, no person search).
MAX_POSES = max(1, int(os.getenv("MAX_POSES", "4")))


class VideoError(Exception):
    pass


def ffmpeg_exe() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def probe_timestamps(path: Path) -> list[float] | None:
    """Presentation timestamps of all frames via ffprobe (handles VFR)."""
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "-v", "error", "-select_streams", "v:0", "-show_entries",
             "packet=pts_time", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60, check=True).stdout
        ts = sorted(float(p["pts_time"]) for p in json.loads(out)["packets"]
                    if p.get("pts_time") not in (None, "N/A"))
    except (subprocess.SubprocessError, ValueError, KeyError):
        return None
    return [t - ts[0] for t in ts] if len(ts) > 1 else None


def video_info(path: Path) -> dict:
    cap = cv2.VideoCapture(str(path))
    try:
        ok, frame = cap.read()
        if not ok:
            raise VideoError("Cannot read this video. The file is damaged or the "
                             "codec is not supported.")
        h, w = frame.shape[:2]
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    finally:
        cap.release()
    ts = probe_timestamps(path)
    vfr = False
    if ts:
        d = np.diff(ts)
        d = d[d > 0]
        fps = float(1 / np.median(d)) if len(d) else fps
        vfr = bool(len(d) and (np.percentile(d, 98) - np.percentile(d, 2)) >
                   0.2 * np.median(d))
        duration, count = ts[-1] + float(np.median(d)), len(ts)
    else:
        duration = count / fps if fps else 0
    if not fps or fps > 1000:
        raise VideoError("Cannot determine the frame rate of this video.")
    if duration > MAX_SECONDS or count > MAX_FRAMES:
        raise VideoError(f"Video is too long (max {MAX_SECONDS} s / {MAX_FRAMES} "
                         "frames). Trim it around the jump.")
    return {"width": w, "height": h, "fps": round(fps, 3), "vfr": vfr,
            "duration": round(duration, 3), "frame_count": int(count)}


class CameraMotion:
    """Median optical flow of background points (outside the athlete)."""

    def __init__(self):
        self.prev = None
        self.dx = self.dy = 0.0

    def update(self, gray: np.ndarray, poses: list[np.ndarray], scale: float):
        small = cv2.resize(gray, None, fx=0.5, fy=0.5)
        if self.prev is not None:
            mask = np.full(small.shape, 255, np.uint8)
            for pose in poses:          # every person is excluded from the background
                xy = pose[:, :2] * scale * 0.5
                pad = 0.15 * np.ptp(xy[:, 1]) + 8
                x0, y0 = (xy.min(0) - pad).astype(int)
                x1, y1 = (xy.max(0) + pad).astype(int)
                mask[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)] = 0
            p0 = cv2.goodFeaturesToTrack(self.prev, 150, 0.01, 8, mask=mask)
            if p0 is not None and len(p0) >= 10:
                p1, st, _ = cv2.calcOpticalFlowPyrLK(self.prev, small, p0, None)
                good = st.ravel() == 1
                if good.sum() >= 10:
                    mx, my = np.median((p1 - p0).reshape(-1, 2)[good], axis=0)
                    # ignore sub-pixel noise so it does not accumulate
                    if np.hypot(mx, my) > 0.25:
                        self.dx += float(mx) * 2 / scale
                        self.dy += float(my) * 2 / scale
        self.prev = small


@dataclass
class Analysis:
    """Everything found in one video. Switching person needs no re-decoding."""
    base: dict                       # parts shared by all people
    tracks: list[Track]              # ranked, best candidate first
    total: int
    w: int
    h: int
    base_warnings: list = field(default_factory=list)
    selected: int | None = None      # track id
    result: dict = field(default_factory=dict)

    def track(self, person_id: int) -> Track | None:
        return next((t for t in self.tracks if t.id == person_id), None)

    def select(self, person_id: int | None, manual: bool = False) -> dict:
        """Build the public result for one person and remember the choice."""
        tr = self.track(person_id) if person_id is not None else None
        self.selected = tr.id if tr else None
        det = tr.detector if tr else None
        frames = [None] * self.total
        if tr:
            for i, pts in tr.frames.items():
                frames[i] = [[round(float(x / self.w), 4), round(float(y / self.h), 4),
                              round(float(v), 2)] for x, y, v in pts]

        warnings = list(self.base_warnings)
        if len(self.tracks) > 1 and not manual:
            n_jump = sum(bool(t.detector.jumps) for t in self.tracks)
            if n_jump > 1:
                warnings.append("Several people jumped in this video. The AI chose the most "
                                "prominent clear jump. Tap another person to switch.")
        if tr is None:
            warnings.append("No person was found in this video. Keep the whole body, "
                            "including feet, in view.")
        else:
            if len(tr.frames) < 0.5 * self.total:
                warnings.append("This person was tracked in less than half of the frames. "
                                "Keep the whole body, including feet, in view.")
            if not det.jumps:
                if det.rejected:
                    warnings += sorted(set(det.rejected))
                elif det.base_y is None:
                    warnings.append("The floor level could not be established. Stand still "
                                    "for 1 second with both feet visible before jumping.")
                else:
                    warnings.append("No jump detected: both feet never clearly left the floor.")

        people = []
        for n, t in enumerate(self.tracks):
            boxes = [None] * self.total
            for i, (x0, y0, x1, y1) in t.boxes.items():
                boxes[i] = [round(x0 / self.w, 4), round(y0 / self.h, 4),
                            round(x1 / self.w, 4), round(y1 / self.h, 4)]
            info = person_summary(t, self.total, self.w, self.h)
            info.update(label=f"Person {t.id + 1}", rank=n, boxes=boxes,
                        ai_pick=(t.id == self.tracks[0].id))
            people.append(info)

        self.result = {
            **self.base,
            "jumps": [j.to_dict() for j in det.jumps] if det else [],
            "warnings": warnings,
            "frames": frames,
            "people": people,
            "selected_person": self.selected,
            "selection": ("manual" if manual else self.reason()),
        }
        return self.result

    def reason(self) -> str:
        if not self.tracks:
            return "none"
        if len(self.tracks) == 1:
            return "only_person"
        return "jump" if self.tracks[0].detector.jumps else "prominence"


def analyze_video(path: Path, info: dict, capture_fps: float | None = None,
                  progress=lambda p: None, person_id: int | None = None) -> Analysis:
    """Run pose + tracker + detectors over every frame.

    capture_fps: for slow-motion files that play slower than real time, the FPS
    the camera recorded at; frame times are then index / capture_fps.
    person_id: choose this person instead of the AI's pick.
    """
    ts = probe_timestamps(path)
    cap = cv2.VideoCapture(str(path))
    pose, motion = PoseDetector(MAX_POSES), CameraMotion()
    tracker: PersonTracker | None = None
    media_times, real_times = [], []
    w = h = 0
    try:
        i = 0
        while i <= MAX_FRAMES:
            ok, bgr = cap.read()
            if not ok:
                break
            pos = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            media = ts[i] if ts and i < len(ts) else pos
            if media_times and media <= media_times[-1]:
                media = media_times[-1] + 1 / info["fps"]
            real = i / capture_fps if capture_fps else media
            h, w = bgr.shape[:2]
            if tracker is None:
                tracker = PersonTracker(w, h)
            scale = min(1.0, MAX_SIDE / max(h, w))
            small = cv2.resize(bgr, None, fx=scale, fy=scale) if scale < 1 else bgr
            people = pose.detect_all(cv2.cvtColor(small, cv2.COLOR_BGR2RGB), media)
            for p in people:
                p[:, :2] /= scale
            motion.update(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), people, scale)
            tracker.update(people, real, motion.dx, motion.dy)
            media_times.append(round(media, 6))
            real_times.append(round(real, 6))
            i += 1
            if i % 10 == 0:
                progress(min(0.95, i / max(info["frame_count"], 1)))
    finally:
        cap.release()
        pose.close()
    if tracker is None:
        raise VideoError("No frames could be decoded from this video.")
    total = len(media_times)
    tracks = keep_real_people(tracker.finish())
    tracks = rank(tracks, total, w, h)[:MAX_PEOPLE]

    warnings = []
    if info["vfr"]:
        warnings.append("Variable frame rate: the original frame timestamps are used.")
    base = {"media_times": media_times, "times": real_times,
            "contact_indices": list(CONTACT), "video_fps": float(capture_fps or info["fps"])}
    a = Analysis(base, tracks, total, w, h, warnings)
    chosen = next((t.id for t in tracks if t.id == person_id), None)
    if chosen is not None:
        a.select(chosen, manual=True)
    else:
        a.select(tracks[0].id if tracks else None)
    return a


def make_preview(src: Path, dst: Path) -> bool:
    """Browser-playable H.264 copy keeping the source frame timing."""
    exe = ffmpeg_exe()
    if not exe:
        return False
    cmd = [exe, "-y", "-v", "error", "-i", str(src), "-an",
           "-vf", "setpts=PTS-STARTPTS,scale='if(gt(iw,ih),min(1280,iw),-2)':"
                  "'if(gt(iw,ih),-2,min(1280,ih))'",
           "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "23", "-g", "15", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(dst)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    except (subprocess.SubprocessError, OSError):
        dst.unlink(missing_ok=True)
        return False
    return True
