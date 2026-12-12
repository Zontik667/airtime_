"""General, conservative guidance. Not personalised medical or coaching advice."""

SAFETY = [
    "Warm up before testing or training jumps.",
    "Leave at least 48 hours between hard jump sessions and protect your sleep.",
    "Increase training volume gradually.",
    "Stop if you feel pain in knees, ankles, hips or back, and see a specialist.",
]

GENERAL = [
    "Practise a controlled countermovement and a soft, stable landing.",
    "Develop lower-body strength gradually, 2 to 3 sessions a week.",
    "Compare results only between tests done the same way: same camera position, "
    "frame rate and warm-up, landing with legs as straight as at takeoff.",
]


def recommendations(stats: dict) -> list[str]:
    tips = []
    if stats["total"] < 10:
        tips.append("Record at least 10 jumps over several days before reading "
                    "anything into the trend.")
    elif stats["recent_change_pct"] is not None and stats["recent_change_pct"] < -5:
        tips.append("Your last 5 jumps are lower than the 5 before. Fatigue is one "
                    "possible reason; consider extra recovery.")
    return tips + GENERAL
