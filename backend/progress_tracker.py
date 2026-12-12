"""Statistics computed only from stored results."""
from collections import defaultdict
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import JumpResult, TrainingHistory


def results_for(db: Session, user_id: int) -> list[JumpResult]:
    return list(db.scalars(select(JumpResult).where(JumpResult.user_id == user_id)
                           .order_by(JumpResult.created_at, JumpResult.id)))


def summary(db: Session, user_id: int) -> dict:
    rows = results_for(db, user_id)
    trainings = list(db.scalars(select(TrainingHistory)
                                .where(TrainingHistory.user_id == user_id)))
    if not rows:
        return {"total": 0, "best_air_time_ms": None, "best_height_cm": None,
                "avg_air_time_ms": None, "avg_height_cm": None, "days": [],
                "recent_change_pct": None, "trainings": len(trainings)}
    days: dict[str, list[JumpResult]] = defaultdict(list)
    for r in rows:
        days[r.created_at.date().isoformat()].append(r)
    # last 5 jumps vs the 5 before them, only if both groups are complete
    change = None
    if len(rows) >= 10:
        old = mean(r.air_time_ms for r in rows[-10:-5])
        new = mean(r.air_time_ms for r in rows[-5:])
        change = round((new - old) / old * 100, 1)
    return {
        "total": len(rows),
        "best_air_time_ms": max(r.air_time_ms for r in rows),
        "best_height_cm": max(r.estimated_height_cm for r in rows),
        "avg_air_time_ms": mean(r.air_time_ms for r in rows),
        "avg_height_cm": mean(r.estimated_height_cm for r in rows),
        "days": [{"date": d, "count": len(v),
                  "best_air_time_ms": max(r.air_time_ms for r in v),
                  "avg_air_time_ms": mean(r.air_time_ms for r in v),
                  "best_height_cm": max(r.estimated_height_cm for r in v),
                  "avg_height_cm": mean(r.estimated_height_cm for r in v)}
                 for d, v in sorted(days.items())],
        "recent_change_pct": change,
        "trainings": len(trainings),
    }
