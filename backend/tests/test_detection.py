"""Detector tests on synthetic landmark traces with exactly known events."""
import numpy as np
import pytest

from airtime_detection import (Frame, JumpDetector, jump_height_cm)

FLOOR = 900.0


def pose(body_up=0.0, left_up=0.0, right_up=0.0, noise=0.0, rng=None):
    """A standing figure about 600 px from shoulder to ankle."""
    p = np.zeros((33, 3))
    p[:, 2] = 0.99

    def put(i, x, y):
        p[i, 0], p[i, 1] = x, y

    put(0, 500, 150 - body_up)
    for i, x in ((11, 450), (12, 550)):
        put(i, x, 260 - body_up)
    for i, x in ((23, 470), (24, 530)):
        put(i, x, 540 - body_up)
    for ank, heel, toe, x, up in ((27, 29, 31, 465, left_up), (28, 30, 32, 535, right_up)):
        put(ank, x, FLOOR - 30 - up)
        put(heel, x - 10, FLOOR - 4 - up)
        put(toe, x + 25, FLOOR - up)
    if noise:
        p[:, :2] += rng.normal(0, noise, (33, 2))
    return p


def run(fps, T=0.5, t0=1.0, noise=0.0, legs_only=False, one_leg=False, tuck=False,
        jitter=0.0, seed=1):
    rng = np.random.default_rng(seed)
    det = JumpDetector()
    px_per_m = 500.0
    t, events = 0.0, []
    while t < t0 + T + 0.8:
        up = 0.0
        if t0 < t < t0 + T:
            u = t - t0
            up = 9.81 / 2 * u * (T - u) * px_per_m
        if legs_only:
            p = pose(0, up, up, noise, rng)
        elif one_leg:
            p = pose(0, up, 0, noise, rng)
        else:
            extra = 80 * np.sin(np.pi * up / 160) if tuck and up else 0
            p = pose(up, up + extra, up + extra, noise, rng)
        events += det.update(Frame(t, p, 1000, 1000))
        t += (1 / fps) * (1 + jitter * rng.uniform(-1, 1))
    events += det.flush()
    return det, events


@pytest.mark.parametrize("fps", [30, 60, 120, 240])
@pytest.mark.parametrize("T", [0.35, 0.583, 0.7])
def test_air_time_within_frame_resolution(fps, T):
    det, _ = run(fps, T=T, noise=0.4)
    assert len(det.jumps) == 1
    j = det.jumps[0]
    assert abs(j.air_time_ms / 1000 - T) <= 1.5 / fps
    assert abs(j.air_time_est_ms / 1000 - T) <= 1.5 / fps
    assert j.height_cm == pytest.approx(jump_height_cm(j.air_time_ms / 1000))
    assert 0 < j.confidence <= 99


def test_variable_frame_rate_uses_timestamps():
    det, _ = run(60, T=0.55, jitter=0.4)
    assert abs(det.jumps[0].air_time_ms - 550) < 45


def test_tucked_legs_still_one_jump():
    det, _ = run(120, T=0.55, tuck=True, noise=0.3)
    assert len(det.jumps) == 1
    assert abs(det.jumps[0].air_time_ms - 550) < 25


@pytest.mark.parametrize("kind", ["legs_only", "one_leg"])
def test_leg_movement_without_jump_is_rejected(kind):
    det, _ = run(60, **{kind: True}, noise=0.3)
    assert det.jumps == []


@pytest.mark.parametrize("seed", range(5))
def test_standing_noise_gives_no_jump(seed):
    det, events = run(60, T=0.0, noise=2.0, seed=seed)
    assert det.jumps == []


def test_lost_body_in_flight_rejects():
    det = JumpDetector()
    for i in range(60):
        det.update(Frame(i / 60, pose(), 1000, 1000))
    for i in range(60, 70):
        det.update(Frame(i / 60, pose(100, 100, 100), 1000, 1000))
    for i in range(70, 90):
        det.update(Frame(i / 60, None, 1000, 1000))
    assert det.jumps == [] and det.rejected


def test_two_jumps_in_a_row():
    det = JumpDetector()
    for i in range(400):
        t = i / 100
        up = 0.0
        for start in (1.0, 2.6):
            if start < t < start + 0.5:
                up = 9.81 / 2 * (t - start) * (0.5 - (t - start)) * 500
        det.update(Frame(t, pose(up, up, up), 1000, 1000))
    assert len(det.jumps) == 2


def test_formula_from_spec():
    assert jump_height_cm(0.583) == pytest.approx(41.7, abs=0.05)


@pytest.mark.parametrize("fps", [30, 60, 240])
def test_countermovement_heel_raise_and_toe_landing(fps):
    """Crouch, roll onto the toes, fly, land toes first: the flight is timed from
    the last toe contact to the first toe contact."""
    rng = np.random.default_rng(7)
    det = JumpDetector()
    takeoff, T = 1.5, 0.5
    for i in range(int(2.8 * fps)):
        t = i / fps
        hips = up = heel = 0.0
        if 0.8 < t <= 1.3:                      # crouch
            hips = -90 * np.sin((t - 0.8) / 0.5 * np.pi / 2)
        elif 1.3 < t <= takeoff:                # drive up, heels leave first
            k = (t - 1.3) / 0.2
            hips, heel = -90 + 130 * k, 45 * k
        elif takeoff < t < takeoff + T:
            u = t - takeoff
            up = 9.81 / 2 * u * (T - u) * 500
            hips, heel = 40 + up, 45
        elif t >= takeoff + T:                  # absorb the landing
            k = min(1, (t - takeoff - T) / 0.15)
            hips, heel = 40 - 100 * k, 45 * (1 - k)
        p = pose(hips, 0, 0, 0.3, rng)
        for i_ in (27, 28, 29, 30):
            p[i_, 1] -= heel + up
        for i_ in (31, 32):
            p[i_, 1] -= up
        det.update(Frame(t, p, 1000, 1000))
    det.flush()
    assert len(det.jumps) == 1
    assert abs(det.jumps[0].air_time_ms / 1000 - T) <= 1.5 / fps
