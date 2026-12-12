"""Person search: the jumper is picked among several people, without MediaPipe."""
import numpy as np
import pytest

import video_processor
from person_tracker import PersonTracker, keep_real_people, rank
from test_detection import pose

W = H = 1000
FPS = 60


def shifted(p, dx):
    q = p.copy()
    q[:, 0] += dx
    return q


def scene(jumper_dx=250, bystander_dx=-300, T=0.5, swap=False, drop=(), bystander_jumps=False,
          seconds=2.8):
    """Two people. The jumper jumps at t = 1 s; the bystander just stands (or jumps higher)."""
    tr = PersonTracker(W, H)
    n = int(seconds * FPS)
    for i in range(n):
        t = i / FPS
        up = 9.81 / 2 * (t - 1) * (T - (t - 1)) * 500 if 1 < t < 1 + T else 0
        people = []
        if i not in drop:
            people.append(shifted(pose(up, up, up), jumper_dx))
        by = 0
        if bystander_jumps and 1.05 < t < 1.05 + 0.6:
            by = 9.81 / 2 * (t - 1.05) * (0.6 - (t - 1.05)) * 500
        people.append(shifted(pose(by, by, by), bystander_dx))
        if swap and i % 2:
            people.reverse()
        tr.update(people, t, 0.0, 0.0)
    return tr, n


def analysis(tr, n):
    tracks = rank(keep_real_people(tr.finish()), n, W, H)
    base = {"media_times": [i / FPS for i in range(n)], "times": [i / FPS for i in range(n)],
            "contact_indices": [29, 31, 30, 32], "video_fps": float(FPS)}
    a = video_processor.Analysis(base, tracks, n, W, H)
    a.select(tracks[0].id if tracks else None)
    return a


def test_two_people_jumper_is_picked():
    a = analysis(*scene())
    assert len(a.tracks) == 2
    assert a.result["selection"] == "jump"
    chosen = next(p for p in a.result["people"] if p["id"] == a.result["selected_person"])
    assert chosen["ai_pick"] and chosen["jumps"] == 1
    assert abs(a.result["jumps"][0]["air_time_ms"] - 500) < 35
    other = next(p for p in a.result["people"] if p is not chosen)
    assert other["jumps"] == 0


def test_frame_indices_are_global():
    a = analysis(*scene())
    j = a.result["jumps"][0]
    assert abs(j["takeoff_frame"] - 60) <= 3          # takeoff at 1.0 s * 60 FPS


def test_detection_order_does_not_matter():
    a = analysis(*scene(swap=True))
    assert len(a.tracks) == 2
    assert abs(a.result["jumps"][0]["air_time_ms"] - 500) < 35


def test_jumper_is_not_confused_with_a_closer_bystander():
    # bystander in the middle of the frame, jumper at the edge
    a = analysis(*scene(jumper_dx=380, bystander_dx=0))
    assert a.result["jumps"] and abs(a.result["jumps"][0]["air_time_ms"] - 500) < 35


def test_short_dropout_keeps_the_same_person():
    a = analysis(*scene(drop=(70, 71, 72)))
    assert len(a.tracks) == 2
    assert a.result["jumps"] or a.track(a.result["selected_person"]).detector.rejected


def test_two_jumpers_warns_and_both_listed():
    a = analysis(*scene(bystander_jumps=True))
    assert sum(p["jumps"] for p in a.result["people"]) == 2
    assert any("Several people jumped" in w for w in a.result["warnings"])


def test_switching_person_changes_jumps_without_redecoding():
    a = analysis(*scene())
    still = next(p["id"] for p in a.result["people"] if p["jumps"] == 0)
    r = a.select(still, manual=True)
    assert r["selected_person"] == still and r["selection"] == "manual"
    assert r["jumps"] == [] and any("No jump" in w or "floor" in w for w in r["warnings"])
    back = a.select(a.tracks[0].id, manual=True)
    assert len(back["jumps"]) == 1


def test_noise_track_is_dropped():
    tr = PersonTracker(W, H)
    for i in range(120):
        people = [pose()]
        if i in (30, 31, 32):                       # a ghost in 3 frames only
            people.append(shifted(pose(), -400))
        tr.update(people, i / FPS, 0.0, 0.0)
    kept = keep_real_people(tr.finish())
    assert len(kept) == 1


def test_single_person_behaves_like_before():
    tr = PersonTracker(W, H)
    n = 170
    for i in range(n):
        t = i / FPS
        up = 9.81 / 2 * (t - 1) * (0.5 - (t - 1)) * 500 if 1 < t < 1.5 else 0
        tr.update([pose(up, up, up)], t, 0.0, 0.0)
    a = analysis(tr, n)
    assert a.result["selection"] == "only_person"
    assert abs(a.result["jumps"][0]["air_time_ms"] - 500) < 35


def test_nobody_found():
    tr = PersonTracker(W, H)
    for i in range(30):
        tr.update([], i / FPS, 0.0, 0.0)
    a = analysis(tr, 30)
    assert a.result["selected_person"] is None and a.result["jumps"] == []
    assert any("No person" in w for w in a.result["warnings"])
