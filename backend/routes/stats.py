"""Dashboard stats endpoint."""

from collections import defaultdict
from datetime import date, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.db import get_db
from backend import crud, timeutil
from backend.models import Job, STATUSES

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("")
def get_stats(db: Session = Depends(get_db)):
    jobs = db.query(Job).all()
    total = len(jobs)
    by_status = {s: 0 for s in STATUSES}
    for j in jobs:
        if j.status in by_status:
            by_status[j.status] += 1

    past_applied_states = {"Assessment", "Phone Screen", "Interview", "Offer", "Rejected"}
    applied_or_past = sum(1 for j in jobs if j.status == "Applied" or j.status in past_applied_states)
    moved_past = sum(1 for j in jobs if j.status in past_applied_states)
    response_rate = round(moved_past / applied_or_past * 100, 1) if applied_or_past else 0.0

    now = timeutil.utcnow()  # status_changed_at is stored as naive UTC
    deltas = [(now - j.status_changed_at).days for j in jobs if j.status_changed_at]
    avg_days = round(sum(deltas) / len(deltas), 1) if deltas else 0.0

    follow_up_days = int(crud.get_setting(db, "follow_up_days", "14"))
    needs_follow_up = sum(
        1 for j in jobs
        if j.status == "Applied" and (now - j.status_changed_at).days >= follow_up_days
    )

    return {
        "total": total,
        "by_status": by_status,
        "response_rate": response_rate,
        "avg_days_in_status": avg_days,
        "needs_follow_up": needs_follow_up,
        "follow_up_days": follow_up_days,
    }


@router.get("/goals")
def get_goals(db: Session = Depends(get_db)):
    today = timeutil.today()  # calendar day in APP_TIMEZONE, matching how date_applied is recorded
    week_start = today - timedelta(days=today.weekday())  # Monday

    counts: dict[str, int] = defaultdict(int)
    for j in db.query(Job).filter(Job.date_applied != "").all():
        if j.date_applied:
            counts[j.date_applied] += 1

    today_str = today.isoformat()
    week_start_str = week_start.isoformat()

    today_count = counts.get(today_str, 0)
    week_count = sum(v for k, v in counts.items() if week_start_str <= k <= today_str)

    daily = [
        {"date": (today - timedelta(days=i)).isoformat(),
         "count": counts.get((today - timedelta(days=i)).isoformat(), 0)}
        for i in range(13, -1, -1)
    ]

    # All weeks from April 1 through current (most recent first)
    april_first = date(today.year, 4, 1)
    april_week_start = april_first - timedelta(days=april_first.weekday())
    num_weeks = (week_start - april_week_start).days // 7 + 1

    weeks = []
    for w in range(num_weeks):
        ws = week_start - timedelta(weeks=w)
        we = ws + timedelta(days=6)
        ws_str = ws.isoformat()
        we_str = we.isoformat()
        wcount = sum(v for k, v in counts.items() if ws_str <= k <= we_str)
        weeks.append({
            "week_start": ws_str,
            "week_end": we_str,
            "count": wcount,
            "is_current": w == 0,
        })

    return {
        "today": today_count,
        "week": week_count,
        "week_start": week_start_str,
        "daily": daily,
        "weeks": weeks,
        "daily_goal": 10,
        "weekly_goal": 70,
    }
