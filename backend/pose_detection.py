"""MediaPipe Pose Landmarker wrapper."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

MODEL_DIR = Path(os.getenv("MODEL_DIR", Path(__file__).parent / "models"))


def model_path() -> Path:
    name = os.getenv("POSE_MODEL", "pose_landmarker_full.task")
    return MODEL_DIR / name


class PoseDetector:
    def __init__(self, num_poses: int = 1):
        path = model_path()
        if not path.exists():
            raise RuntimeError(f"Pose model not found: {path}. "
                               "Run: python backend/scripts/download_model.py")
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mp
        self._landmarker = vision.PoseLandmarker.create_from_options(
            vision.PoseLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=path.read_bytes()),
                running_mode=vision.RunningMode.VIDEO,
                num_poses=max(1, num_poses)))
        self._last_ms = -1

    def detect_all(self, rgb: np.ndarray, t: float) -> list[np.ndarray]:
        """Every person found: a list of (33, 3) arrays of x_px, y_px, visibility."""
        ms = max(int(round(t * 1000)), self._last_ms + 1)
        self._last_ms = ms
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        res = self._landmarker.detect_for_video(image, ms)
        h, w = rgb.shape[:2]
        return [np.array([[p.x * w, p.y * h, p.visibility or 0.0] for p in person],
                         dtype=float) for person in res.pose_landmarks or []]

    def detect(self, rgb: np.ndarray, t: float) -> np.ndarray | None:
        """First person only: (33, 3) array or None."""
        found = self.detect_all(rgb, t)
        return found[0] if found else None

    def close(self):
        self._landmarker.close()
